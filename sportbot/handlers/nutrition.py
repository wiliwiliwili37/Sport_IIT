"""Питание: суточная норма калорий и БЖУ, советы, пример меню."""
import random

from .. import keyboards as K
from .. import texts
from ..router import router
from ..services import calc
from .base import fnum


def menu_kb():
    return K.kb([K.btn("🍽 Моя норма КБЖУ", "food:norm")],
                [K.btn("💡 Совет", "food:tip"), K.btn("🥗 Пример меню", "food:menu")],
                [K.BACK_MENU])


def menu(ctx):
    ctx.reply("🍎 **Питание**\nВыбери, что нужно:", menu_kb())


def norm(ctx):
    u = ctx.user
    goal = u.get("goal")
    if not u.get("weight") or not goal:
        # Поведение из ChatActivity
        ctx.reply("🍎 Укажи свой вес и цель в профиле, чтобы я мог рассчитать калории!",
                  K.kb([K.btn("⚖️ Указать вес", "prof:edit:weight"), K.btn("🎯 Указать цель", "prof:edit:goal")],
                       [K.BACK_MENU]))
        return
    w = u["weight"]
    full = all(u.get(f) for f in ("gender", "age", "height", "activity"))
    if full:
        base = calc.bmr(w, u["height"], u["age"], u["gender"])
        maintenance = calc.tdee(w, u["height"], u["age"], u["gender"], u["activity"])
        method = (f"Базовый обмен (Миффлин — Сан Жеор): {base} ккал\n"
                  f"С учётом активности: ~{maintenance} ккал")
    else:
        # Упрощённая формула из Android-приложения: вес × 33
        maintenance = int(w * 33)
        method = f"Норма: ~{maintenance} ккал (упрощённо: вес × 33)"
    if full:
        target = calc.target_calories(maintenance, goal)
    else:  # смещения из ChatActivity: −400 для похудения, +500 для набора
        target = maintenance + {"lose": -400, "gain": 500}.get(goal, 0)
    m = calc.macros(target, w, goal)
    phrase = {"lose": "Для похудения ешь около", "gain": "Для набора массы ешь около"}.get(
        goal, "Для поддержания держи")
    text = (f"🍎 **Расчёт для веса {fnum(w)} кг**\n{method}\n\n"
            f"{phrase} **{target} ккал** в день.\n\n"
            f"🥩 Белки: {m.protein} г\n🧈 Жиры: {m.fat} г\n🍚 Углеводы: {m.carbs} г\n"
            f"💧 Вода: {calc.water_norm(w, u.get('activity')) / 1000:g} л")
    if not full:
        text += "\n\nℹ️ Заполни пол, возраст, рост и активность — посчитаю точнее по формуле Миффлина — Сан Жеора."
    kb = K.kb([K.btn("🥗 Пример меню", "food:menu"), K.btn("💡 Совет", "food:tip")],
              [K.btn("📝 Дополнить профиль", "prof:all")] if not full else [],
              [K.BACK_MENU])
    ctx.reply(text, kb)


def tip(ctx):
    ctx.reply(random.choice(texts.NUTRITION_TIPS),
              K.kb([K.btn("💡 Ещё совет", "food:tip"), K.btn("🍎 Питание", "food")], [K.BACK_MENU]))


def sample_menu(ctx):
    goal = ctx.user.get("goal") or "keep"
    ctx.reply(texts.SAMPLE_MENU.get(goal, texts.SAMPLE_MENU["keep"]) +
              "\n\nПорции подбирай под свою норму калорий.",
              K.kb([K.btn("🍽 Моя норма КБЖУ", "food:norm"), K.btn("🍎 Питание", "food")], [K.BACK_MENU]))


@router.command("/food")
def cmd_food(ctx, args):
    menu(ctx)


@router.callback("food")
def cb_food(ctx, args):
    action = args[0] if args else ""
    {"norm": norm, "tip": tip, "menu": sample_menu}.get(action, menu)(ctx)
