"""Фоновый планировщик: напоминания о тренировках и о событиях.

Работает в отдельном потоке и раз в 30 секунд проверяет, кому пора напомнить.
Повторных напоминаний нет: дата последнего напоминания хранится в базе.
"""
import logging
import threading
from datetime import datetime, timedelta

from . import keyboards as K
from .handlers.events import when

log = logging.getLogger("scheduler")

WORKOUT_WINDOW_MIN = 15   # если бот был выключен в нужную минуту — напомнить в течение 15 мин
EVENT_AHEAD = timedelta(hours=24)


class Scheduler(threading.Thread):
    def __init__(self, app, interval=30):
        super().__init__(daemon=True, name="scheduler")
        self.app = app
        self.db = app.db
        self.interval = interval

    def run(self):
        log.info("Планировщик напоминаний запущен")
        while not self.app.stop_event.wait(self.interval):
            self.tick()

    def tick(self, now=None):
        try:
            now = now or self.db.now()
            self.workout_reminders(now)
            self.event_reminders(now)
        except Exception:
            log.exception("Ошибка планировщика")

    def workout_reminders(self, now):
        today = now.date().isoformat()
        users = self.db.all(
            "SELECT * FROM users WHERE remind_workout=1 AND blocked=0 "
            "AND (last_workout_remind IS NULL OR last_workout_remind<>?)", (today,))
        for u in users:
            try:
                h, m = map(int, (u.get("remind_time") or "18:00").split(":"))
            except ValueError:
                continue
            due = now.replace(hour=h, minute=m, second=0)
            if not (due <= now < due + timedelta(minutes=WORKOUT_WINDOW_MIN)):
                continue
            self.db.update_user(u["user_id"], last_workout_remind=today)
            done = self.db.scalar("SELECT COUNT(*) FROM workouts WHERE user_id=? AND day=?",
                                  (u["user_id"], today))
            if done:
                continue  # уже тренировался — не беспокоим
            name = u.get("name") or u.get("first_name") or ""
            self.app.send({"user_id": u["user_id"]},
                          f"⏰ {name + ', ' if name else ''}время тренировки! Даже 20 минут — это результат 💪",
                          K.kb([K.btn("🎲 Тренировка дня", "train:day"),
                                K.btn("✅ Уже потренировался", "train:log")],
                               [K.btn("🔕 Отключить напоминания", "rem")]))
            log.info("Напоминание о тренировке → %s", u["user_id"])

    def event_reminders(self, now):
        rows = self.db.all(
            "SELECT r.event_id, r.user_id, e.title, e.starts_at, e.place, e.date_text "
            "FROM registrations r JOIN events e ON e.id=r.event_id JOIN users u ON u.user_id=r.user_id "
            "WHERE r.reminded=0 AND e.active=1 AND e.starts_at IS NOT NULL "
            "AND u.remind_events=1 AND u.blocked=0")
        for r in rows:
            try:
                start = datetime.fromisoformat(r["starts_at"])
            except ValueError:
                continue
            if start.tzinfo is None:
                start = start.replace(tzinfo=now.tzinfo)
            if not (now < start <= now + EVENT_AHEAD):
                continue
            self.db.execute("UPDATE registrations SET reminded=1 WHERE event_id=? AND user_id=?",
                            (r["event_id"], r["user_id"]))
            hours = max(1, round((start - now).total_seconds() / 3600))
            self.app.send({"user_id": r["user_id"]},
                          f"🔔 Напоминание: **{r['title']}** через ~{hours} ч\n"
                          f"📅 {when(r)}\n📍 {r.get('place') or '—'}",
                          K.kb([K.btn("Открыть событие", f"ev:open:{r['event_id']}")]))
            log.info("Напоминание о событии %s → %s", r["event_id"], r["user_id"])
