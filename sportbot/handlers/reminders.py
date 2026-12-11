"""Настройки напоминаний (их отправляет фоновый планировщик scheduler.py)."""
import re

from .. import keyboards as K
from ..router import router

TIMES = ["07:00", "08:00", "12:00", "17:00", "18:00", "19:00", "20:00", "21:00"]


def text(u):
    w = "🔔 включено" if u.get("remind_workout") else "🔕 выключено"
    e = "🔔 включено" if u.get("remind_events") else "🔕 выключено"
    return ("⏰ **Напоминания**\n\n"
            f"Тренировка каждый день в {u.get('remind_time') or '18:00'}: {w}\n"
            "(не напомню, если тренировка уже отмечена в этот день)\n\n"
            f"О событиях, на которые ты записан, — за сутки: {e}")


def kb(u):
    return K.kb(
        [K.btn("🔕 Выкл. тренировки" if u.get("remind_workout") else "🔔 Вкл. тренировки", "rem:w"),
         K.btn(f"🕐 Время: {u.get('remind_time') or '18:00'}", "rem:time")],
        [K.btn("🔕 Выкл. о событиях" if u.get("remind_events") else "🔔 Вкл. о событиях", "rem:e")],
        [K.BACK_MENU])


def show(ctx, prefix=""):
    ctx.refresh_user()
    ctx.reply(prefix + text(ctx.user), kb(ctx.user))


@router.callback("rem")
def cb_rem(ctx, args):
    action = args[0] if args else ""
    u = ctx.user
    if action == "w":
        ctx.db.update_user(ctx.uid, remind_workout=0 if u.get("remind_workout") else 1)
        show(ctx)
    elif action == "e":
        ctx.db.update_user(ctx.uid, remind_events=0 if u.get("remind_events") else 1)
        show(ctx)
    elif action == "time":
        ctx.set_state("rem:time")
        btns = [K.btn(t, f"rem:set:{t.replace(':', '-')}") for t in TIMES]
        ctx.reply("Во сколько напоминать? Выбери или напиши время, например 19:30.",
                  K.kb(*K.grid(btns, 4), [K.btn("⬅️ Назад", "rem")]))
    elif action == "set" and len(args) > 1:
        set_time(ctx, args[1].replace("-", ":"))
    else:
        ctx.clear_state()
        show(ctx)


def set_time(ctx, value):
    m = re.fullmatch(r"\s*([01]?\d|2[0-3])[:.\- ]([0-5]\d)\s*", value or "")
    if not m:
        ctx.reply("⚠️ Напиши время в формате ЧЧ:ММ, например 07:30 или 19:00.", K.cancel("rem"))
        return
    t = f"{int(m.group(1)):02d}:{m.group(2)}"
    ctx.clear_state()
    ctx.db.update_user(ctx.uid, remind_time=t, remind_workout=1, last_workout_remind=None)
    show(ctx, f"✅ Буду напоминать о тренировке в {t}.\n\n")


@router.state("rem:time")
def st_time(ctx):
    set_time(ctx, ctx.text)
