"""Трекеры воды и веса."""
from datetime import datetime

from .. import keyboards as K
from ..router import router
from ..services import calc, charts
from .base import fnum, parse_float

DEFAULT_WATER = 2000


# ======================= вода =======================
def water_kb():
    return K.kb([K.btn("🥛 +150", "water:add:150"), K.btn("🥤 +250", "water:add:250"),
                 K.btn("🍶 +500", "water:add:500")],
                [K.btn("✍️ Своё значение", "water:custom"), K.btn("↩️ Сбросить", "water:reset")],
                [K.BACK_MENU])


def water_text(ctx, prefix=""):
    u = ctx.user
    norm = calc.water_norm(u["weight"], u.get("activity")) if u.get("weight") else DEFAULT_WATER
    drunk = ctx.db.water_today(ctx.uid)
    pct = min(100, round(drunk * 100 / norm)) if norm else 0
    text = (f"{prefix}💧 **Вода сегодня**\n"
            f"{calc.progress_bar(drunk, norm)} {pct}%\n"
            f"Выпито: {drunk} мл из {norm} мл")
    if drunk >= norm:
        text += "\n\n🎉 Дневная норма выполнена!"
    else:
        text += f"\nОсталось: {norm - drunk} мл (≈{max(1, round((norm - drunk) / 250))} стак.)"
    if not u.get("weight"):
        text += "\n\nℹ️ Норма 2 л по умолчанию — укажи вес в профиле, посчитаю точнее."
    return text


def water(ctx):
    ctx.reply(water_text(ctx), water_kb())


def add_water(ctx, ml):
    if not 10 <= ml <= 3000:
        ctx.reply("⚠️ Укажи объём от 10 до 3000 мл.", water_kb())
        return
    ctx.clear_state()
    ctx.db.add_water(ctx.uid, ml)
    ctx.reply(water_text(ctx, f"✅ +{ml} мл\n\n"), water_kb())


@router.callback("water")
def cb_water(ctx, args):
    action = args[0] if args else ""
    if action == "add" and len(args) > 1 and args[1].isdigit():
        add_water(ctx, int(args[1]))
    elif action == "custom":
        ctx.set_state("water:input")
        ctx.reply("Сколько мл выпил? Напиши число, например 330.", K.cancel("water"))
    elif action == "reset":
        ctx.db.reset_water_today(ctx.uid)
        ctx.reply(water_text(ctx, "↩️ Счётчик за сегодня сброшен.\n\n"), water_kb())
    else:
        ctx.clear_state()
        water(ctx)


@router.state("water:input")
def st_water(ctx):
    v = parse_float(ctx.text, 10, 3000)
    if v is None:
        ctx.reply("⚠️ Напиши объём в мл от 10 до 3000, например 330.", K.cancel("water"))
        return
    add_water(ctx, int(v))


# ======================= вес =======================
def weight_kb():
    return K.kb([K.btn("✍️ Записать вес", "weight:input"), K.btn("📈 График", "weight:chart")],
                [K.BACK_MENU])


def weight_text(ctx, prefix=""):
    rows = ctx.db.weights(ctx.uid, limit=60)
    u = ctx.user
    if not rows:
        return (prefix + "⚖️ **Вес**\nЗаписей пока нет. Нажми «✍️ Записать вес» "
                "или просто напиши: «вес 72.5».")
    cur = rows[-1]["weight"]
    lines = [prefix + "⚖️ **Вес**", f"Сейчас: **{fnum(cur)} кг**"]
    if len(rows) > 1:
        first = rows[0]
        d = cur - first["weight"]
        since = datetime.fromisoformat(first["ts"]).strftime("%d.%m.%Y")
        lines.append(f"С {since}: {'+' if d > 0 else ''}{fnum(round(d, 1))} кг")
        lines.append("Динамика: " + charts.sparkline([r["weight"] for r in rows[-20:]]))
    if u.get("height"):
        b = calc.bmi(cur, u["height"])
        lo, hi = calc.healthy_weight_range(u["height"])
        lines.append(f"ИМТ: {b.value} — {b.category} {b.emoji}\nЗдоровый вес: {lo}–{hi} кг")
    lines.append(f"Записей: {len(rows)}")
    return "\n".join(lines)


def weight(ctx):
    ctx.reply(weight_text(ctx), weight_kb())


def log_weight(ctx, value):
    if value is None or not 30 <= value <= 300:
        ctx.reply("⚠️ Вес должен быть числом от 30 до 300 кг, например 72.5.", weight_kb())
        return
    prev = ctx.db.weights(ctx.uid, limit=1)
    ctx.clear_state()
    ctx.db.add_weight(ctx.uid, value)
    ctx.refresh_user()
    note = ""
    if prev:
        d = round(value - prev[-1]["weight"], 1)
        note = f" ({'+' if d > 0 else ''}{fnum(d)} кг с прошлого раза)" if d else " (без изменений)"
        goal = ctx.user.get("goal")
        if (goal == "lose" and d < 0) or (goal == "gain" and d > 0):
            note += " 👏 Движешься к цели!"
    ctx.reply(weight_text(ctx, f"✅ Записал {fnum(value)} кг{note}\n\n"), weight_kb())


def chart(ctx):
    rows = ctx.db.weights(ctx.uid, limit=60)
    if len(rows) < 2:
        ctx.reply("📈 Для графика нужно хотя бы две записи веса.", weight_kb())
        return
    rng = calc.healthy_weight_range(ctx.user["height"]) if ctx.user.get("height") else None
    png = charts.weight_chart(rows, rng)
    payload = ctx.app.png(png, "weight.png") if png else None
    if not payload:
        ctx.reply(weight_text(ctx) + "\n\n(картинку построить не удалось, показал текстом)", weight_kb())
        return
    ctx.reply(weight_text(ctx), weight_kb(), attachments=[{"type": "image", "payload": payload}])


@router.callback("weight")
def cb_weight(ctx, args):
    action = args[0] if args else ""
    if action == "input":
        ctx.set_state("weight:input")
        ctx.reply("Напиши свой вес в кг, например 72.5", K.cancel("weight"))
    elif action == "chart":
        chart(ctx)
    else:
        ctx.clear_state()
        weight(ctx)


@router.state("weight:input")
def st_weight(ctx):
    v = parse_float(ctx.text, 30, 300)
    if v is None:
        ctx.reply("⚠️ Напиши вес числом от 30 до 300, например 72.5", K.cancel("weight"))
        return
    log_weight(ctx, v)
