"""Прогін без Telegram і без AI: python test_bot.py"""
import asyncio, json, os, types
os.environ.update(DB_PATH=":memory:", ANTHROPIC_API_KEY="test", ALLOWED_IDS="", AI_LIMIT="500")
from datetime import datetime, timedelta
import bot as b, store, teacher, voice
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.types import Message, Update

sent, calls, batch, broken = [], [], [0], [False]
class Fake(BaseSession):
    async def close(self): pass
    async def stream_content(self, *a, **k): yield b""
    async def make_request(self, bot, method, timeout=None):
        sent.append(method)
        if type(method).__name__ in ("SendMessage", "EditMessageText"):
            return Message.model_validate({"message_id": 1, "date": 0, "chat": {"id": 7, "type": "private"}, "text": "x"})
        return True

def w(name): return dict(text=name, say="сей", mean="значення " + name, ex=f"{name} <3", ex_ua="приклад", tag="ok", formal="formal")
async def create(system, messages, **k):
    calls.append((system, messages))
    if broken[0]: return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text="sorry")], stop_reason="end_turn")
    if '"words":' in system: batch[0] += 1; d = {"words": [w(f"b{batch[0]}w{i}") for i in range(10)] + [{"text": "bad"}]}
    elif "Make a 5 minute lesson" in system: d = {"title": "Артиклі", "explain": "a < the", "examples": ["a dog = пес"], "tasks": [{"q": f"Q{i}", "expect": "e"} for i in range(4)]}
    elif "Check 1 answer" in system: ok = messages[-1]["content"] == "good"; d = {"ok": ok, "best": "best", "why": "бо", "mistake": None if ok else "артиклі"}
    elif "Make his weekly exam" in system: d = {"tasks": [{"q": f"E{i}", "expect": "e"} for i in range(8)]}
    elif "Grade his exam" in system: d = {"results": [{"points": 2 if i < 4 else 1, "best": "b"} for i in range(8)], "level": "B2", "weak": ["прийменники"], "comment": "Норм."}
    elif "speech recognition" in system: d = {"said": messages[-1]["content"][5:-6].replace("вітласька", "будь ласка"), "unsure": ["football"]}
    else: d = {"reply": "Bet <3", "better": "I'm good", "why": "коротше", "mistake": "артиклі", "remember": "bartender", "word": w("chat word")}
    return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text="```json\n" + json.dumps(d) + "\n```")], stop_reason="end_turn")

async def main():
    teacher.ai = types.SimpleNamespace(messages=types.SimpleNamespace(create=create))
    bot = Bot("1:a", session=Fake(), default=DefaultBotProperties(parse_mode="HTML"))
    dp, n = b.make_dispatcher(), 0
    user = {"id": 7, "is_bot": False, "first_name": "Y"}
    async def feed(**k):
        nonlocal n; n += 1
        await dp.feed_update(bot, Update.model_validate({"update_id": n, **k}))
    async def say(text, kind="private"):
        ent = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}] if text[0] == "/" else None
        await feed(message={"message_id": n + 1, "date": 0, "chat": {"id": 7, "type": kind}, "from": user, "text": text, "entities": ent})
    async def tap(data):
        await feed(callback_query={"id": "1", "from": user, "chat_instance": "1", "data": data, "message": {"message_id": 1, "date": 1, "chat": {"id": 7, "type": "private"}, "text": "x"}})
    msgs = lambda: [m for m in sent if type(m).__name__ == "SendMessage"]
    last = lambda: msgs()[-1].text

    await say("/start"); assert "рівень" in last()
    await tap("lvl:B1"); assert "b1w0" in last() and "&lt;3" in last()
    await say(b.B_WORD); assert "b1w1" in last()
    await say(b.B_EXAM); assert "хоча б 5" in last()
    for _ in range(9): await tap("word")                             # слова не закінчуються: AI додає ще
    assert "b2w0" in last() and batch[0] == 2
    await say(b.B_QUIZ); assert "b1w0" in last()
    marks = [x[0].callback_data for x in msgs()[-1].reply_markup.inline_keyboard]
    assert len(marks) == 4 == len(set(marks)) and all(len(x) <= 64 for x in marks)
    good = next(x for x in marks if x.split(":")[2] == "1")
    await tap(good); await tap(good); assert store.one("SELECT box FROM words WHERE id=?", int(good.split(":")[1]))["box"] == 1

    await say("I am good"); assert all(x in last() for x in ("Bet &lt;3", "🔧", "chat word"))
    await say("yo"); assert "chat word" not in last() and "bartender" in calls[-1][0] and len(calls[-1][1]) == 3
    assert store.weak(7)[0]["count"] == 2
    await say("/memory"); assert "bartender" in last()

    async def speak(seconds=5):
        await feed(message={"message_id": n + 1, "date": 0, "chat": {"id": 7, "type": "private"}, "from": user, "voice": {"file_id": "f", "file_unique_id": "u", "duration": seconds}})
    async def download(self, *a, **k): pass
    Bot.download = download
    heard = {"text": "I like <b>football", "unclear": ["football"]}
    async def hear(path): return heard
    real_hear, voice.hear = voice.hear, hear
    async def say_ok(text, path, speed=1.0): open(path, "wb").write(b"x")
    async def say_bad(*a): raise voice.VoiceError("x")
    voice.say = say_ok; k = len(sent); await speak()
    v = [m for m in sent[k:] if type(m).__name__ == "SendVoice"]; assert len(v) == 1 and "spoiler>Bet &lt;3" in v[0].caption and "Bet" not in last() and "🔧" in last()
    voice.say = say_bad
    k = len(msgs()); await speak(); assert "&lt;b&gt;football" in msgs()[k].text and "впевнений" in msgs()[k].text and "Bet" in last() and "transcript" in calls[-1][0]
    heard["text"] = "скажи, вітласька"; k = len(msgs()); await speak(); assert "будь ласка" in msgs()[k].text and calls[-1][1][-1]["content"] == "скажи, будь ласка" and "Bet" in calls[-2][0]
    broken[0] = True; k = len(msgs()); await speak(); assert "вітласька" in msgs()[k].text; broken[0] = False
    heard["text"] = ""; await speak(); assert "Нічого не розчув" in last()
    await speak(200); assert "Довгувато" in last()
    voice.hear = real_hear; voice.FOLDER = "/nope"; await speak(); assert "не вийшло розпізнати" in last()

    await say(b.B_LESSON); assert "1 з 4" in last()
    await say("good"); assert "✅" in last() and "2 з 4" in last()
    broken[0] = True; await say("good"); assert last() == b.OOPS and len(store.session(7)["answers"]) == 1; broken[0] = False
    await say("bad"); assert "❌" in last()
    await say("good"); await say("good"); assert "3 з 4" in last() and not store.session(7)

    await say(b.B_EXAM); assert "1 з 8" in last()
    for _ in range(7): await say("a")
    broken[0] = True; await say("a"); assert "збережено" in last(); broken[0] = False
    await say("давай"); assert "75 зі 100" in last() and "B1 → B2" in last() and not store.session(7)
    await say(b.B_LESSON); await tap("quit"); assert not store.session(7)
    await say(b.B_STATS); assert "75" in last() and "B2" in last() and "Стрік: 1" in last()
    await say("/time 9 10"); assert "Напиши так" in last()

    # розклад: кожне сповіщення 1 раз, у неділю ще й екзамен
    real = store.today(); sunday = real + timedelta(days=(6 - real.weekday()) % 7 + 7); store.today = lambda: sunday
    at = lambda h: datetime.combine(sunday, datetime.min.time(), store.TZ).replace(hour=h)
    async def push(h): k = len(msgs()); await b.tick(bot, at(h)); return [m.text for m in msgs()[k:]]
    assert not await push(6)
    assert len(await push(9)) == 1 and not await push(10)
    assert "sentence" in (await push(15))[0] and not await push(16)
    assert "екзамену" in (await push(18))[0] and not await push(19)
    assert "пам'ятаєш" in (await push(22))[0] 
    store.run("UPDATE students SET last_quiz=?", (sunday - timedelta(days=4)).isoformat())
    nag = await push(23); assert len(nag) == 1 and "3 дні" in nag[0] and not await push(23)
    w = store.widget(); assert w["streak"] == 0 and w["words"] > 5 and set(w) == {"streak", "best", "last", "word", "words", "days"}
    await say("yo"); assert store.widget()["streak"] == 1 and store.widget()["days"][-1] == store.widget()["last"] == sunday.isoformat()
    store.run("UPDATE students SET sent_nag=''"); assert not await push(23)     # позаймався: не чіпає
    import aiohttp
    os.environ["PORT"] = "18765"; r = await b.serve()
    async with aiohttp.ClientSession() as c, c.get("http://127.0.0.1:18765/widget") as a: assert (await a.json())["streak"] == 1
    await r.cleanup()

    # Groq: акцент збив мову, тоді друга спроба англійською; помилка Groq кидає VoiceError
    from aiohttp import web
    seen, langs = [], ["Welsh", "English"]
    async def groq(q):
        f = await q.post(); seen.append((q.headers["Authorization"], f.get("language"), f["file"].filename, f["model"]))
        return web.json_response({"text": " yo ", "language": langs[len(seen) - 1]}) if len(seen) < 3 else web.Response(status=429)
    app = web.Application(); app.router.add_post("/g", groq); r = web.AppRunner(app); await r.setup(); await web.TCPSite(r, "127.0.0.1", 18766).start()
    voice.GROQ = "http://127.0.0.1:18766/g"
    assert await voice.hear_groq(__file__, "k") == {"text": "yo", "language": "en", "unclear": []}
    assert seen == [("Bearer k", None, "voice.ogg", "whisper-large-v3"), ("Bearer k", "en", "voice.ogg", "whisper-large-v3")]
    try: await voice.hear_groq(__file__, "k"); assert False
    except voice.VoiceError: pass
    await r.cleanup()

    # AI лежить: слова беруться із запасу
    broken[0] = True; store.run("DELETE FROM words WHERE day IS NULL"); await say(b.B_WORD); assert "gonna" in last(); broken[0] = False
    b.AI_LIMIT = 0; k = len(calls); await say("yo"); assert len(calls) == k and "досить" in last()
    k = len(sent); await say("hi", "group"); assert len(sent) == k
    await say("/forget"); await say("/memory"); assert "Поки нічого" in last()
    await say("/stop"); assert store.one("SELECT active FROM students")["active"] == 0
    assert not b.busy
    print("OK")

asyncio.run(main())
