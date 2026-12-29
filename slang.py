"""База фраз. Щоб додати свою, допиши рядок у КІНЕЦЬ списку (порядок не міняй: номер рядка є id фрази).

Поля: фраза, як звучить, значення, приклад, переклад прикладу, мітка, нейтральний варіант (для клієнтів)
Мітки: ok = кажи сміливо, friends = тільки з друзями, listen = розумій, але краще не кажи
"""

TAGS = {
    "ok": "🟢 Кажи сміливо",
    "friends": "🟡 Тільки з друзями",
    "listen": "🔴 Розумій, але краще не кажи",
}

_RAW = [
    ("gonna", "ґанна", "збираюся (going to)", "I'm gonna hit the gym.", "Я збираюся в зал.", "ok", "going to"),
    ("no cap", "ноу кеп", "без брехні, серйозно", "That burger was the best, no cap.", "Той бургер був найкращий, без брехні.", "friends", "honestly"),
    ("wanna", "уанна", "хочу (want to)", "You wanna grab some food?", "Хочеш перекусити?", "ok", "want to"),
    ("lowkey", "лоукі", "трохи, потайки", "I'm lowkey tired of this place.", "Я, якщо чесно, трохи втомився від цього місця.", "friends", "kind of"),
    ("bet", "бет", "домовились, окей", "\"Pull up at 8.\" \"Bet.\"", "«Під'їжджай на 8». «Домовились».", "friends", "sounds good"),
    ("gotta", "ґара", "мушу (have got to)", "I gotta bounce, it's late.", "Мушу йти, вже пізно.", "ok", "have to"),
    ("my bad", "май бед", "моя провина, сорі", "My bad, I forgot to text you.", "Сорі, забув тобі написати.", "ok", "my apologies"),
    ("tryna", "трайна", "намагаюся, хочу (trying to)", "I'm tryna get some sleep.", "Я намагаюся поспати.", "friends", "trying to"),
    ("pull up", "пулап", "приїхати, підтягнутися", "Pull up to my place tonight.", "Підтягуйся до мене сьогодні.", "friends", "come over"),
    ("I'm down", "айм даун", "я за, я в ділі", "Pizza? I'm down.", "Піца? Я за.", "ok", "I'd love to"),
    ("lemme", "лемі", "дай мені (let me)", "Lemme check real quick.", "Дай швидко гляну.", "ok", "let me"),
    ("deadass", "дедес", "на повному серйозі (Нью-Йорк)", "I'm deadass, he really said that.", "Я на повному серйозі, він справді так сказав.", "friends", "seriously"),
    ("hit me up", "гіт мі ап", "напиши або набери мене", "Hit me up when you're free.", "Набери, як будеш вільний.", "ok", "get in touch"),
    ("ain't", "ейнт", "не є, немає (is not, have not)", "It ain't that deep.", "Не все так серйозно.", "friends", "isn't"),
    ("I feel you", "ай філ ю", "розумію тебе", "Long day? I feel you.", "Важкий день? Розумію тебе.", "ok", "I understand"),
    ("slaps", "слепс", "качає, дуже круте (про музику, їжу)", "This track slaps.", "Цей трек качає.", "friends", "is great"),
    ("kinda", "кайнда", "типу, трохи (kind of)", "It's kinda cold in here.", "Тут трохи холодно.", "ok", "somewhat"),
    ("chill", "чіл", "розслаблятися; спокійний", "We just chilled at home.", "Ми просто чілили вдома.", "ok", "relax"),
    ("y'all", "йол", "ви всі (you all)", "What are y'all doing tonight?", "Що ви всі робите ввечері?", "ok", "all of you"),
    ("on point", "он пойнт", "ідеально, в точку", "Your English is on point.", "Твоя англійська ідеальна.", "ok", "excellent"),
    ("salty", "солті", "ображений, злий через дрібницю", "Why you so salty? It's just a game.", "Чого такий ображений? Це просто гра.", "friends", "upset"),
    ("dunno", "данно", "не знаю (don't know)", "I dunno what to say.", "Не знаю, що сказати.", "ok", "I'm not sure"),
    ("flex", "флекс", "вихвалятися, понтуватися", "He's flexing his new car.", "Він понтується новою тачкою.", "friends", "show off"),
    ("hang out", "генґ аут", "тусити, проводити час", "Let's hang out this weekend.", "Давай потусимо на вихідних.", "ok", "spend time together"),
    ("I'm dead", "айм дед", "помираю зі сміху", "Did you see his face? I'm dead.", "Бачив його обличчя? Я помираю.", "friends", "that's hilarious"),
    ("sketchy", "скечі", "підозрілий, стрьомний", "That website looks sketchy.", "Той сайт виглядає підозріло.", "ok", "suspicious"),
    ("What's good?", "вац ґуд", "як воно? (привітання)", "Yo, what's good?", "Йо, як воно?", "friends", "How are you?"),
    ("outta", "аутта", "з, геть з (out of)", "Let's get outta here.", "Валимо звідси.", "ok", "out of"),
    ("drip", "дріп", "стильний одяг, крутий вигляд", "Check out his drip.", "Глянь, як він вдягнений.", "friends", "great style"),
    ("I got you", "ай ґатчу", "я допоможу, все зроблю", "Need a ride? I got you.", "Треба підвезти? Я допоможу.", "ok", "I'll take care of it"),
    ("mid", "мід", "посередній, так собі", "The movie was mid.", "Фільм був так собі.", "friends", "average"),
    ("finna", "фінна", "ось-ось зроблю (fixing to)", "I'm finna leave.", "Я вже збираюся йти.", "listen", "about to"),
    ("catch up", "кетч ап", "поговорити, дізнатися новини", "Let's catch up over coffee.", "Давай побалакаємо за кавою.", "ok", "talk soon"),
    ("the opps", "зе опс", "вороги, суперники (з репу)", "He was talking about the opps.", "Він говорив про ворогів.", "listen", "rivals"),
    ("broke", "броук", "без грошей, на мілині", "I'm broke till Friday.", "Я на мілині до п'ятниці.", "ok", "low on money"),
    ("for real", "фо ріл", "справді, реально", "You quit your job? For real?", "Ти звільнився? Реально?", "ok", "really"),
    ("whip", "віп", "тачка (з репу)", "That's a clean whip.", "Класна тачка.", "friends", "car"),
    ("bail", "бейл", "злитися, не прийти", "He bailed on us again.", "Він знову нас злив.", "ok", "cancel"),
    ("no biggie", "ноу біґі", "нічого страшного", "You're late, but no biggie.", "Ти запізнився, але нічого страшного.", "ok", "no problem"),
    ("the crib", "зе кріб", "хата, дім", "I'm at the crib.", "Я на хаті.", "friends", "home"),
]

_KEYS = ("text", "say", "mean", "ex", "ex_ua", "tag", "formal")
SLANG = [dict(zip(_KEYS, row), id=i) for i, row in enumerate(_RAW)]
