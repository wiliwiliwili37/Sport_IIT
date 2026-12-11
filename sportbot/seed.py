"""Начальные данные (из Android-приложения) и перенос профилей из первой версии бота."""
import json
import logging

log = logging.getLogger("seed")

# События из MainActivity.kt
EVENTS = [
    dict(title="Турнир по волейболу", image_file="volleyball.jpg",
         description="Ежегодный турнир среди студентов ИИТ. Команды по 6 человек.",
         date_text="20 октября 2023", place="Спортзал, 3-й этаж",
         rules="1. Команда состоит из 6 человек\n2. Матч играется до 25 очков\n"
               "3. Разрешено 3 касания мяча\n4. Запрещено заступать за линию",
         contacts="Организатор: Иванов Петр\nТелефон: +7 (999) 123-45-67"),
    dict(title="Шахматный турнир", image_file="chess.jpg",
         description="Отборочные игры для участия в университетском первенстве.",
         date_text="Каждую среду", place="Ауд. 305, лев. корпус, 3",
         rules="1. Контроль времени: 10 мин + 5 сек на ход\n2. Система швейцарская\n"
               "3. 7 туров\n4. Обязательна запись партий",
         contacts="Организатор: Сидорова Анна\nТелефон: +7 (999) 987-65-43"),
]

# Расписание из ChatActivity.kt: (день недели 0=ПН, время, секция)
SCHEDULE = [
    (0, "10:00", "Волейбол", "Спортзал, 3-й этаж"),
    (1, "14:00", "Футзал", "Спортзал"),
    (2, "12:00", "Шахматы", "Ауд. 305, лев. корпус, 3"),
    (4, "16:00", "Бег", "Стадион"),
]

GOAL_FROM_TEXT = {"Похудеть": "lose", "Набрать массу": "gain", "Поддержание формы": "keep"}


def ensure(db, cfg):
    if db.get_kv("seeded") != "1":
        for e in EVENTS:
            db.add_event(**e)
        for wd, tm, title, place in SCHEDULE:
            db.add_schedule(wd, tm, title, place)
        db.set_kv("seeded", "1")
        log.info("Добавлены начальные события и расписание")
    migrate_v1(db, cfg)


def _num(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def migrate_v1(db, cfg):
    """Первая версия хранила профили в data/state.json — переносим их в базу один раз."""
    old = cfg.data_dir / "state.json"
    if not old.exists() or db.get_kv("migrated_v1") == "1":
        return
    try:
        data = json.loads(old.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    n = 0
    for uid, p in (data.get("profiles") or {}).items():
        if not str(uid).isdigit():
            continue
        uid = int(uid)
        db.touch_user(uid, p.get("name"))
        age = _num(p.get("age"))
        db.update_user(uid, name=p.get("name") or None, age=int(age) if age else None,
                       height=_num(p.get("height")), goal=GOAL_FROM_TEXT.get(p.get("goal")))
        w = _num(p.get("weight"))
        if w:
            db.add_weight(uid, w)
        n += 1
    if data.get("marker") is not None:
        db.set_kv("marker", str(data["marker"]))
    db.set_kv("migrated_v1", "1")
    old.rename(old.with_suffix(".json.bak"))
    log.info("Перенесено профилей из первой версии: %d", n)
