"""Спортивные события (MainActivity + DetailsActivity) с записью участников."""
import json
import logging
from datetime import datetime

from .. import keyboards as K
from ..router import router

log = logging.getLogger("events")


def when(e):
    if e.get("starts_at"):
        return datetime.fromisoformat(e["starts_at"]).strftime("%d.%m.%Y в %H:%M")
    return e.get("date_text") or "дата уточняется"


def seats(e):
    if e.get("capacity"):
        left = max(0, e["capacity"] - e["registered"])
        return f"👥 Записано: {e['registered']} из {e['capacity']} (свободно {left})"
    return f"👥 Записано: {e['registered']}"


def details(e):
    """Текст карточки события — как в DetailsActivity."""
    parts = [f"**{e['title']}**"]
    if e.get("description"):
        parts.append(e["description"])
    parts.append(f"📅 {when(e)}\n📍 {e.get('place') or '—'}\n{seats(e)}")
    if e.get("rules"):
        parts.append(f"📋 Правила:\n{e['rules']}")
    if e.get("contacts"):
        parts.append(f"📞 Контакты:\n{e['contacts']}")
    return "\n\n".join(parts)


def image_for(ctx, e):
    if e.get("image_payload"):
        try:
            return json.loads(e["image_payload"])
        except ValueError:
            pass
    if e.get("image_file"):
        return ctx.app.file_image(e["image_file"])
    return None


def show_list(ctx, prefix=""):
    events = ctx.db.events()
    if not events:
        ctx.reply(prefix + "🏆 Пока нет запланированных событий.", K.kb([K.BACK_MENU]))
        return
    lines = [prefix + "🏆 **Спортивные события ИИТ**\n"]
    buttons = []
    for e in events:
        mark = " ✅" if ctx.db.is_registered(e["id"], ctx.uid) else ""
        lines.append(f"• **{e['title']}**{mark}\n  📅 {when(e)} · 📍 {e.get('place') or '—'}")
        buttons.append([K.btn(f"{e['title']}{mark}", f"ev:open:{e['id']}")])
    lines.append("\nНажми на событие, чтобы посмотреть подробности и записаться.")
    buttons.append([K.btn("📋 Мои записи", "ev:my"), K.BACK_MENU])
    if ctx.is_admin:
        buttons.insert(-1, [K.btn("➕ Добавить событие", "adm:evadd")])
    ctx.reply("\n".join(lines), K.kb(*buttons))


def card_kb(ctx, e):
    reg = ctx.db.is_registered(e["id"], ctx.uid)
    rows = [[K.btn("❌ Отменить запись", f"ev:unreg:{e['id']}") if reg
             else K.btn("✅ Записаться", f"ev:reg:{e['id']}")]]
    if ctx.is_admin:
        rows.append([K.btn("👥 Участники", f"adm:part:{e['id']}"), K.btn("🗑 Удалить", f"adm:evdel:{e['id']}")])
    rows.append([K.btn("⬅️ К событиям", "ev"), K.BACK_MENU])
    return K.kb(*rows)


def open_event(ctx, event_id, prefix=""):
    e = ctx.db.event(event_id)
    if not e or not e["active"]:
        show_list(ctx, "Событие не найдено или удалено.\n\n")
        return
    text = prefix + details(e)
    if ctx.db.is_registered(e["id"], ctx.uid):
        text += "\n\n✅ Ты записан на это событие."
    img = image_for(ctx, e)
    att = [{"type": "image", "payload": img}] if img else None
    ok = ctx.reply(text, card_kb(ctx, e), attachments=att)
    if not ok and att:
        # Картинка могла устареть — сбросить кэш и показать без неё
        if e.get("image_file"):
            ctx.app.forget_image(e["image_file"])
        ctx.reply(text, card_kb(ctx, e))


def register(ctx, event_id):
    e = ctx.db.event(event_id)
    if not e or not e["active"]:
        show_list(ctx)
        return
    if ctx.db.is_registered(event_id, ctx.uid):
        open_event(ctx, event_id, "Ты уже записан 👍\n\n")
        return
    if e.get("capacity") and e["registered"] >= e["capacity"]:
        ctx.notify("Мест больше нет 😔")
        return
    ctx.db.register(event_id, ctx.uid)
    note = ""
    if e.get("starts_at") and ctx.user.get("remind_events"):
        note = "Напомню о событии за день до начала. "
    open_event(ctx, event_id, f"✅ Ты записан! {note}\n\n")
    for a in ctx.db.admins():
        if a["user_id"] != ctx.uid:
            ctx.app.send({"user_id": a["user_id"]},
                         f"🆕 Новая запись на «{e['title']}»: {ctx.name or ctx.uid} "
                         f"(всего {e['registered'] + 1})")


def unregister(ctx, event_id):
    ctx.db.unregister(event_id, ctx.uid)
    open_event(ctx, event_id, "❌ Запись отменена.\n\n")


def my_events(ctx):
    events = ctx.db.user_events(ctx.uid)
    if not events:
        ctx.reply("📋 Ты пока никуда не записан.", K.kb([K.btn("🏆 События", "ev")], [K.BACK_MENU]))
        return
    lines = ["📋 **Мои записи**\n"] + [f"• {e['title']} — {when(e)}" for e in events]
    rows = [[K.btn(e["title"], f"ev:open:{e['id']}")] for e in events]
    ctx.reply("\n".join(lines), K.kb(*rows, [K.btn("⬅️ К событиям", "ev"), K.BACK_MENU]))


@router.command("/events")
def cmd_events(ctx, args):
    show_list(ctx)


@router.callback("ev")
def cb_events(ctx, args):
    action = args[0] if args else ""
    eid = int(args[1]) if len(args) > 1 and args[1].isdigit() else None
    if action == "open" and eid:
        open_event(ctx, eid)
    elif action == "reg" and eid:
        register(ctx, eid)
    elif action == "unreg" and eid:
        unregister(ctx, eid)
    elif action == "my":
        my_events(ctx)
    else:
        show_list(ctx)
