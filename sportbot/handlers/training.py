"""Тренировки: программа, тренировка дня, дневник и статистика."""
from datetime import date, timedelta

from .. import keyboards as K
from ..router import router
from ..services import calc, charts
from ..services import training as T
from .base import parse_float, ru_plural

MINUTES = [15, 30, 45, 60, 90]


def menu_kb():
    return K.kb(
        [K.btn("📋 Моя программа", "train:prog"), K.btn("🎲 Тренировка дня", "train:day")],
        [K.btn("✅ Отметить тренировку", "train:log"), K.btn("📊 Статистика", "train:stats")],
        [K.BACK_MENU],
    )


def after_kb():
    return K.kb([K.btn("✅ Отметить тренировку", "train:log"), K.btn("🏋️ Тренировки", "train")],
                [K.BACK_MENU])


def menu(ctx):
    ctx.reply("🏋️ **Тренировки**\nВыбери, что нужно:", menu_kb())


def program(ctx):
    u = ctx.user
    if not u.get("name") or not u.get("goal"):
        # Поведение из ChatActivity: без цели программу не составить
        ctx.reply("⚠️ Чтобы я составил программу, сначала зайди в профиль и выбери свою цель.",
                  K.kb([K.btn("🎯 Выбрать цель", "prof:edit:goal"), K.btn("📝 Заполнить профиль", "prof:all")],
                       [K.BACK_MENU]))
        return
    text = T.format_program(u["goal"], u.get("activity"), u.get("name"))
    if not u.get("activity"):
        text += "\n\nℹ️ Укажи активность в профиле — подберу уровень сложности."
    ctx.reply(text, after_kb())


def workout_day(ctx):
    u = ctx.user
    text = T.workout_of_day(u.get("goal") or "keep", u.get("activity"), f"{ctx.uid}:{ctx.db.today()}")
    ctx.reply(text, after_kb())


def log_kinds_kb():
    items = [K.btn(name, f"train:kind:{k}") for k, (name, _) in calc.WORKOUT_KINDS.items()]
    return K.kb(*K.grid(items, 2), [K.btn("⬅️ Назад", "train")])


def ask_minutes(ctx, kind):
    name = calc.WORKOUT_KINDS[kind][0]
    ctx.set_state("train:minutes", kind=kind)
    ctx.reply(f"{name}\nСколько минут длилась тренировка? Выбери или напиши число:",
              K.kb([K.btn(f"{m} мин", f"train:min:{kind}:{m}") for m in MINUTES],
                   [K.btn("⬅️ Назад", "train:log")]))


def save_workout(ctx, kind, minutes):
    ctx.clear_state()
    kcal = calc.workout_kcal(kind, minutes, ctx.user.get("weight"))
    ctx.db.add_workout(ctx.uid, kind, minutes, kcal)
    week = ctx.db.workouts(ctx.uid, days=7)
    streak = streak_days(ctx.db.workout_days(ctx.uid), date.fromisoformat(ctx.db.today()))
    name = calc.WORKOUT_KINDS[kind][0]
    note = "" if ctx.user.get("weight") else "\n(калории посчитаны для веса 70 кг — укажи свой вес в профиле)"
    ctx.reply(f"✅ Записал: {name}, {minutes} мин, ≈{kcal} ккал{note}\n\n"
              f"За 7 дней: {len(week)} {ru_plural(len(week), 'тренировка', 'тренировки', 'тренировок')}\n"
              f"🔥 Серия: {streak} {ru_plural(streak, 'день', 'дня', 'дней')} подряд",
              K.kb([K.btn("📊 Статистика", "train:stats"), K.btn("🏋️ Тренировки", "train")], [K.BACK_MENU]))


def streak_days(days, today):
    """Сколько дней подряд были тренировки (считая сегодня или вчера)."""
    have = {date.fromisoformat(d) for d in days}
    cur = today if today in have else today - timedelta(days=1)
    n = 0
    while cur in have:
        n += 1
        cur -= timedelta(days=1)
    return n


def stats(ctx):
    db = ctx.db
    today = date.fromisoformat(db.today())
    week, month = db.workouts(ctx.uid, days=7), db.workouts(ctx.uid, days=30)
    if not month:
        ctx.reply("📊 Пока нет записанных тренировок.\nПосле занятия нажми «✅ Отметить тренировку».",
                  K.kb([K.btn("✅ Отметить тренировку", "train:log")], [K.btn("⬅️ Назад", "train")]))
        return
    streak = streak_days(db.workout_days(ctx.uid), today)
    by_kind = {}
    for w in month:
        by_kind[w["kind"]] = by_kind.get(w["kind"], 0) + w["minutes"]
    fav = max(by_kind, key=by_kind.get)
    lines = [
        "📊 **Статистика тренировок**",
        f"За 7 дней: {len(week)} · {sum(w['minutes'] for w in week)} мин · ≈{sum(w['kcal'] for w in week)} ккал",
        f"За 30 дней: {len(month)} · {sum(w['minutes'] for w in month)} мин · ≈{sum(w['kcal'] for w in month)} ккал",
        f"🔥 Серия: {streak} {ru_plural(streak, 'день', 'дня', 'дней')} подряд",
        f"⭐ Любимое: {calc.WORKOUT_KINDS.get(fav, (fav,))[0]}",
    ]
    weekly = sum(w["minutes"] for w in week)
    lines.append(f"\nНорма ВОЗ — 150 мин в неделю: {calc.progress_bar(weekly, 150)} "
                 f"{min(100, round(weekly / 1.5))}%")
    lines.append("\n**Последние:**")
    for w in month[:5]:
        d = date.fromisoformat(w["day"]).strftime("%d.%m")
        lines.append(f"{d} — {calc.WORKOUT_KINDS.get(w['kind'], (w['kind'],))[0]}, {w['minutes']} мин")

    per_day = {}
    for w in db.workouts(ctx.uid, days=14):
        per_day[w["day"]] = per_day.get(w["day"], 0) + w["minutes"]
    series = [(today - timedelta(days=i), per_day.get((today - timedelta(days=i)).isoformat(), 0))
              for i in range(13, -1, -1)]
    att = None
    png = charts.workouts_chart(series)
    if png:
        payload = ctx.app.png(png, "workouts.png")
        if payload:
            att = [{"type": "image", "payload": payload}]
    ctx.reply("\n".join(lines), K.kb([K.btn("✅ Отметить тренировку", "train:log")],
                                     [K.btn("⬅️ Назад", "train"), K.BACK_MENU]), attachments=att)


@router.command("/train")
def cmd_train(ctx, args):
    menu(ctx)


@router.callback("train")
def cb_train(ctx, args):
    action = args[0] if args else ""
    if action == "prog":
        program(ctx)
    elif action == "day":
        workout_day(ctx)
    elif action == "log":
        ctx.clear_state()
        ctx.reply("✅ Какая была тренировка?", log_kinds_kb())
    elif action == "kind" and len(args) > 1 and args[1] in calc.WORKOUT_KINDS:
        ask_minutes(ctx, args[1])
    elif action == "min" and len(args) > 2 and args[1] in calc.WORKOUT_KINDS and args[2].isdigit():
        save_workout(ctx, args[1], int(args[2]))
    elif action == "stats":
        stats(ctx)
    else:
        ctx.clear_state()
        menu(ctx)


@router.state("train:minutes")
def st_minutes(ctx):
    _, data = ctx.state
    kind = data.get("kind")
    minutes = parse_float(ctx.text, 1, 600)
    if kind not in calc.WORKOUT_KINDS:
        ctx.clear_state()
        menu(ctx)
        return
    if minutes is None:
        ctx.reply("⚠️ Напиши длительность в минутах, например 40.", K.cancel("train"))
        return
    save_workout(ctx, kind, int(minutes))
