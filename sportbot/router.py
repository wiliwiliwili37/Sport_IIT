"""Маршрутизация событий MAX по обработчикам.

* Команды («/start») — по имени.
* Нажатия кнопок — по префиксу payload до первого двоеточия: "ev:open:3" → раздел "ev",
  обработчик получает список аргументов ["open", "3"].
* Ввод данных в многошаговых диалогах (FSM) — по имени текущего состояния пользователя.
* Остальной текст — в обработчик свободного текста (NLP).
"""
import logging

import requests

from . import keyboards as K
from .max_api import MaxApi, MaxApiError

log = logging.getLogger("router")


def short(text, n=70):
    text = (text or "").replace("\n", " ")
    return text if len(text) <= n else text[:n - 1] + "…"


class Router:
    def __init__(self):
        self.commands = {}
        self.callbacks = {}
        self.states = {}
        self.text_handler = None

    def command(self, *names):
        def deco(fn):
            for n in names:
                self.commands[n] = fn
            return fn
        return deco

    def callback(self, *prefixes):
        def deco(fn):
            for p in prefixes:
                self.callbacks[p] = fn
            return fn
        return deco

    def state(self, *names):
        def deco(fn):
            for n in names:
                self.states[n] = fn
            return fn
        return deco

    def text(self, fn):
        self.text_handler = fn
        return fn


router = Router()


class Context:
    """Всё, что нужно обработчику: пользователь, куда отвечать и как."""

    def __init__(self, app, user, to, text="", message=None, callback=None):
        self.app = app
        self.api: MaxApi = app.api
        self.db = app.db
        self.cfg = app.cfg
        self.user = user
        self.uid = user["user_id"]
        self.to = to
        self.text = text or ""
        self.message = message or {}
        self.callback = callback
        self._answered = False

    # ---------- свойства ----------
    @property
    def is_callback(self):
        return self.callback is not None

    @property
    def is_admin(self):
        return bool(self.user.get("is_admin")) or self.uid in self.cfg.admin_ids

    @property
    def name(self):
        return self.user.get("name") or self.user.get("first_name") or ""

    def refresh_user(self):
        self.user = self.db.user(self.uid)
        return self.user

    # ---------- состояние диалога ----------
    @property
    def state(self):
        return self.db.get_state(self.uid)

    def set_state(self, state, **data):
        self.db.set_state(self.uid, state, data)

    def clear_state(self):
        self.db.set_state(self.uid, None)

    # ---------- ответы ----------
    def reply(self, text, keyboard=None, attachments=None, edit=True):
        """Ответить. При нажатии кнопки — по умолчанию отредактировать сообщение с кнопкой,
        чтобы чат не засорялся (если не получится — отправить новое)."""
        if self.is_callback and edit and not self._answered:
            body = MaxApi.message_body(text, keyboard, attachments)
            try:
                self.api.answer_callback(self.callback["callback_id"], message=body)
                self._answered = True
                log.info("✎ %s: %s", self.uid, short(text))
                return True
            except (MaxApiError, requests.RequestException) as e:
                log.warning("Не удалось изменить сообщение (%s), отправляю новое", e)
        return self.send(text, keyboard, attachments)

    def send(self, text, keyboard=None, attachments=None, to=None):
        """Всегда новое сообщение."""
        return self.app.send(to or self.to, text, keyboard, attachments)

    def notify(self, text):
        """Короткое всплывающее уведомление в ответ на нажатие кнопки."""
        if self.is_callback and not self._answered:
            try:
                self.api.answer_callback(self.callback["callback_id"], notification=text)
            except (MaxApiError, requests.RequestException) as e:
                log.warning("answer_callback: %s", e)
            self._answered = True

    def finish_callback(self):
        """У каждого нажатия должен быть ответ — иначе кнопка «крутится»."""
        if self.is_callback and not self._answered:
            self.notify("✓")

    def menu(self, text="Выбери раздел 👇"):
        self.reply(text, K.main_menu(self.is_admin))
