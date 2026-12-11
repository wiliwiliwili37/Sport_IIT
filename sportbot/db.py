"""Хранилище бота на SQLite.

Заменяет SharedPreferences (UserPrefs) из Android-приложения: в боте много
пользователей, поэтому каждый профиль хранится отдельной строкой таблицы users.
Все даты хранятся строками ISO 8601 в часовом поясе бота (по умолчанию МСК).
"""
import json
import logging
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("db")

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS users (
    user_id        INTEGER PRIMARY KEY,
    first_name     TEXT,
    username       TEXT,
    created_at     TEXT NOT NULL,
    last_seen      TEXT NOT NULL,
    is_admin       INTEGER NOT NULL DEFAULT 0,
    name           TEXT,
    gender         TEXT,             -- 'm' / 'f'
    age            INTEGER,
    height         REAL,             -- см
    weight         REAL,             -- кг
    activity       TEXT,             -- ключ из services.calc.ACTIVITY
    goal           TEXT,             -- ключ из services.calc.GOALS
    remind_workout INTEGER NOT NULL DEFAULT 0,
    remind_time    TEXT NOT NULL DEFAULT '18:00',
    remind_events  INTEGER NOT NULL DEFAULT 1,
    last_workout_remind TEXT,
    blocked        INTEGER NOT NULL DEFAULT 0  -- пользователь остановил бота
);
CREATE TABLE IF NOT EXISTS states (
    user_id INTEGER PRIMARY KEY,
    state   TEXT NOT NULL,
    data    TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS weights (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    weight  REAL NOT NULL,
    ts      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS water (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    ml      INTEGER NOT NULL,
    day     TEXT NOT NULL,
    ts      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workouts (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    kind    TEXT NOT NULL,
    minutes INTEGER NOT NULL,
    kcal    INTEGER NOT NULL,
    day     TEXT NOT NULL,
    ts      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT NOT NULL,
    description   TEXT NOT NULL DEFAULT '',
    date_text     TEXT NOT NULL DEFAULT '',
    starts_at     TEXT,              -- точное время (для напоминаний), может быть пустым
    place         TEXT NOT NULL DEFAULT '',
    rules         TEXT NOT NULL DEFAULT '',
    contacts      TEXT NOT NULL DEFAULT '',
    image_file    TEXT,              -- файл из папки images/
    image_payload TEXT,              -- JSON payload загруженной в MAX картинки
    capacity      INTEGER,           -- мест (NULL — без ограничения)
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS registrations (
    event_id INTEGER NOT NULL,
    user_id  INTEGER NOT NULL,
    ts       TEXT NOT NULL,
    reminded INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (event_id, user_id)
);
CREATE TABLE IF NOT EXISTS schedule (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    weekday INTEGER NOT NULL,        -- 0 = понедельник
    time    TEXT NOT NULL,
    title   TEXT NOT NULL,
    place   TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS feedback (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    text    TEXT NOT NULL,
    ts      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quiz_results (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    score   INTEGER NOT NULL,
    total   INTEGER NOT NULL,
    ts      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS actions (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    action  TEXT NOT NULL,
    ts      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_weights_user ON weights(user_id, ts);
CREATE INDEX IF NOT EXISTS ix_water_user ON water(user_id, day);
CREATE INDEX IF NOT EXISTS ix_workouts_user ON workouts(user_id, day);
CREATE INDEX IF NOT EXISTS ix_actions_ts ON actions(ts);
"""

PROFILE_FIELDS = ("name", "gender", "age", "height", "weight", "activity", "goal")


class Database:
    def __init__(self, path: Path, tz=timezone(timedelta(hours=3))):
        self.path = Path(path)
        self.tz = tz
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA)
            self.set_kv("schema_version", str(SCHEMA_VERSION))
            self.conn.commit()

    # ---------- время ----------
    def now(self):
        return datetime.now(self.tz).replace(microsecond=0)

    def today(self):
        return self.now().date().isoformat()

    # ---------- низкоуровневое ----------
    def execute(self, sql, params=()):
        with self.lock:
            cur = self.conn.execute(sql, params)
            self.conn.commit()
            return cur

    def one(self, sql, params=()):
        with self.lock:
            row = self.conn.execute(sql, params).fetchone()
            return dict(row) if row else None

    def all(self, sql, params=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def scalar(self, sql, params=()):
        with self.lock:
            row = self.conn.execute(sql, params).fetchone()
            return row[0] if row else None

    def close(self):
        with self.lock:
            self.conn.close()

    # ---------- kv ----------
    def get_kv(self, key, default=None):
        v = self.scalar("SELECT value FROM kv WHERE key=?", (key,))
        return default if v is None else v

    def set_kv(self, key, value):
        self.execute("INSERT INTO kv(key, value) VALUES(?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    # ---------- пользователи ----------
    def touch_user(self, user_id, first_name=None, username=None):
        """Создаёт пользователя при первом обращении и обновляет last_seen."""
        now = self.now().isoformat()
        with self.lock:
            self.conn.execute(
                "INSERT INTO users(user_id, first_name, username, created_at, last_seen) "
                "VALUES(?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET "
                "first_name=COALESCE(excluded.first_name, first_name), "
                "username=COALESCE(excluded.username, username), last_seen=excluded.last_seen, blocked=0",
                (user_id, first_name, username, now, now))
            self.conn.commit()
        return self.user(user_id)

    def user(self, user_id):
        return self.one("SELECT * FROM users WHERE user_id=?", (user_id,))

    def update_user(self, user_id, **fields):
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        self.execute(f"UPDATE users SET {cols} WHERE user_id=?", (*fields.values(), user_id))

    def users(self, only_active=False):
        sql = "SELECT * FROM users"
        if only_active:
            sql += " WHERE blocked=0"
        return self.all(sql + " ORDER BY created_at")

    def admins(self):
        return self.all("SELECT * FROM users WHERE is_admin=1")

    # ---------- состояние диалога (FSM) ----------
    def get_state(self, user_id):
        row = self.one("SELECT state, data FROM states WHERE user_id=?", (user_id,))
        if not row:
            return None, {}
        try:
            data = json.loads(row["data"] or "{}")
        except ValueError:
            data = {}
        return row["state"], data

    def set_state(self, user_id, state, data=None):
        if state is None:
            self.execute("DELETE FROM states WHERE user_id=?", (user_id,))
        else:
            self.execute("INSERT INTO states(user_id, state, data) VALUES(?, ?, ?) "
                         "ON CONFLICT(user_id) DO UPDATE SET state=excluded.state, data=excluded.data",
                         (user_id, state, json.dumps(data or {}, ensure_ascii=False)))

    # ---------- вес ----------
    def add_weight(self, user_id, weight):
        self.execute("INSERT INTO weights(user_id, weight, ts) VALUES(?, ?, ?)",
                     (user_id, weight, self.now().isoformat()))
        self.update_user(user_id, weight=weight)

    def weights(self, user_id, limit=60):
        rows = self.all("SELECT weight, ts FROM weights WHERE user_id=? ORDER BY ts DESC, id DESC LIMIT ?",
                        (user_id, limit))
        return list(reversed(rows))

    # ---------- вода ----------
    def add_water(self, user_id, ml):
        self.execute("INSERT INTO water(user_id, ml, day, ts) VALUES(?, ?, ?, ?)",
                     (user_id, ml, self.today(), self.now().isoformat()))

    def water_today(self, user_id):
        return self.scalar("SELECT COALESCE(SUM(ml), 0) FROM water WHERE user_id=? AND day=?",
                           (user_id, self.today())) or 0

    def reset_water_today(self, user_id):
        self.execute("DELETE FROM water WHERE user_id=? AND day=?", (user_id, self.today()))

    # ---------- тренировки ----------
    def add_workout(self, user_id, kind, minutes, kcal):
        self.execute("INSERT INTO workouts(user_id, kind, minutes, kcal, day, ts) VALUES(?, ?, ?, ?, ?, ?)",
                     (user_id, kind, minutes, kcal, self.today(), self.now().isoformat()))

    def workouts(self, user_id, days=None, limit=None):
        sql, params = "SELECT * FROM workouts WHERE user_id=?", [user_id]
        if days is not None:
            since = (self.now().date() - timedelta(days=days - 1)).isoformat()
            sql += " AND day>=?"
            params.append(since)
        sql += " ORDER BY ts DESC, id DESC"
        if limit:
            sql += " LIMIT ?"
            params.append(limit)
        return self.all(sql, params)

    def workout_days(self, user_id):
        return [r["day"] for r in self.all(
            "SELECT DISTINCT day FROM workouts WHERE user_id=? ORDER BY day DESC", (user_id,))]

    # ---------- события ----------
    def events(self, active_only=True):
        sql = ("SELECT e.*, (SELECT COUNT(*) FROM registrations r WHERE r.event_id=e.id) AS registered "
               "FROM events e")
        if active_only:
            sql += " WHERE e.active=1"
        return self.all(sql + " ORDER BY COALESCE(e.starts_at, '9999'), e.id")

    def event(self, event_id):
        return self.one("SELECT e.*, (SELECT COUNT(*) FROM registrations r WHERE r.event_id=e.id) "
                        "AS registered FROM events e WHERE e.id=?", (event_id,))

    def add_event(self, **f):
        f.setdefault("created_at", self.now().isoformat())
        cols = ", ".join(f)
        marks = ", ".join("?" for _ in f)
        return self.execute(f"INSERT INTO events({cols}) VALUES({marks})", tuple(f.values())).lastrowid

    def update_event(self, event_id, **f):
        cols = ", ".join(f"{k}=?" for k in f)
        self.execute(f"UPDATE events SET {cols} WHERE id=?", (*f.values(), event_id))

    def delete_event(self, event_id):
        """Мягкое удаление: событие скрывается, записи участников сохраняются для отчётов."""
        self.update_event(event_id, active=0)

    def is_registered(self, event_id, user_id):
        return bool(self.scalar("SELECT 1 FROM registrations WHERE event_id=? AND user_id=?",
                                (event_id, user_id)))

    def register(self, event_id, user_id):
        self.execute("INSERT OR IGNORE INTO registrations(event_id, user_id, ts) VALUES(?, ?, ?)",
                     (event_id, user_id, self.now().isoformat()))

    def unregister(self, event_id, user_id):
        self.execute("DELETE FROM registrations WHERE event_id=? AND user_id=?", (event_id, user_id))

    def participants(self, event_id):
        return self.all("SELECT u.*, r.ts AS registered_at FROM registrations r "
                        "JOIN users u ON u.user_id=r.user_id WHERE r.event_id=? ORDER BY r.ts", (event_id,))

    def user_events(self, user_id):
        return self.all("SELECT e.* FROM registrations r JOIN events e ON e.id=r.event_id "
                        "WHERE r.user_id=? AND e.active=1 ORDER BY COALESCE(e.starts_at, '9999')", (user_id,))

    # ---------- расписание ----------
    def schedule(self, weekday=None):
        if weekday is None:
            return self.all("SELECT * FROM schedule ORDER BY weekday, time")
        return self.all("SELECT * FROM schedule WHERE weekday=? ORDER BY time", (weekday,))

    def add_schedule(self, weekday, time, title, place=""):
        self.execute("INSERT INTO schedule(weekday, time, title, place) VALUES(?, ?, ?, ?)",
                     (weekday, time, title, place))

    def delete_schedule(self, item_id):
        self.execute("DELETE FROM schedule WHERE id=?", (item_id,))

    # ---------- обратная связь ----------
    def add_feedback(self, user_id, text):
        self.execute("INSERT INTO feedback(user_id, text, ts) VALUES(?, ?, ?)",
                     (user_id, text, self.now().isoformat()))

    def feedback(self, limit=10):
        return self.all("SELECT f.*, u.first_name, u.name FROM feedback f "
                        "LEFT JOIN users u ON u.user_id=f.user_id ORDER BY f.id DESC LIMIT ?", (limit,))

    # ---------- викторина ----------
    def add_quiz_result(self, user_id, score, total):
        self.execute("INSERT INTO quiz_results(user_id, score, total, ts) VALUES(?, ?, ?, ?)",
                     (user_id, score, total, self.now().isoformat()))

    def quiz_top(self, limit=10):
        return self.all(
            "SELECT q.user_id, MAX(q.score) AS best, COUNT(*) AS games, "
            "COALESCE(u.name, u.first_name, 'Без имени') AS who "
            "FROM quiz_results q LEFT JOIN users u ON u.user_id=q.user_id "
            "GROUP BY q.user_id ORDER BY best DESC, games ASC LIMIT ?", (limit,))

    # ---------- аналитика ----------
    def log_action(self, user_id, action):
        self.execute("INSERT INTO actions(user_id, action, ts) VALUES(?, ?, ?)",
                     (user_id, action, self.now().isoformat()))

    def stats(self):
        now = self.now()
        week_ago = (now - timedelta(days=7)).isoformat()
        day_start = now.replace(hour=0, minute=0, second=0).isoformat()
        q = self.scalar
        return {
            "users": q("SELECT COUNT(*) FROM users"),
            "new_week": q("SELECT COUNT(*) FROM users WHERE created_at>=?", (week_ago,)),
            "active_today": q("SELECT COUNT(*) FROM users WHERE last_seen>=?", (day_start,)),
            "active_week": q("SELECT COUNT(*) FROM users WHERE last_seen>=?", (week_ago,)),
            "with_profile": q("SELECT COUNT(*) FROM users WHERE goal IS NOT NULL AND weight IS NOT NULL"),
            "blocked": q("SELECT COUNT(*) FROM users WHERE blocked=1"),
            "workouts": q("SELECT COUNT(*) FROM workouts"),
            "workout_minutes": q("SELECT COALESCE(SUM(minutes), 0) FROM workouts"),
            "registrations": q("SELECT COUNT(*) FROM registrations"),
            "feedback": q("SELECT COUNT(*) FROM feedback"),
            "quiz_games": q("SELECT COUNT(*) FROM quiz_results"),
            "actions_week": q("SELECT COUNT(*) FROM actions WHERE ts>=?", (week_ago,)),
            "top_actions": self.all(
                "SELECT action, COUNT(*) AS n FROM actions WHERE ts>=? "
                "GROUP BY action ORDER BY n DESC LIMIT 7", (week_ago,)),
        }
