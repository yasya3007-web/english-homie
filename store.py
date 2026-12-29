"""База: учень, його слова, помилки, розмова, урок або екзамен."""
import json
import os
import sqlite3
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from slang import SLANG

TZ = ZoneInfo(os.getenv("TIMEZONE", "Europe/Kyiv"))
STEPS = [1, 3, 7, 14, 30, 60]  # через скільки днів повторити після правильних відповідей
HISTORY = 24
FIELDS = ("text", "say", "mean", "ex", "ex_ua", "tag", "formal")

db = sqlite3.connect(os.getenv("DB_PATH") or os.path.join(os.getenv("RAILWAY_VOLUME_MOUNT_PATH", ""), "bot.db"))
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS students(id INTEGER PRIMARY KEY, level TEXT DEFAULT 'B1', morning INT DEFAULT 9, evening INT DEFAULT 22,
  active INT DEFAULT 1, sent_morning TEXT DEFAULT '', sent_day TEXT DEFAULT '', sent_evening TEXT DEFAULT '', sent_exam TEXT DEFAULT '',
  streak INT DEFAULT 0, best INT DEFAULT 0, last_quiz TEXT DEFAULT '', ai_day TEXT DEFAULT '', ai_count INT DEFAULT 0, notes TEXT DEFAULT '[]');
CREATE TABLE IF NOT EXISTS words(id INTEGER PRIMARY KEY, user INT, text TEXT COLLATE NOCASE, say TEXT, mean TEXT, ex TEXT, ex_ua TEXT,
  tag TEXT, formal TEXT, day TEXT, box INT DEFAULT 0, due TEXT, UNIQUE(user, text));
CREATE TABLE IF NOT EXISTS mistakes(user INT, topic TEXT COLLATE NOCASE, sample TEXT, count INT DEFAULT 1, last TEXT, PRIMARY KEY(user, topic));
CREATE TABLE IF NOT EXISTS talk(id INTEGER PRIMARY KEY, user INT, role TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS sessions(user INTEGER PRIMARY KEY, kind TEXT, title TEXT, items TEXT, answers TEXT DEFAULT '[]', good INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS lessons(id INTEGER PRIMARY KEY, user INT, day TEXT, title TEXT);
CREATE TABLE IF NOT EXISTS practice(user INT, day TEXT, PRIMARY KEY(user, day));
CREATE TABLE IF NOT EXISTS exams(id INTEGER PRIMARY KEY, user INT, day TEXT, score INT, level TEXT);
""")

if "sent_nag" not in {c["name"] for c in db.execute("PRAGMA table_info(students)")}:  # база старшої версії
    db.execute("ALTER TABLE students ADD COLUMN sent_nag TEXT DEFAULT ''")


def today() -> date:
    return datetime.now(TZ).date()


def one(sql, *args):
    return db.execute(sql, args).fetchone()


def every(sql, *args):
    return db.execute(sql, args).fetchall()


def run(sql, *args):
    with db:
        return db.execute(sql, args).rowcount


def student(uid):
    run("INSERT INTO students(id) VALUES(?) ON CONFLICT(id) DO UPDATE SET active=1", uid)
    return one("SELECT * FROM students WHERE id=?", uid)


# ---------- слова ----------
def add_word(uid, w, learned_now=False) -> bool:
    """Додає слово в чергу (або одразу у вивчення). False, якщо таке вже є."""
    day = today().isoformat() if learned_now else None
    return run(f"INSERT OR IGNORE INTO words(user, {', '.join(FIELDS)}, day, due) VALUES(?,?,?,?,?,?,?,?,?,?)",
               uid, *(w[f] for f in FIELDS), day, day) > 0


def take_word(uid):
    """Наступне слово з черги: з цього моменту учень його вчить."""
    row = one("SELECT id FROM words WHERE user=? AND day IS NULL ORDER BY id LIMIT 1", uid)
    if not row:
        return None
    day = today().isoformat()
    run("UPDATE words SET day=?, due=? WHERE id=?", day, day, row["id"])
    return one("SELECT * FROM words WHERE id=?", row["id"])


def add_seed(uid) -> bool:
    return any(add_word(uid, s) for s in SLANG)


def due_word(uid):
    return one("SELECT * FROM words WHERE user=? AND due<=? ORDER BY due, id LIMIT 1", uid, today().isoformat())


def grade(uid, word_id, right) -> bool:
    """False, якщо це слово сьогодні вже перевірили."""
    now = today()
    row = one("SELECT box FROM words WHERE user=? AND id=? AND due<=?", uid, word_id, now.isoformat())
    if not row:
        return False
    days = STEPS[min(row["box"], len(STEPS) - 1)] if right else 1
    run("UPDATE words SET box=?, due=? WHERE id=?", row["box"] + 1 if right else 0, (now + timedelta(days=days)).isoformat(), word_id)
    practiced(uid)
    return True


def practiced(uid):
    now, u = today(), one("SELECT * FROM students WHERE id=?", uid)
    run("INSERT OR IGNORE INTO practice VALUES(?,?)", uid, now.isoformat())
    if u["last_quiz"] != now.isoformat():
        streak = u["streak"] + 1 if u["last_quiz"] == (now - timedelta(days=1)).isoformat() else 1
        run("UPDATE students SET streak=?, best=MAX(best, ?), last_quiz=? WHERE id=?", streak, streak, now.isoformat(), uid)


def missed(u) -> int:
    """Скільки повних днів учень пропустив. 0 = займався сьогодні або вчора."""
    return max((today() - date.fromisoformat(u["last_quiz"])).days - 1, 0) if u["last_quiz"] else 0


def widget() -> dict:
    """Дані для віджета на телефоні: публічні, тому без імен, id, розмов і помилок."""
    allowed = os.getenv("ALLOWED_IDS", "").replace(" ", "").split(",")[0]
    first = one("SELECT user FROM words ORDER BY id LIMIT 1")
    uid = int(allowed) if allowed else first and first["user"]
    u = uid and one("SELECT * FROM students WHERE id=?", uid)
    if not u:
        return {"streak": 0, "best": 0, "last": None, "words": 0, "word": None, "days": []}
    w = one("SELECT text, say, mean FROM words WHERE user=? AND day IS NOT NULL ORDER BY day DESC, id DESC LIMIT 1", uid)
    return {"streak": 0 if missed(u) else u["streak"], "best": u["best"], "last": u["last_quiz"] or None, "word": w and dict(w),
            "days": sorted({r["day"] for r in every("SELECT day FROM practice WHERE user=? ORDER BY day DESC LIMIT 14", uid)} | {u["last_quiz"]} - {""}),
            "words": one("SELECT COUNT(*) AS n FROM words WHERE user=? AND day IS NOT NULL", uid)["n"]}


# ---------- пам'ять учителя ----------
def add_mistake(uid, topic, sample):
    run("INSERT INTO mistakes(user, topic, sample, last) VALUES(?,?,?,?) ON CONFLICT(user, topic) DO UPDATE SET count=count+1, sample=excluded.sample, last=excluded.last",
        uid, topic[:60], sample[:200], today().isoformat())


def weak(uid, n=5):
    since = (today() - timedelta(days=30)).isoformat()
    return every("SELECT * FROM mistakes WHERE user=? AND last>=? ORDER BY count DESC, last DESC LIMIT ?", uid, since, n)


def add_note(uid, note):
    notes = json.loads(one("SELECT notes FROM students WHERE id=?", uid)["notes"])
    if note not in notes:
        run("UPDATE students SET notes=? WHERE id=?", json.dumps((notes + [note[:150]])[-20:], ensure_ascii=False), uid)


def about(uid) -> str:
    """Що вчитель знає про учня: іде в кожен запит до AI."""
    u = one("SELECT * FROM students WHERE id=?", uid)
    fresh = [r["text"] for r in every("SELECT text FROM words WHERE user=? AND day IS NOT NULL ORDER BY day DESC, id DESC LIMIT 12", uid)]
    errors = [f"{r['topic']} (x{r['count']}, e.g. {r['sample']})" for r in weak(uid)]
    return (f"Student level: {u['level']}\nFacts about him: {'; '.join(json.loads(u['notes'])) or 'none yet'}\n"
            f"Words he is learning now: {', '.join(fresh) or 'none yet'}\nHis repeated mistakes: {'; '.join(errors) or 'none yet'}")


def history(uid):
    return [{"role": r["role"], "content": r["text"]} for r in reversed(every("SELECT role, text FROM talk WHERE user=? ORDER BY id DESC LIMIT ?", uid, HISTORY))]


def save_talk(uid, text, reply):
    with db:
        db.executemany("INSERT INTO talk(user, role, text) VALUES(?,?,?)", [(uid, "user", text), (uid, "assistant", reply)])
        db.execute("DELETE FROM talk WHERE user=? AND id NOT IN (SELECT id FROM talk WHERE user=? ORDER BY id DESC LIMIT ?)", (uid, uid, HISTORY))


def spend(uid, limit) -> bool:
    """Денний ліміт запитів до AI."""
    day, u = today().isoformat(), one("SELECT ai_day, ai_count FROM students WHERE id=?", uid)
    count = u["ai_count"] if u["ai_day"] == day else 0
    if count >= limit:
        return False
    run("UPDATE students SET ai_day=?, ai_count=? WHERE id=?", day, count + 1, uid)
    return True


# ---------- урок і екзамен ----------
def open_session(uid, kind, title, items):
    run("INSERT OR REPLACE INTO sessions(user, kind, title, items) VALUES(?,?,?,?)", uid, kind, title, json.dumps(items, ensure_ascii=False))


def session(uid):
    row = one("SELECT * FROM sessions WHERE user=?", uid)
    return row and {**dict(row), "items": json.loads(row["items"]), "answers": json.loads(row["answers"])}


def save_answer(uid, answers, good=0):
    run("UPDATE sessions SET answers=?, good=good+? WHERE user=?", json.dumps(answers, ensure_ascii=False), good, uid)


def close_session(uid):
    run("DELETE FROM sessions WHERE user=?", uid)
