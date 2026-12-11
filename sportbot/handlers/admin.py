"""Админ-панель: статистика, рассылка, события, расписание, отзывы, выгрузки CSV.

Стать администратором: указать свой ID в ADMIN_IDS (узнать — командой /myid)
или отправить боту «/admin пароль» (пароль — ADMIN_PASSWORD в .env).
"""
import csv
import hmac
import io
import json
import logging
import re
import threading
import time
from datetime import datetime

from .. import keyboards as K
from .. import texts
from ..router import router
from ..services import calc
from .base import clean, fnum
from .events import show_list, when

log = logging.getLogger("admin")

EVENT_STEPS = [
    # поле, вопрос, можно пропустить
    ("title", "Название события?", False),
    ("description", "Короткое описание:", True),
    ("date", "Дата и время в формате ДД.ММ.ГГГГ ЧЧ:ММ (например 25.11.2026 15:00) "
             "или текстом («Каждую среду»):", False),
    ("place", "Место проведения:", True),
    ("rules", "Правила (можно несколькими строками):", True),
    ("contacts", "Контакты организатора:", True),
    ("capacity", "Сколько мест? Напиши число или «-», если без ограничений:", True),
    ("photo", "Пришли фото для карточки события или «-», чтобы без фото:", True),
]


def admin_only(fn):
    def wrapper(ctx, *a, **kw):
        if not ctx.is_admin:
            ctx.reply("⛔ Раздел только для администраторов.\nВойти: /admin пароль", K.kb([K.BACK_MENU]))
            return None
        return fn(ctx, *a, **kw)
    wrapper.__name__ = fn.__name__
    return wrapper


def panel_kb():
    return K.kb(
        [K.btn("📊 Статистика", "adm:stats"), K.btn("📣 Рассылка", "adm:bc")],
        [K.btn("🏆 События", "adm:ev"), K.btn("📅 Расписание", "adm:sch")],
        [K.btn("📨 Отзывы", "adm:fb"), K.btn("📤 Пользователи CSV", "adm:users")],
        [K.BACK_MENU],
    )


def back_kb():
    return K.kb([K.btn("⬅️ Админ-панель", "adm"), K.BACK_MENU])


@admin_only
def panel(ctx, prefix=""):
    ctx.reply(prefix + "🛠 **Админ-панель**", panel_kb())


@router.command("/admin")
def cmd_admin(ctx, args):
    if ctx.is_admin:
        panel(ctx)
        return
    pwd = ctx.cfg.admin_password
    if args and pwd and hmac.compare_digest(args[0], pwd):
        ctx.db.update_user(ctx.uid, is_admin=1)
        ctx.refresh_user()
        log.info("Пользователь %s стал администратором", ctx.uid)
        panel(ctx, "✅ Ты вошёл как администратор.\n\n")
    else:
        ctx.reply("⛔ Неверный пароль администратора." if args else "Чтобы войти, отправь: /admin пароль",
                  K.kb([K.BACK_MENU]))


# ======================= статистика =======================
@admin_only
def stats(ctx):
    s = ctx.db.stats()
    lines = [
        "📊 **Статистика бота**\n",
        f"👥 Пользователей: {s['users']} (новых за 7 дней: {s['new_week']})",
        f"🟢 Активны сегодня: {s['active_today']}, за неделю: {s['active_week']}",
        f"👤 Заполнили профиль: {s['with_profile']}",
        f"🔕 Остановили бота: {s['blocked']}",
        f"🏋️ Тренировок записано: {s['workouts']} ({s['workout_minutes']} мин)",
        f"🏆 Записей на события: {s['registrations']}",
        f"🧠 Игр в викторину: {s['quiz_games']}",
        f"📨 Отзывов: {s['feedback']}",
        f"⚡ Действий за неделю: {s['actions_week']}",
    ]
    if s["top_actions"]:
        lines.append("\n**Популярное за неделю:**")
        lines += [f"{a['action']} — {a['n']}" for a in s["top_actions"]]
    ctx.reply("\n".join(lines), back_kb())


# ======================= рассылка =======================
@admin_only
def broadcast_start(ctx):
    ctx.set_state("adm:bc_text")
    n = len(ctx.db.users(only_active=True))
    ctx.reply(f"📣 Напиши текст рассылки. Его получат {n} пользователей.", K.cancel("adm"))


@router.state("adm:bc_text")
def st_bc_text(ctx):
    if not ctx.is_admin:
        ctx.clear_state()
        return
    text = (ctx.text or "").strip()
    if len(text) < 2:
        ctx.reply("⚠️ Текст пустой. Напиши сообщение для рассылки.", K.cancel("adm"))
        return
    ctx.set_state("adm:bc_confirm", text=text)
    ctx.reply(f"Предпросмотр:\n\n📣 {text}\n\nОтправить всем?",
              K.kb([K.btn("✅ Отправить", "adm:bcgo"), K.btn("✖️ Отмена", "adm")]))


@admin_only
def broadcast_go(ctx):
    state, data = ctx.state
    if state != "adm:bc_confirm" or not data.get("text"):
        panel(ctx)
        return
    ctx.clear_state()
    text, app, admin_to = data["text"], ctx.app, ctx.to
    users = ctx.db.users(only_active=True)
    ctx.reply(f"⏳ Рассылка запущена: {len(users)} получателей. Сообщу, когда закончу.", back_kb())

    def worker():
        ok = 0
        for u in users:
            if app.send({"user_id": u["user_id"]}, f"📣 {text}", K.main_menu(bool(u.get("is_admin")))):
                ok += 1
            time.sleep(0.1)  # не упираться в лимит запросов MAX
        app.send(admin_to, f"✅ Рассылка завершена: доставлено {ok} из {len(users)}.", panel_kb())
        app.db.log_action(None, "broadcast")

    threading.Thread(target=worker, daemon=True).start()


# ======================= события =======================
@admin_only
def events_admin(ctx):
    events = ctx.db.events()
    rows = [[K.btn(f"{e['title']} ({e['registered']})", f"ev:open:{e['id']}")] for e in events]
    ctx.reply("🏆 **Управление событиями**\nВ скобках — число записавшихся. "
              "Открой событие, чтобы увидеть участников или удалить его.",
              K.kb([K.btn("➕ Добавить событие", "adm:evadd")], *rows, [K.btn("⬅️ Админ-панель", "adm")]))


@admin_only
def event_add_start(ctx):
    ctx.set_state("adm:ev_title", ev={})
    ctx.reply(f"➕ **Новое событие** (шаг 1 из {len(EVENT_STEPS)})\n{EVENT_STEPS[0][1]}", K.cancel("adm"))


def _parse_date(text):
    m = re.fullmatch(r"\s*(\d{1,2})\.(\d{1,2})\.(\d{4})(?:\s+(\d{1,2})[:.](\d{2}))?\s*", text)
    if not m:
        return None
    d, mo, y, h, mi = m.groups()
    try:
        return datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0))
    except ValueError:
        return None


@router.state(*[f"adm:ev_{f}" for f, _, _ in EVENT_STEPS])
def st_event_step(ctx):
    if not ctx.is_admin:
        ctx.clear_state()
        return
    state, data = ctx.state
    field = state[len("adm:ev_"):]
    idx = [f for f, _, _ in EVENT_STEPS].index(field)
    ev = data.get("ev", {})
    raw = (ctx.text or "").strip()
    skip = raw in ("-", "—", "нет")

    if field == "photo":
        atts = (ctx.message.get("body") or {}).get("attachments") or []
        img = next((a for a in atts if a.get("type") == "image"), None)
        if img:
            p = img.get("payload") or {}
            ev["image_payload"] = {"token": p["token"]} if p.get("token") else {"url": p.get("url")}
        elif not skip:
            ctx.reply("⚠️ Пришли фото (картинкой) или «-», чтобы пропустить.", K.cancel("adm"))
            return
    elif field == "capacity":
        if not skip:
            if not raw.isdigit() or not 1 <= int(raw) <= 10000:
                ctx.reply("⚠️ Напиши число мест (например 30) или «-».", K.cancel("adm"))
                return
            ev["capacity"] = int(raw)
    elif field == "date":
        if not raw:
            ctx.reply("⚠️ Укажи дату.", K.cancel("adm"))
            return
        dt = _parse_date(raw)
        ev["date_text"] = clean(raw, 100)
        if dt:
            ev["starts_at"] = dt.replace(tzinfo=ctx.db.tz).isoformat()
    else:
        can_skip = EVENT_STEPS[idx][2]
        if not raw or (skip and not can_skip):
            ctx.reply("⚠️ Это поле обязательно.", K.cancel("adm"))
            return
        if not skip:
            ev[field] = clean(raw, 1500)

    if idx + 1 < len(EVENT_STEPS):
        nxt, question, _ = EVENT_STEPS[idx + 1]
        ctx.set_state(f"adm:ev_{nxt}", ev=ev)
        hint = " («-» — пропустить)" if EVENT_STEPS[idx + 1][2] else ""
        ctx.reply(f"Шаг {idx + 2} из {len(EVENT_STEPS)}\n{question}{hint}", K.cancel("adm"))
        return

    ctx.clear_state()
    fields = {k: v for k, v in ev.items() if k != "image_payload"}
    if ev.get("image_payload"):
        fields["image_payload"] = json.dumps(ev["image_payload"])
    event_id = ctx.db.add_event(**fields)
    ctx.db.log_action(ctx.uid, "event_add")
    from .events import open_event
    open_event(ctx, event_id, "✅ Событие добавлено!\n\n")
    ctx.reply("Сообщить о новом событии всем пользователям?",
              K.kb([K.btn("📣 Да, разослать", f"adm:evann:{event_id}"), K.btn("Нет", "adm")]))


@admin_only
def event_announce(ctx, event_id):
    e = ctx.db.event(event_id)
    if not e:
        panel(ctx)
        return
    users = [u for u in ctx.db.users(only_active=True) if u["user_id"] != ctx.uid]
    app = ctx.app
    text = f"🆕 **Новое событие: {e['title']}**\n📅 {when(e)}\n📍 {e.get('place') or '—'}"
    kb = K.kb([K.btn("Подробнее и запись", f"ev:open:{event_id}")])
    ctx.reply(f"⏳ Отправляю анонс {len(users)} пользователям…", back_kb())

    def worker():
        for u in users:
            app.send({"user_id": u["user_id"]}, text, kb)
            time.sleep(0.1)
    threading.Thread(target=worker, daemon=True).start()


@admin_only
def event_delete(ctx, event_id, confirmed=False):
    e = ctx.db.event(event_id)
    if not e:
        events_admin(ctx)
        return
    if not confirmed:
        ctx.reply(f"🗑 Удалить «{e['title']}»? Записавшихся: {e['registered']}.",
                  K.kb([K.btn("🗑 Да, удалить", f"adm:evdelok:{event_id}"),
                        K.btn("✖️ Нет", f"ev:open:{event_id}")]))
        return
    ctx.db.delete_event(event_id)
    show_list(ctx, f"🗑 Событие «{e['title']}» удалено.\n\n")


def _csv(rows, header):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")  # «;» — чтобы Excel в русской локали открыл по колонкам
    w.writerow(header)
    w.writerows(rows)
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM — для правильной кириллицы в Excel


def send_csv(ctx, filename, data, caption):
    try:
        payload = ctx.api.upload_file(filename, data)
    except Exception as e:  # сеть / MAX
        log.warning("Не удалось загрузить CSV: %s", e)
        ctx.reply("⚠️ Не удалось загрузить файл в MAX. Попробуй позже.", back_kb())
        return
    ctx.notify("Файл готов")
    ctx.send(caption, back_kb(), attachments=[{"type": "file", "payload": payload}])


def _user_row(u):
    return [u["user_id"], u.get("name") or "", u.get("first_name") or "", u.get("username") or "",
            calc.GENDERS.get(u.get("gender"), ""), u.get("age") or "", fnum(u.get("height")) if u.get("height") else "",
            fnum(u.get("weight")) if u.get("weight") else "", calc.GOALS.get(u.get("goal"), "")]


USER_HEADER = ["ID", "Имя в профиле", "Имя в MAX", "Username", "Пол", "Возраст", "Рост", "Вес", "Цель"]


@admin_only
def participants(ctx, event_id):
    e = ctx.db.event(event_id)
    if not e:
        events_admin(ctx)
        return
    people = ctx.db.participants(event_id)
    lines = [f"👥 **Участники: {e['title']}** ({len(people)})\n"]
    for n, p in enumerate(people, 1):
        nick = f" @{p['username']}" if p.get("username") else ""
        lines.append(f"{n}. {p.get('name') or p.get('first_name') or 'Без имени'}{nick}")
    if not people:
        lines.append("Пока никто не записался.")
    rows = [[K.btn("📤 Скачать CSV", f"adm:partcsv:{event_id}")]] if people else []
    ctx.reply("\n".join(lines), K.kb(*rows, [K.btn("⬅️ К событию", f"ev:open:{event_id}"), K.BACK_MENU]))


@admin_only
def participants_csv(ctx, event_id):
    e = ctx.db.event(event_id)
    if not e:
        return
    rows = [_user_row(p) + [p["registered_at"][:16].replace("T", " ")] for p in ctx.db.participants(event_id)]
    send_csv(ctx, f"participants_{event_id}.csv", _csv(rows, USER_HEADER + ["Записался"]),
             f"📤 Участники «{e['title']}»: {len(rows)}")


@admin_only
def users_csv(ctx):
    rows = [_user_row(u) + [u["created_at"][:16].replace("T", " "), u["last_seen"][:16].replace("T", " ")]
            for u in ctx.db.users()]
    send_csv(ctx, "users.csv", _csv(rows, USER_HEADER + ["Первый визит", "Последний визит"]),
             f"📤 Пользователи бота: {len(rows)}")


# ======================= расписание =======================
@admin_only
def schedule_admin(ctx, prefix=""):
    items = ctx.db.schedule()
    lines = [prefix + "📅 **Расписание секций**\nНажми на занятие, чтобы удалить его.\n"]
    rows = []
    for it in items:
        label = f"{texts.WEEKDAYS_SHORT[it['weekday']]} {it['time']} — {it['title']}"
        lines.append(label + (f" ({it['place']})" if it.get("place") else ""))
        rows.append([K.btn("🗑 " + label, f"adm:schdel:{it['id']}")])
    ctx.reply("\n".join(lines), K.kb([K.btn("➕ Добавить занятие", "adm:schadd")], *rows,
                                     [K.btn("⬅️ Админ-панель", "adm")]))


def _parse_schedule(text):
    m = re.fullmatch(r"\s*(пн|вт|ср|чт|пт|сб|вс)\s+([01]?\d|2[0-3])[:.]([0-5]\d)\s+([^|]+?)\s*(?:\|\s*(.+))?\s*",
                     text.lower().replace("ё", "е"), re.S)
    if not m:
        return None
    wd = [d.lower() for d in texts.WEEKDAYS_SHORT].index(m.group(1))
    # Название и место берём из исходного текста, чтобы сохранить регистр
    orig = text.strip().split(None, 2)[2] if len(text.split(None, 2)) > 2 else ""
    title, _, place = orig.partition("|")
    return wd, f"{int(m.group(2)):02d}:{m.group(3)}", clean(title, 60), clean(place, 80)


@router.state("adm:sch_add")
def st_schedule_add(ctx):
    if not ctx.is_admin:
        ctx.clear_state()
        return
    parsed = _parse_schedule(ctx.text or "")
    if not parsed or not parsed[2]:
        ctx.reply("⚠️ Формат: `ДН ЧЧ:ММ Название | Место`\nНапример: `ЧТ 18:00 Баскетбол | Спортзал`",
                  K.cancel("adm:sch"))
        return
    ctx.clear_state()
    ctx.db.add_schedule(*parsed)
    schedule_admin(ctx, "✅ Занятие добавлено.\n\n")


# ======================= отзывы =======================
@admin_only
def feedback_list(ctx):
    items = ctx.db.feedback(10)
    if not items:
        ctx.reply("📨 Отзывов пока нет.", back_kb())
        return
    lines = ["📨 **Последние отзывы**\n"]
    for f in items:
        ts = f["ts"][:16].replace("T", " ")
        lines.append(f"{ts} · {f.get('name') or f.get('first_name') or f['user_id']}:\n{f['text']}\n")
    ctx.reply("\n".join(lines), back_kb())


# ======================= маршрутизация =======================
@router.callback("adm")
def cb_admin(ctx, args):
    action = args[0] if args else ""
    num = int(args[1]) if len(args) > 1 and args[1].isdigit() else None
    if action != "bcgo":  # подтверждение рассылки читает сохранённый текст — остальное сбрасывает ввод
        ctx.clear_state()
    routes = {
        "stats": lambda: stats(ctx),
        "bc": lambda: broadcast_start(ctx),
        "ev": lambda: events_admin(ctx),
        "evadd": lambda: event_add_start(ctx),
        "sch": lambda: schedule_admin(ctx),
        "fb": lambda: feedback_list(ctx),
        "users": lambda: users_csv(ctx),
        "schadd": lambda: _schedule_add_prompt(ctx),
    }
    with_id = {
        "evann": event_announce,
        "evdel": event_delete,
        "evdelok": lambda c, i: event_delete(c, i, confirmed=True),
        "part": participants,
        "partcsv": participants_csv,
        "schdel": _schedule_delete,
    }
    if action == "bcgo":
        broadcast_go(ctx)
    elif action in routes:
        routes[action]()
    elif action in with_id and num:
        with_id[action](ctx, num)
    else:
        panel(ctx)


@admin_only
def _schedule_add_prompt(ctx):
    ctx.set_state("adm:sch_add")
    ctx.reply("➕ Напиши занятие в формате:\n`ДН ЧЧ:ММ Название | Место`\n"
              "Например: `ЧТ 18:00 Баскетбол | Спортзал`", K.cancel("adm:sch"))


@admin_only
def _schedule_delete(ctx, item_id):
    ctx.db.delete_schedule(item_id)
    schedule_admin(ctx, "🗑 Занятие удалено.\n\n")
