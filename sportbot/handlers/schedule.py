"""Расписание секций (в приложении было в ответе бота на «расписание»)."""
from .. import keyboards as K
from .. import texts
from ..router import router


def week_text(ctx):
    items = ctx.db.schedule()
    if not items:
        return "📅 Расписание пока не заполнено."
    today = ctx.db.now().weekday()
    lines = ["📅 **Расписание:**"]
    for it in items:
        mark = " ← сегодня" if it["weekday"] == today else ""
        place = f" ({it['place']})" if it.get("place") else ""
        lines.append(f"{texts.WEEKDAYS_SHORT[it['weekday']]}: {it['time']} — {it['title']}{place}{mark}")
    return "\n".join(lines)


def today_text(ctx):
    wd = ctx.db.now().weekday()
    items = ctx.db.schedule(wd)
    head = f"📅 **Сегодня, {texts.WEEKDAYS[wd].lower()}:**"
    if not items:
        nxt = next_session(ctx)
        tail = f"\nБлижайшее занятие: {nxt}" if nxt else ""
        return f"{head}\nЗанятий нет — хороший день для самостоятельной тренировки 💪{tail}"
    return head + "\n" + "\n".join(
        f"{it['time']} — {it['title']}" + (f" ({it['place']})" if it.get("place") else "") for it in items)


def next_session(ctx):
    now = ctx.db.now()
    items = ctx.db.schedule()
    for shift in range(1, 8):
        wd = (now.weekday() + shift) % 7
        day = [i for i in items if i["weekday"] == wd]
        if day:
            return f"{texts.WEEKDAYS[wd].lower()}, {day[0]['time']} — {day[0]['title']}"
    return None


def kb():
    return K.kb([K.btn("📅 Сегодня", "sched:today"), K.btn("🗓 Вся неделя", "sched")],
                [K.btn("🏆 События", "ev"), K.BACK_MENU])


def show(ctx):
    ctx.reply(week_text(ctx), kb())


@router.callback("sched")
def cb_sched(ctx, args):
    if args and args[0] == "today":
        ctx.reply(today_text(ctx), kb())
    else:
        show(ctx)
