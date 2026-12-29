# Homie: вчитель-кореш англійської в Telegram

## Запуск
1. У @BotFather: `/newbot`, скопіюй токен.
2. Скопіюй `.env.example` у `.env`, встав `BOT_TOKEN` і `ANTHROPIC_API_KEY`.
3. `pip install -r requirements.txt`
4. `python bot.py`

## Railway
1. New Project, Deploy from GitHub, обери цей репозиторій. Команда старту вже в `railway.json`.
2. Variables: `BOT_TOKEN`, `ANTHROPIC_API_KEY`.
3. Додай Volume з mount path `/data`. База сама ляже туди, і прогрес не зникне після деплою.

Запускай лише одну копію бота: дві з одним токеном конфліктують.

## Де що міняти
- `teacher.py`: характер учителя (`PERSONA`), теми тижнів (`THEMES`), як робляться уроки й екзамен
- `bot.py`: день і година екзамену (`EXAM_DAY`, `EXAM_HOUR`)
- `slang.py`: запасні 40 фраз, коли AI недоступний

Перевірка після змін: `python test_bot.py`
