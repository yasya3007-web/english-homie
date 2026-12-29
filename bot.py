"""Homie: вчитель-кореш розмовної американської англійської в Telegram."""
import asyncio
import json
import logging
import os
import random
import tempfile
from datetime import datetime, timedelta
from html import escape

from dotenv import load_dotenv

load_dotenv()  # до імпорту store і teacher: вони читають змінні

from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramForbiddenError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (BotCommand, CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup,
                           KeyboardButton, Message, ReplyKeyboardMarkup)

import store
import teacher
import voice
from slang import SLANG, TAGS

AI_LIMIT = int(os.getenv("AI_LIMIT", os.getenv("CHAT_LIMIT", "100")))  # запитів до AI на день для одного учня
ALLOWED = {int(x) for x in os.getenv("ALLOWED_IDS", "").replace(" ", "").split(",") if x}
EXAM_DAY, EXAM_HOUR, EXAM_MIN_WORDS = 6, 18, 5  # неділя, 18:00

router = Router()
busy: set[int] = set()

B_WORD, B_QUIZ, B_LESSON, B_EXAM, B_STATS = "🔥 Нове слово", "🧠 Повторити", "🎓 Урок", "🏆 Екзамен", "📊 Прогрес"
MENU = ReplyKeyboardMarkup(resize_keyboard=True, input_field_placeholder="Пиши англійською, відповім", keyboard=[
    [KeyboardButton(text=B_LESSON), KeyboardButton(text=B_WORD)],
    [KeyboardButton(text=B_QUIZ), KeyboardButton(text=B_EXAM), KeyboardButton(text=B_STATS)]])


def keys(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=d) for t, d in row] for row in rows])


MORE = keys([("Ще одне 🔥", "word"), ("Повторити 🧠", "quiz")])
QUIT = keys([("Вийти", "quit")])
LEVELS = keys([("A1 нуль", "lvl:A1"), ("A2 базовий", "lvl:A2")], [("B1 середній", "lvl:B1"), ("B2 впевнений", "lvl:B2")], [("Не знаю, визнач сам", "lvl:B1")])
OOPS = "My bad, вчитель зараз не відповідає. Спробуй ще раз за хвилину."


async def thinking(bot, uid, job):
    """Один запит до AI за раз на учня, з лімітом. Повертає результат або None (учню вже пояснено)."""
    if teacher.ai is None:
        await bot.send_message(uid, "Вчитель ще спить: додай ANTHROPIC_API_KEY у .env")
        return None
    if uid in busy:
        await bot.send_message(uid, "Hold up, ще думаю над попереднім 😅")
        return None
    busy.add(uid)
    try:
        if not store.spend(uid, AI_LIMIT):
            await bot.send_message(uid, "Aight, на сьогодні досить. Hit me up tomorrow 🤙")
            return None
        await bot.send_chat_action(uid, "typing")
        return await job
    except teacher.TeacherError:
        await bot.send_message(uid, OOPS)
        return None
    finally:
        job.close()
        busy.discard(uid)


# ---------- слова ----------
def word_text(w, title="🔥 Нове слово"):
    return (f"{title}\n\n<b>{escape(w['text'])}</b>  [{escape(w['say'])}]\n{escape(w['mean'])}\n\n"
            f"💬 <i>{escape(w['ex'])}</i>\n{escape(w['ex_ua'])}\n\n{TAGS[w['tag']]}\n👔 Клієнту скажи: <b>{escape(w['formal'])}</b>")


async def next_word(uid):
    """Черга ніколи не порожня: AI додає по 10, а якщо він недоступний, беремо запас зі slang.py."""
    word = store.take_word(uid)
    if word:
        return word
    try:
        if store.spend(uid, AI_LIMIT):
            await teacher.new_words(uid)
    except teacher.TeacherError:
        pass
    word = store.take_word(uid)
    if not word:
        store.add_seed(uid)
        word = store.take_word(uid)
    return word


async def send_word(bot, uid, title="🔥 Нове слово"):
    if uid in busy:
        return
    busy.add(uid)
    try:
        await bot.send_chat_action(uid, "typing")
        w = await next_word(uid)
    finally:
        busy.discard(uid)
    await bot.send_message(uid, word_text(w, title) if w else "Нові слова зараз не завантажились. Спробуй трохи пізніше, а поки повтори старі.", reply_markup=MORE)


async def send_quiz(bot, uid, intro=""):
    w = store.due_word(uid)
    if not w:
        await bot.send_message(uid, intro + "На сьогодні все повторено ✅ Бери нове слово або просто пиши мені.", reply_markup=MORE)
        return
    pool = {r["mean"] for r in store.every("SELECT mean FROM words WHERE user=? ORDER BY RANDOM() LIMIT 12", uid)} | {s["mean"] for s in SLANG}
    options = [(m, 0) for m in random.sample(sorted(pool - {w["mean"]}), 3)] + [(w["mean"], 1)]
    random.shuffle(options)
    await bot.send_message(uid, f"{intro}🧠 Що означає <b>{escape(w['text'])}</b>?", reply_markup=keys(*[[(m, f"q:{w['id']}:{ok}:{i}")] for i, (m, ok) in enumerate(options)]))


# ---------- урок і екзамен ----------
async def ask_next(bot, uid, intro=""):
    s = store.session(uid)
    n = len(s["answers"])
    await bot.send_message(uid, f"{intro}✍️ {n + 1} з {len(s['items'])}\n{escape(s['items'][n]['q'])}", reply_markup=QUIT)


async def start_lesson(bot, uid):
    if store.session(uid):
        await ask_next_or_finish(bot, uid, "Спершу закінчимо це 👇\n\n")
        return
    d = await thinking(bot, uid, teacher.lesson(uid))
    if not d:
        return
    store.run("INSERT INTO lessons(user, day, title) VALUES(?,?,?)", uid, store.today().isoformat(), d["title"])
    store.open_session(uid, "lesson", d["title"], d["items"])
    examples = "\n".join("• " + escape(e) for e in d["examples"])
    await bot.send_message(uid, f"🎓 <b>{escape(d['title'])}</b>\n\n{escape(d['explain'])}\n\n{examples}")
    await ask_next(bot, uid)


async def start_exam(bot, uid):
    if store.session(uid):
        await ask_next_or_finish(bot, uid, "Спершу закінчимо це 👇\n\n")
        return
    n = store.one("SELECT COUNT(*) AS n FROM words WHERE user=? AND day IS NOT NULL", uid)["n"]
    if n < EXAM_MIN_WORDS:
        await bot.send_message(uid, f"Для екзамену треба хоча б {EXAM_MIN_WORDS} слів, а в тебе {n}. Бери ще 👇", reply_markup=MORE)
        return
    items = await thinking(bot, uid, teacher.exam(uid))
    if items:
        store.open_session(uid, "exam", "Екзамен", items)
        await ask_next(bot, uid, "🏆 <b>Екзамен</b>\nПиши без перекладача, оцінка в кінці.\n\n")


async def ask_next_or_finish(bot, uid, intro=""):
    s = store.session(uid)
    if len(s["answers"]) < len(s["items"]):
        await ask_next(bot, uid, intro)
    else:
        await finish_exam(bot, uid, s)


async def lesson_answer(bot, uid, s, said):
    item = s["items"][len(s["answers"])]
    r = await thinking(bot, uid, teacher.check_answer(uid, item, said))
    if not r or not store.session(uid):  # не перевірилось або учень вийшов: відповідь можна надіслати ще раз
        return
    if r["mistake"] and not r["ok"]:
        store.add_mistake(uid, r["mistake"], said)
    store.save_answer(uid, s["answers"] + [said], int(r["ok"]))
    note = f"{'✅' if r['ok'] else '❌'} <b>{escape(r['best'])}</b>\n{escape(r['why'])}\n\n"
    if len(s["answers"]) + 1 < len(s["items"]):
        await ask_next(bot, uid, note)
        return
    store.close_session(uid)
    store.practiced(uid)
    await bot.send_message(uid, f"{note}🎓 Урок закрито: {s['good'] + r['ok']} з {len(s['items'])}. Тепер встав це в розмову, просто пиши мені 👇")


async def exam_answer(bot, uid, s, said):
    if len(s["answers"]) < len(s["items"]):
        s["answers"].append(said)
        store.save_answer(uid, s["answers"])
    await ask_next_or_finish(bot, uid)


async def finish_exam(bot, uid, s):
    g = await thinking(bot, uid, teacher.grade_exam(uid, s["items"], s["answers"]))
    if not g:
        await bot.send_message(uid, "Відповіді збережено. Напиши будь-що, і я перевірю ще раз.")
        return
    old = store.student(uid)["level"]
    store.close_session(uid)
    store.practiced(uid)
    store.run("INSERT INTO exams(user, day, score, level) VALUES(?,?,?,?)", uid, store.today().isoformat(), g["score"], g["level"])
    store.run("UPDATE students SET level=? WHERE id=?", g["level"], uid)
    for topic in g["weak"]:
        store.add_mistake(uid, topic, "exam")
    lines = [f"{'✅🟡❌'[2 - r['points']]} {i + 1}. {escape(r['best'][:250])}" for i, r in enumerate(g["results"])]
    level = f"{old} → {g['level']}" if old != g["level"] else g["level"]
    await bot.send_message(uid, f"🏆 <b>{g['score']} зі 100</b> · рівень {level}\n\n" + "\n".join(lines)
                           + f"\n\n{escape(g['comment'])}" + (f"\n\n🎯 Наступний тиждень: {escape(', '.join(g['weak']))}" if g["weak"] else ""))


# ---------- команди ----------
@router.message(CommandStart())
async def start(m: Message):
    store.student(m.chat.id)
    await m.answer("Йо! Я Dre, твій AI-вчитель і кореш з Атланти 🤙\n\n💬 Пиши або кидай голосові англійською про що завгодно: відповім і поправлю\n"
                   "🔥 Тричі на день пишу сам: нове слово, практика, повторення\n🎓 Уроки роблю під твої помилки\n🏆 У неділю екзамен\n\nЧас: /time 9 22", reply_markup=MENU)
    await m.answer("Який у тебе рівень? Після екзамену я його уточню.", reply_markup=LEVELS)


@router.message(Command("word"))
@router.message(F.text == B_WORD)
async def word(m: Message, bot: Bot):
    store.student(m.chat.id)
    await send_word(bot, m.chat.id)


@router.message(Command("quiz"))
@router.message(F.text == B_QUIZ)
async def quiz(m: Message, bot: Bot):
    store.student(m.chat.id)
    await send_quiz(bot, m.chat.id)


@router.message(Command("lesson"))
@router.message(F.text == B_LESSON)
async def lesson(m: Message, bot: Bot):
    store.student(m.chat.id)
    await start_lesson(bot, m.chat.id)


@router.message(Command("exam"))
@router.message(F.text == B_EXAM)
async def exam(m: Message, bot: Bot):
    store.student(m.chat.id)
    await start_exam(bot, m.chat.id)


@router.message(Command("stats"))
@router.message(F.text == B_STATS)
async def stats(m: Message):
    uid = m.chat.id
    u = store.student(uid)
    n = store.one("SELECT COUNT(*) AS seen, COALESCE(SUM(box>=3),0) AS known FROM words WHERE user=? AND day IS NOT NULL", uid)
    marks = [str(r["score"]) for r in reversed(store.every("SELECT score FROM exams WHERE user=? ORDER BY id DESC LIMIT 6", uid))]
    alive = u["last_quiz"] >= (store.today() - timedelta(days=1)).isoformat()
    await m.answer(f"📈 Рівень: {u['level']}\n🔥 Стрік: {u['streak'] if alive else 0} (рекорд {u['best']})\n📚 Слів у роботі: {n['seen']}, засвоєно: {n['known']}\n"
                   f"🏆 Екзамени: {' → '.join(marks) or 'ще не було'}\n🎯 Слабкі місця: {escape(', '.join(r['topic'] for r in store.weak(uid, 3))) or 'ще збираю'}\n"
                   f"⏰ Пишу о {u['morning']}:00, {(u['morning'] + u['evening']) // 2}:00 і {u['evening']}:00")


@router.message(Command("time"))
async def set_time(m: Message, command: CommandObject):
    store.student(m.chat.id)
    try:
        morning, evening = map(int, (command.args or "").split())
        if not (0 <= morning and morning + 2 <= evening <= 23):
            raise ValueError
    except ValueError:
        await m.answer("Напиши так: /time 9 22\nСпершу година ранку, потім година вечора, між ними хоча б 2 години.")
        return
    store.run("UPDATE students SET morning=?, evening=? WHERE id=?", morning, evening, m.chat.id)
    await m.answer(f"Є! Слово о {morning}:00, практика о {(morning + evening) // 2}:00, повторення о {evening}:00 ⏰")


@router.message(Command("level"))
async def level(m: Message):
    store.student(m.chat.id)
    await m.answer("Обери рівень:", reply_markup=LEVELS)


@router.message(Command("memory"))
async def memory(m: Message):
    notes = json.loads(store.student(m.chat.id)["notes"])
    await m.answer("Що я про тебе пам'ятаю:\n" + "\n".join("• " + escape(n) for n in notes) + "\n\nСтерти це і розмову: /forget" if notes else "Поки нічого. Розкажи про себе 😎")


@router.message(Command("forget"))
async def forget(m: Message):
    store.run("DELETE FROM talk WHERE user=?", m.chat.id)
    store.run("UPDATE students SET notes='[]' WHERE id=?", m.chat.id)
    await m.answer("Bet, fresh start 🤙 Слова й прогрес лишились.")


@router.message(Command("stop"))
async def stop(m: Message):
    store.run("UPDATE students SET active=0 WHERE id=?", m.chat.id)
    await m.answer("Ок, більше не пишу першим. Повернутися: /start")


# ---------- кнопки під повідомленнями ----------
@router.callback_query()
async def tap(c: CallbackQuery, bot: Bot):
    uid, (what, *rest) = c.from_user.id, (c.data or "").split(":")
    store.student(uid)
    if what == "q" and len(rest) == 3:
        right = rest[1] == "1"
        if not store.grade(uid, int(rest[0]), right):
            await c.answer("На це вже відповів 😉")
            return
        await c.answer("🔥" if right else "Майже")
        w = store.one("SELECT * FROM words WHERE id=?", int(rest[0]))
        if isinstance(c.message, Message):
            await c.message.edit_text(f"{'✅ Facts!' if right else '❌ Ні. Завтра спитаю ще раз.'}\n\n<b>{escape(w['text'])}</b> = {escape(w['mean'])}\n<i>{escape(w['ex'])}</i>")
        await send_quiz(bot, uid)
        return
    await c.answer()
    if what == "lvl" and rest and rest[0] in ("A1", "A2", "B1", "B2"):
        store.run("UPDATE students SET level=? WHERE id=?", rest[0], uid)
        store.run("DELETE FROM words WHERE user=? AND day IS NULL", uid)  # черга була під старий рівень
        await bot.send_message(uid, f"Є, {rest[0]}. Погнали, ось перше 👇")
        await send_word(bot, uid)
    elif what == "word":
        await send_word(bot, uid)
    elif what == "quiz":
        await send_quiz(bot, uid)
    elif what == "exam":
        await start_exam(bot, uid)
    elif what == "quit":
        store.close_session(uid)
        await bot.send_message(uid, "Ок, вийшли. Повернемось, коли захочеш 🤙")


# ---------- розмова ----------
@router.message(F.text & ~F.text.startswith("/"))
async def talk(m: Message, bot: Bot):
    store.student(m.chat.id)
    await respond(m, bot, m.text[:1000])


@router.message(F.voice)
async def spoken(m: Message, bot: Bot):
    uid = m.chat.id
    store.student(uid)
    if m.voice.duration > voice.MAX_SECONDS:
        await m.answer(f"Довгувато 😅 Давай до {voice.MAX_SECONDS} секунд.")
        return
    await bot.send_chat_action(uid, "typing")
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "voice.ogg")
        try:
            await bot.download(m.voice, destination=path)
            heard = await voice.hear(path)
        except Exception as e:
            logging.error("voice failed: %s", e)
            await m.answer("My bad, не вийшло розпізнати голосове. Спробуй ще раз або напиши текстом.")
            return
    said, unsure = heard["text"][:1500], heard["unclear"]
    if not said:
        await m.answer("Нічого не розчув 🙉 Скажи ще раз, трохи голосніше.")
        return
    if teacher.ai and store.spend(uid, AI_LIMIT):
        try:
            clear = await teacher.understand(said, store.about(uid), before(uid))
            said, unsure = clear["said"], clear["unsure"]
        except teacher.TeacherError:
            pass  # лишається те, що почув Whisper
    note = f"🎙 <i>{escape(said)}</i>"
    if unsure:
        note += f"\n👂 Не впевнений, що правильно почув: <b>{escape(', '.join(unsure))}</b>"
    await m.answer(note)
    await respond(m, bot, said, spoken=True)


async def check_up():
    """Самоперевірка при старті: голос, слух і відновлення тексту. Результат у логах."""
    await voice.warm_up()
    if teacher.ai:
        try:
            r = await teacher.understand("я можу там димати, скажі, вітласька, і в мене вай хев а квесчен")
            logging.info("voice: Dre understands: %s", r["said"])
        except teacher.TeacherError as e:
            logging.error("understanding: NOT ready: %s", e)


def before(uid) -> str:
    """Про що зараз мова: питання уроку чи екзамену або остання репліка Dre."""
    s = store.session(uid)
    if s and len(s["answers"]) < len(s["items"]):
        return s["items"][len(s["answers"])]["q"]
    talk = store.history(uid)
    return talk[-1]["content"] if talk else ""


async def respond(m, bot, said, spoken=False):
    uid = m.chat.id
    s = store.session(uid)
    if s:
        await (lesson_answer if s["kind"] == "lesson" else exam_answer)(bot, uid, s, said)
        return
    r = await thinking(bot, uid, teacher.chat(uid, said, spoken))
    if not r:
        return
    store.save_talk(uid, said, r["reply"])
    store.practiced(uid)
    out = ""
    if r["better"]:
        out += f"\n\n🔧 <b>{escape(r['better'])}</b>" + (f"\n💡 {escape(r['why'])}" if r["why"] else "")
    if r["mistake"]:
        store.add_mistake(uid, r["mistake"], said)
    if r["remember"]:
        store.add_note(uid, r["remember"])
    if r["word"] and store.add_word(uid, r["word"], learned_now=True):
        out += f"\n\n➕ Додав у слова: <b>{escape(r['word']['text'])}</b> = {escape(r['word']['mean'])}"
    if spoken and await send_voice(bot, uid, r["reply"]):
        if out:
            await m.answer(out.strip())
        return
    await m.answer(escape(r["reply"]) + out)


async def send_voice(bot, uid, text) -> bool:
    """Dre відповідає голосовим, текст схований під спойлером. False, якщо не вийшло: тоді піде звичайний текст."""
    if len(text) > voice.MAX_SPOKEN or not voice.clean(text):
        return False
    slow = store.one("SELECT level FROM students WHERE id=?", uid)["level"] in ("A1", "A2")
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "dre.ogg")
        try:
            await bot.send_chat_action(uid, "record_voice")
            await voice.say(text, path, 0.85 if slow else 1.0)
            await bot.send_voice(uid, FSInputFile(path), caption=f"<tg-spoiler>{escape(text)}</tg-spoiler>")
            return True
        except TelegramForbiddenError:
            raise
        except Exception as e:
            logging.error("say failed: %s", e)
            return False


@router.message()
async def other(m: Message):
    await m.answer("Поки розумію текст і голосові 🎙")


# ---------- сповіщення ----------
async def practice(bot, uid):
    w = store.one("SELECT * FROM words WHERE user=? AND day IS NOT NULL ORDER BY day DESC, box, RANDOM() LIMIT 1", uid)
    if not w or store.session(uid):
        return
    text = f"Yo, use \"{w['text']}\" in a sentence about your day."
    store.save_talk(uid, "(time for practice)", text)
    await bot.send_message(uid, f"💬 {escape(text)}\n\nНапиши речення з <b>{escape(w['text'])}</b> ({escape(w['mean'])}), а я перевірю.")


def nag_text(u) -> str:
    """Чим довше учня нема, тим наполегливіший Dre."""
    days = store.missed(u)
    if days == 0 and u["streak"]:
        return f"🔥 Стрік {u['streak']} згорить опівночі.\n\nYo, one voice message. That's all I'm asking. Кинь мені одне речення про свій день."
    if days <= 1:
        return "Yo, you good? 👀\n\nСьогодні ще нуль практики. Одне голосове на 10 секунд, і день зараховано."
    if days <= 3:
        return f"Bro. {days} дні тиші.\n\nYou said you wanna sound American, right? Почни з малого: напиши мені «I'm back»."
    return f"Йо, це Dre. Тебе нема вже {days} дн.\n\nNo pressure, no judgment. Просто напиши «yo», і починаємо новий стрік 🤙"


async def tick(bot, now):
    day = now.date().isoformat()
    for u in store.every("SELECT * FROM students WHERE active=1"):
        uid, h, middle = u["id"], now.hour, (u["morning"] + u["evening"]) // 2

        def first(column):
            return store.run(f"UPDATE students SET {column}=? WHERE id=? AND {column}<>?", day, uid, day) > 0
        try:
            if now.weekday() == EXAM_DAY and EXAM_HOUR <= h < 23 and first("sent_exam"):
                if store.one("SELECT COUNT(*) AS n FROM words WHERE user=? AND day IS NOT NULL", uid)["n"] >= EXAM_MIN_WORDS:
                    await bot.send_message(uid, "🏆 Неділя, час екзамену. 8 питань, хвилин 10.", reply_markup=keys([("Погнали 🏆", "exam")]))
            if u["morning"] <= h < middle and first("sent_morning"):
                await send_word(bot, uid)
            elif middle <= h < u["evening"] and first("sent_day"):
                await practice(bot, uid)
            elif h >= u["evening"] and first("sent_evening") and store.due_word(uid) and not store.session(uid):
                await send_quiz(bot, uid, "🌙 Ну що, пам'ятаєш?\n\n")
            # не займався сьогодні: Dre приходить сам (якщо пропав надовго, то раз на 3 дні)
            if h >= min(u["evening"] + 1, 23) and u["last_quiz"] and u["last_quiz"] != day and first("sent_nag"):
                if store.missed(u) <= 4 or store.missed(u) % 3 == 0:
                    await bot.send_message(uid, nag_text(u))
        except TelegramForbiddenError:
            store.run("UPDATE students SET active=0 WHERE id=?", uid)
        except Exception:
            logging.exception("push to %s failed", uid)


async def scheduler(bot):
    while True:
        await tick(bot, datetime.now(store.TZ))
        await asyncio.sleep(30)


async def serve():
    """Сторінка /widget для віджета. Працює, лише якщо хостинг дав PORT."""
    if not os.getenv("PORT"):
        return None
    app = web.Application()
    app.router.add_get("/widget", lambda _: _json())
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.environ["PORT"])).start()
    logging.info("widget: ready")
    return runner


async def _json():
    return web.json_response(store.widget(), headers={"Cache-Control": "no-store"})


async def private_only(handler, event, data):
    """Тільки особисті чати, і тільки свої, якщо задано ALLOWED_IDS."""
    chat = event.chat if isinstance(event, Message) else event.message.chat if event.message else None
    if chat is None or chat.type != "private" or (ALLOWED and event.from_user.id not in ALLOWED):
        return
    return await handler(event, data)


def make_dispatcher() -> Dispatcher:
    dp = Dispatcher()
    router.message.outer_middleware(private_only)
    router.callback_query.outer_middleware(private_only)
    dp.include_router(router)
    return dp


async def main():
    logging.basicConfig(level=logging.INFO)
    bot = Bot(os.environ["BOT_TOKEN"], default=DefaultBotProperties(parse_mode="HTML"))
    await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in [
        ("lesson", "Урок"), ("word", "Нове слово"), ("quiz", "Повторити"), ("exam", "Екзамен"), ("stats", "Прогрес"), ("level", "Змінити рівень"),
        ("time", "Час: /time 9 22"), ("memory", "Що вчитель пам'ятає"), ("forget", "Стерти пам'ять"), ("stop", "Не писати першим")]])
    task, check = asyncio.create_task(scheduler(bot)), asyncio.create_task(check_up())
    runner = await serve()
    try:
        await make_dispatcher().start_polling(bot)
    finally:
        task.cancel()
        check.cancel()
        if runner:
            await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
