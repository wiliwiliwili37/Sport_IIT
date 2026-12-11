"""Профиль пользователя (замена ProfileActivity + UserPrefs).

Полное заполнение — пошаговый диалог; каждое поле можно изменить отдельно.
Текстовые поля вводятся сообщением, остальные выбираются кнопками.
"""
from .. import keyboards as K
from ..router import router
from ..services import calc
from .base import FIELD_NAMES, clean, fnum, parse_float

WIZARD = ["name", "gender", "age", "height", "weight", "activity", "goal"]

TEXT_FIELDS = {
    # поле: (вопрос, проверка, текст ошибки)
    "name": ("Как тебя зовут?", lambda t: clean(t, 40) or None, "Имя не может быть пустым."),
    "age": ("Сколько тебе лет?", lambda t: (lambda v: int(v) if v else None)(parse_float(t, 10, 100)),
            "Введи возраст числом от 10 до 100, например 20."),
    "height": ("Твой рост в сантиметрах?", lambda t: parse_float(t, 100, 250),
               "Введи рост в см от 100 до 250, например 178."),
    "weight": ("Твой вес в килограммах?", lambda t: parse_float(t, 30, 300),
               "Введи вес в кг от 30 до 300, например 70 или 70.5."),
}


def choice_kb(field, wizard):
    tail = [K.btn("✖️ Отмена", "prof:cancel")]
    if field == "gender":
        rows = [[K.btn("👨 Мужской", "prof:set:gender:m"), K.btn("👩 Женский", "prof:set:gender:f")]]
    elif field == "activity":
        rows = [[K.btn(name, f"prof:set:activity:{key}")] for key, (name, _, _) in calc.ACTIVITY.items()]
    else:  # goal
        rows = [[K.btn(name, f"prof:set:goal:{key}")] for key, name in calc.GOALS.items()]
    return K.kb(*rows, tail)


QUESTIONS = {
    "gender": "Укажи пол — он нужен для точного расчёта калорий:",
    "activity": "Какой у тебя уровень физической активности?",
    "goal": "Какая у тебя цель?",
}


def profile_text(u):
    if not u or not (u.get("name") or u.get("goal")):
        return "👤 **Профиль ещё не заполнен.**\nЗаполни его — и я составлю программу и посчитаю калории."
    act = calc.ACTIVITY.get(u.get("activity"), ("—",))[0]
    lines = [
        "👤 **Твой профиль**",
        f"Имя: {u.get('name') or '—'}",
        f"Пол: {calc.GENDERS.get(u.get('gender'), '—')}",
        f"Возраст: {u.get('age') or '—'}",
        f"Рост: {fnum(u.get('height'))} см",
        f"Вес: {fnum(u.get('weight'))} кг",
        f"Активность: {act}",
        f"Цель: {calc.GOALS.get(u.get('goal'), '—')}",
    ]
    if u.get("weight") and u.get("height"):
        b = calc.bmi(u["weight"], u["height"])
        lines.append(f"\nИМТ: {b.value} — {b.category} {b.emoji}")
    missing = calc.missing_fields(u, WIZARD)
    if missing:
        lines.append("\nНе заполнено: " + ", ".join(FIELD_NAMES[f] for f in missing))
    return "\n".join(lines)


def profile_kb():
    edit = [K.btn(f"✏️ {FIELD_NAMES[f].capitalize()}", f"prof:edit:{f}") for f in WIZARD]
    return K.kb([K.btn("📝 Заполнить заново", "prof:all")], *K.grid(edit, 3), [K.BACK_MENU])


def show(ctx):
    ctx.reply(profile_text(ctx.user), profile_kb())


def ask(ctx, field, wizard):
    """Задать вопрос про поле field. wizard=True — это шаг полного заполнения."""
    step = f" (шаг {WIZARD.index(field) + 1} из {len(WIZARD)})" if wizard else ""
    if field in TEXT_FIELDS:
        ctx.set_state(f"prof:{field}", wizard=wizard)
        cur = ctx.user.get(field)
        hint = f"\nСейчас: {fnum(cur) if isinstance(cur, float) else cur}" if cur not in (None, "") else ""
        ctx.reply(f"✏️ {TEXT_FIELDS[field][0]}{step}{hint}", K.cancel("prof:cancel"))
    else:
        ctx.set_state(f"prof:{field}", wizard=wizard)
        ctx.reply(f"✏️ {QUESTIONS[field]}{step}", choice_kb(field, wizard))


def saved(ctx, field, wizard):
    """Поле сохранено: следующий шаг мастера или снова профиль."""
    ctx.refresh_user()
    if wizard:
        i = WIZARD.index(field)
        if i + 1 < len(WIZARD):
            ask(ctx, WIZARD[i + 1], True)
            return
        ctx.clear_state()
        ctx.app.db.log_action(ctx.uid, "profile_done")
        ctx.reply("✅ Профиль сохранен!\n\n" + profile_text(ctx.user), K.main_menu(ctx.is_admin))
        return
    ctx.clear_state()
    ctx.reply("✅ Сохранено.\n\n" + profile_text(ctx.user), profile_kb())


def store(ctx, field, value):
    if field == "weight":
        ctx.db.add_weight(ctx.uid, value)  # вес из профиля попадает и в историю веса
    else:
        ctx.db.update_user(ctx.uid, **{field: value})


@router.command("/profile")
def cmd_profile(ctx, args):
    show(ctx)


@router.callback("prof")
def cb_profile(ctx, args):
    if not args:
        show(ctx)
    elif args[0] == "all":
        ask(ctx, WIZARD[0], True)
    elif args[0] == "edit" and len(args) > 1 and args[1] in WIZARD:
        ask(ctx, args[1], False)
    elif args[0] == "set" and len(args) > 2:
        field, value = args[1], args[2]
        valid = {"gender": calc.GENDERS, "activity": calc.ACTIVITY, "goal": calc.GOALS}
        if field not in valid or value not in valid[field]:
            show(ctx)
            return
        state, data = ctx.state
        wizard = bool(data.get("wizard")) and state == f"prof:{field}"
        store(ctx, field, value)
        saved(ctx, field, wizard)
    elif args[0] == "cancel":
        ctx.clear_state()
        ctx.refresh_user()
        ctx.reply("Изменение профиля отменено.\n\n" + profile_text(ctx.user), profile_kb())
    else:
        show(ctx)


@router.state("prof:name", "prof:age", "prof:height", "prof:weight")
def st_text_field(ctx):
    state, data = ctx.state
    field = state.split(":")[1]
    question, check, err = TEXT_FIELDS[field]
    value = check(ctx.text) if ctx.text else None
    if value is None:
        ctx.reply("⚠️ " + err, K.cancel("prof:cancel"))
        return
    store(ctx, field, value)
    saved(ctx, field, bool(data.get("wizard")))


@router.state("prof:gender", "prof:activity", "prof:goal")
def st_choice_field(ctx):
    state, data = ctx.state
    field = state.split(":")[1]
    ctx.reply("Выбери вариант кнопкой ниже 👇", choice_kb(field, data.get("wizard")))
