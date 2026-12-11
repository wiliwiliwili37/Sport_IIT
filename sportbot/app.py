"""Приложение: подключение к MAX, разбор событий, главный цикл и фоновые задачи."""
import json
import logging
import threading
import time

import requests

from . import seed
from .db import Database
from .max_api import MaxApi, MaxApiError
from .router import Context, router, short

log = logging.getLogger("sportbot")


class App:
    def __init__(self, cfg, api: MaxApi = None, db: Database = None):
        self.cfg = cfg
        self.api = api or MaxApi(cfg.token, cfg.api_url, verify=cfg.ca_bundle or True)
        self.db = db or Database(cfg.db_path, cfg.tz)
        self.me = {}
        self.stop_event = threading.Event()
        # регистрация обработчиков (импорт модулей добавляет их в router)
        from . import handlers  # noqa: F401

    # ======================= отправка =======================
    def send(self, to, text, keyboard=None, attachments=None):
        """Отправка с повторами: картинка ещё обрабатывается → ждём; не принята разметка → без неё."""
        fmt = "markdown"
        for attempt in range(4):
            try:
                self.api.send_message(to, text=text, keyboard=keyboard, attachments=attachments, fmt=fmt)
                log.info("→ %s: %s%s", to, "[вложение] " if attachments else "", short(text))
                return True
            except MaxApiError as e:
                body = str(e.body).lower()
                if attachments and "not.ready" in body and attempt < 3:
                    time.sleep(1.5)
                    continue
                if e.status == 400 and fmt and ("format" in body or "markup" in body or "markdown" in body):
                    fmt, text = None, (text or "").replace("**", "")
                    continue
                if e.status == 403 and "user_id" in to:
                    self.db.update_user(to["user_id"], blocked=1)
                log.error("Ошибка отправки %s: %s", to, e)
                return False
            except requests.RequestException as e:
                log.error("Сеть: не удалось отправить %s: %s", to, e)
                return False
        return False

    # ---------- картинки ----------
    def file_image(self, filename):
        """Payload картинки из папки images/: загружается один раз, дальше берётся из кэша."""
        key = f"img:{filename}"
        cached = self.db.get_kv(key)
        if cached:
            return json.loads(cached)
        path = self.cfg.images_dir / filename
        if not path.exists():
            return None
        try:
            payload = self.api.upload_image(path.name, path.read_bytes())
        except (MaxApiError, requests.RequestException, KeyError, ValueError) as e:
            log.warning("Не удалось загрузить картинку %s: %s", filename, e)
            return None
        self.db.set_kv(key, json.dumps(payload))
        return payload

    def forget_image(self, filename):
        self.db.execute("DELETE FROM kv WHERE key=?", (f"img:{filename}",))

    def png(self, data, name="chart.png"):
        try:
            return self.api.upload_image(name, data)
        except (MaxApiError, requests.RequestException, KeyError, ValueError) as e:
            log.warning("Не удалось загрузить график: %s", e)
            return None

    # ======================= разбор событий =======================
    def handle(self, upd):
        t = upd.get("update_type")
        try:
            if t == "message_created":
                self._on_message(upd)
            elif t == "message_callback":
                self._on_callback(upd)
            elif t == "bot_started":
                self._on_started(upd)
            elif t == "bot_stopped":
                user = upd.get("user") or {}
                if user.get("user_id"):
                    self.db.update_user(user["user_id"], blocked=1)
                    log.info("← %s остановил бота", user.get("first_name"))
            else:
                log.debug("Пропущено событие %s", t)
        except Exception:
            log.exception("Ошибка обработки события: %s", json.dumps(upd, ensure_ascii=False)[:600])

    def _user(self, u):
        user = self.db.touch_user(u["user_id"], u.get("first_name"), u.get("username"))
        if u["user_id"] in self.cfg.admin_ids and not user.get("is_admin"):
            self.db.update_user(u["user_id"], is_admin=1)
            user = self.db.user(u["user_id"])
        return user

    def _on_started(self, upd):
        u = upd.get("user") or {}
        if not u.get("user_id"):
            return
        user = self._user(u)
        to = {"chat_id": upd["chat_id"]} if upd.get("chat_id") else {"user_id": u["user_id"]}
        log.info("← %s нажал «Начать»", u.get("first_name"))
        self.db.log_action(u["user_id"], "start")
        ctx = Context(self, user, to)
        router.commands["/start"](ctx, [])

    def _on_message(self, upd):
        msg = upd.get("message") or {}
        sender = msg.get("sender") or {}
        rec = msg.get("recipient") or {}
        if sender.get("is_bot") or not sender.get("user_id"):
            return
        if rec.get("chat_type") not in (None, "dialog"):
            return  # бот работает в личных сообщениях
        user = self._user(sender)
        to = {"chat_id": rec["chat_id"]} if rec.get("chat_id") else {"user_id": sender["user_id"]}
        body = msg.get("body") or {}
        text = (body.get("text") or "").strip()
        log.info("← %s: %s", sender.get("first_name") or sender["user_id"],
                 short(text) or "[вложение]")
        ctx = Context(self, user, to, text=text, message=msg)

        if text.startswith("/"):
            parts = text.split()
            cmd = parts[0].lower().split("@")[0]
            fn = router.commands.get(cmd)
            if fn:
                ctx.clear_state()
                self.db.log_action(ctx.uid, "cmd" + cmd)
                fn(ctx, parts[1:])
                return

        state, _ = ctx.state
        if state:
            fn = router.states.get(state)
            if fn:
                fn(ctx)
                return
            ctx.clear_state()

        if router.text_handler:
            router.text_handler(ctx)

    def _on_callback(self, upd):
        c = upd.get("callback") or {}
        u = c.get("user") or {}
        if not u.get("user_id"):
            return
        user = self._user(u)
        msg = upd.get("message") or {}
        rec = msg.get("recipient") or {}
        to = {"chat_id": rec["chat_id"]} if rec.get("chat_id") else {"user_id": u["user_id"]}
        payload = c.get("payload") or ""
        log.info("← %s нажал: %s", u.get("first_name") or u["user_id"], payload)
        ctx = Context(self, user, to, message=msg, callback=c)
        section, *args = payload.split(":")

        # Нажатие кнопки другого раздела прерывает незаконченный диалог
        state, _ = ctx.state
        if state and state.split(":")[0] != section:
            ctx.clear_state()

        fn = router.callbacks.get(section)
        try:
            if fn:
                self.db.log_action(ctx.uid, section)
                fn(ctx, args)
            else:
                ctx.menu("Кнопка устарела, вот актуальное меню 👇")
        finally:
            ctx.finish_callback()

    # ======================= запуск =======================
    def prepare(self):
        self.me = self.api.get_me()
        log.info("Бот запущен: %s (@%s, id %s)", self.me.get("first_name") or self.me.get("name"),
                 self.me.get("username"), self.me.get("user_id"))
        if self.me.get("username"):
            log.info("Ссылка на бота: https://max.ru/%s", self.me["username"])

        # При включённом webhook MAX шлёт события туда, а /updates молчит.
        # Официальная библиотека MAX перед long polling снимает подписки — делаем так же.
        try:
            for s in self.api.get_subscriptions():
                self.api.unsubscribe(s["url"])
                log.info("Отключён webhook %s (мешал получать сообщения)", s["url"])
        except (MaxApiError, requests.RequestException, KeyError) as e:
            log.warning("Не удалось проверить webhook-подписки: %s", e)

        try:
            self.api.set_commands([
                ("start", "Главное меню"),
                ("profile", "Мой профиль"),
                ("train", "Тренировки"),
                ("food", "Питание и КБЖУ"),
                ("events", "Спортивные события"),
                ("help", "Что умеет бот"),
                ("cancel", "Отменить ввод"),
            ])
        except (MaxApiError, requests.RequestException) as e:
            log.warning("Не удалось установить команды: %s", e)

        seed.ensure(self.db, self.cfg)
        if not self.cfg.admin_ids and not self.cfg.admin_password:
            log.warning("Администратор не настроен: задайте ADMIN_PASSWORD или ADMIN_IDS в .env")

    def run(self):
        from .scheduler import Scheduler
        self.prepare()
        Scheduler(self).start()
        log.info("Жду сообщений. Напишите боту в MAX. Остановить: Ctrl+C или закройте окно.")
        delay = 3
        while not self.stop_event.is_set():
            try:
                res = self.api.get_updates(marker=self._marker())
                delay = 3
            except MaxApiError as e:
                if e.status == 401:
                    log.error("Неверный токен (401). Проверьте MAX_BOT_TOKEN в .env.")
                    raise
                log.warning("MAX ответил ошибкой: %s — повтор через %d с", e, delay)
                self.stop_event.wait(delay)
                delay = min(delay * 2, 60)
                continue
            except requests.exceptions.SSLError:
                raise
            except requests.RequestException as e:
                log.warning("Нет связи с MAX (%s) — повтор через %d с", type(e).__name__, delay)
                self.stop_event.wait(delay)
                delay = min(delay * 2, 60)
                continue

            for upd in res.get("updates") or []:
                self.handle(upd)
            if res.get("marker") is not None:
                self.db.set_kv("marker", str(res["marker"]))

    def _marker(self):
        m = self.db.get_kv("marker")
        return int(m) if m and m.lstrip("-").isdigit() else None

