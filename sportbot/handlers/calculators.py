"""Калькуляторы: ИМТ, калории, норма воды, пульсовые зоны."""
from .. import keyboards as K
from ..router import router
from ..services import calc
from .base import fnum, need_profile


def menu_kb():
    return K.kb([K.btn("📏 ИМТ и здоровый вес", "calc:bmi"), K.btn("🔥 Калории и БЖУ", "food:norm")],
                [K.btn("💧 Норма воды", "calc:water"), K.btn("❤️ Пульсовые зоны", "calc:pulse")],
                [K.BACK_MENU])


def back_kb():
    return K.kb([K.btn("⬅️ Калькуляторы", "calc"), K.BACK_MENU])


def menu(ctx):
    ctx.reply("🧮 **Калькуляторы**\nВсе расчёты берут данные из твоего профиля.", menu_kb())


def bmi(ctx):
    if not need_profile(ctx, ["weight", "height"], "посчитать ИМТ"):
        return
    u = ctx.user
    b = calc.bmi(u["weight"], u["height"])
    lo, hi = calc.healthy_weight_range(u["height"])
    scale = ("<18.5 — недостаток · 18.5–24.9 — норма · 25–29.9 — избыток · 30+ — ожирение")
    text = (f"📏 **Индекс массы тела**\n"
            f"Рост {fnum(u['height'])} см, вес {fnum(u['weight'])} кг\n\n"
            f"ИМТ = **{b.value}** — {b.category} {b.emoji}\n"
            f"Здоровый вес для твоего роста: {lo}–{hi} кг\n\n"
            f"Шкала ВОЗ: {scale}\n\n"
            "ℹ️ ИМТ не учитывает мышечную массу: у спортсменов он может быть завышен.")
    ctx.reply(text, back_kb())


def water(ctx):
    if not need_profile(ctx, ["weight"], "посчитать норму воды"):
        return
    u = ctx.user
    n = calc.water_norm(u["weight"], u.get("activity"))
    ctx.reply(f"💧 **Норма воды**: около **{n / 1000:g} л** в день\n"
              f"(30 мл на кг веса + добавка за активность)\n\n"
              "В жару и в дни тренировок пей больше — примерно +0,5 л на час занятий.",
              K.kb([K.btn("💧 Трекер воды", "water")], [K.btn("⬅️ Калькуляторы", "calc"), K.BACK_MENU]))


def pulse(ctx):
    if not need_profile(ctx, ["age"], "рассчитать пульсовые зоны"):
        return
    hr, zones = calc.heart_zones(ctx.user["age"])
    lines = [f"❤️ **Пульсовые зоны**", f"Максимальный пульс (формула Танаки): **{hr}** уд/мин\n"]
    for name, a, b in zones:
        lines.append(f"{name}: {a}–{b}")
    lines.append("\nДля жиросжигания и выносливости больше всего подходит зона 2, "
                 "для развития скорости — зоны 3–4.")
    ctx.reply("\n".join(lines), back_kb())


@router.callback("calc")
def cb_calc(ctx, args):
    action = args[0] if args else ""
    {"bmi": bmi, "water": water, "pulse": pulse}.get(action, menu)(ctx)
