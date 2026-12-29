"""Голосові в обидва боки.

Чує: Whisper large-v3 на Groq, якщо є GROQ_API_KEY (безкоштовний). Без ключа або якщо Groq не відповів:
менша модель faster-whisper на самому сервері. Говорить: Kokoro (американський чоловічий голос).
Моделі живуть в окремому процесі й звільняють пам'ять після кожного голосового.
"""
import asyncio
import json
import logging
import os
import re
import sys
import tempfile
import urllib.request

MODEL = os.getenv("WHISPER_MODEL") or "base"
FOLDER = os.path.join(os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "."), "whisper")
MAX_SECONDS = 90
MAX_SPOKEN = 600  # довші відповіді Dre лишає текстом
TIMEOUT = 180
DRE = os.getenv("DRE_VOICE") or "am_michael"  # ще є am_fenrir, am_puck, am_adam
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
HINT = "Yo, I'm gonna, wanna, gotta, tryna, finna, kinda, lemme, y'all, ain't, lowkey, no cap, bet."
GROQ = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODEL = os.getenv("GROQ_MODEL") or "whisper-large-v3"
KNOWN = {"english": "en", "ukrainian": "uk", "russian": "ru"}
one_at_a_time = asyncio.Lock()


class VoiceError(Exception):
    pass


def transcribe(audio) -> dict:
    from faster_whisper import WhisperModel
    model = WhisperModel(MODEL, device="cpu", compute_type="int8", cpu_threads=2, download_root=FOLDER)

    def run(language=None):
        segments, info = model.transcribe(audio, language=language, beam_size=5, word_timestamps=True, vad_filter=True,
                                          condition_on_previous_text=False, initial_prompt=HINT if language == "en" else None)
        return list(segments), info.language
    segments, language = run()
    if language not in ("uk", "ru"):  # акцент інколи збиває визначення мови; підказка допомагає чути сленг
        segments, language = run("en")
    words = [w for s in segments for w in s.words or []]
    unclear = [w.word.strip(" .,!?;:\"").lower() for w in words if w.probability < 0.45]
    return {"text": " ".join(s.text.strip() for s in segments).strip(), "language": language,
            "unclear": [w for w in dict.fromkeys(unclear) if len(w) > 2][:4] if language == "en" else []}


def fetch(name) -> str:
    """Файл голосової моделі: качається один раз на диск."""
    path = os.path.join(FOLDER, name)
    if not os.path.exists(path):
        os.makedirs(FOLDER, exist_ok=True)
        urllib.request.urlretrieve(KOKORO + name, path + ".part")
        os.replace(path + ".part", path)
    return path


def speak(text, speed, path):
    """Озвучує текст у формат голосових Telegram (OGG Opus)."""
    import av
    import numpy
    from kokoro_onnx import Kokoro
    sound, rate = Kokoro(fetch("kokoro-v1.0.int8.onnx"), fetch("voices-v1.0.bin")).create(text, voice=DRE, speed=speed, lang="en-us")
    samples = (numpy.clip(sound, -1, 1) * 32767).astype("int16").reshape(1, -1)
    with av.open(path, "w", format="ogg") as file:
        stream = file.add_stream("libopus", rate=48000, layout="mono", bit_rate=48000)
        resampler = av.AudioResampler(format="s16", layout="mono", rate=48000, frame_size=960)
        frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
        frame.sample_rate = rate
        for piece in resampler.resample(frame) + resampler.resample(None):
            file.mux(stream.encode(piece))
        file.mux(stream.encode(None))


def clean(text) -> str:
    """Прибирає емодзі та інше, що не вимовляється."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s.,!?'’:;$%&\-]", " ", text)).strip()


async def work(*args) -> str:
    async with one_at_a_time:
        process = await asyncio.create_subprocess_exec(sys.executable, os.path.abspath(__file__), *map(str, args),
                                                       stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(process.communicate(), TIMEOUT)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            raise VoiceError("timeout")
    if process.returncode:
        raise VoiceError(f"code {process.returncode}: {err.decode(errors='replace')[-600:]}")
    return out.decode()


async def hear_groq(path, key) -> dict:
    import aiohttp

    async def run(http, language=None):
        form = aiohttp.FormData({"model": GROQ_MODEL, "response_format": "verbose_json", "temperature": "0"})
        if language:
            form.add_field("language", language)
            form.add_field("prompt", HINT)
        with open(path, "rb") as file:
            form.add_field("file", file.read(), filename="voice.ogg", content_type="audio/ogg")
        async with http.post(GROQ, data=form, headers={"Authorization": f"Bearer {key}"}) as r:
            if r.status != 200:
                raise VoiceError(f"groq {r.status}: {(await r.text())[:200]}")
            data = await r.json()
        language = str(data.get("language", "")).lower()
        return {"text": data["text"].strip(), "language": KNOWN.get(language, language), "unclear": []}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40)) as http:
        heard = await run(http)
        return heard if heard["language"] in ("en", "uk", "ru") else await run(http, "en")  # акцент збив визначення мови


async def hear(path) -> dict:
    key = (os.getenv("GROQ_API_KEY") or "").strip()
    if key:
        try:
            return await hear_groq(path, key)
        except Exception as e:  # ліміт або мережа: слухаємо самі
            logging.warning("groq: %r", e)
    return json.loads((await work("hear", path)).strip().splitlines()[-1])


async def say(text, path, speed=1.0):
    await work("say", path, speed, clean(text))


async def warm_up():
    """При старті качає моделі: Dre каже фразу, а бот її слухає. Результат видно в логах."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "check.ogg")
        try:
            await say("Yo, what's good? Let's grab some food tonight.", path)
            logging.info("voice: Dre can speak; ears: %s", GROQ_MODEL if os.getenv("GROQ_API_KEY") else MODEL + " (no GROQ_API_KEY)")
            logging.info("voice: Dre can hear: %s", await hear(path))
        except Exception as e:
            logging.error("voice: NOT ready: %s", e)


if __name__ == "__main__":
    if sys.argv[1] == "hear":
        print(json.dumps(transcribe(sys.argv[2])))
    else:
        speak(sys.argv[4], float(sys.argv[3]), sys.argv[2])
