"""Тестовый стенд: бот целиком, но вместо сервера MAX — FakeApi в памяти.

FakeApi проверяет ограничения MAX (длина текста, кнопок, payload), поэтому
тесты ловят и ошибки логики, и сообщения, которые MAX бы отклонил.
"""
import itertools
import logging
import tempfile
from pathlib import Path

from sportbot.app import App
from sportbot.config import BASE_DIR, Config
from sportbot.max_api import MaxApi

_ids = itertools.count(1)


class FakeApi:
    def __init__(self):
        self.out = []          # все ответы бота по порядку
        self.uploads = []
        self.subscriptions = []
        self.commands = None

    # --- проверки ограничений MAX ---
    @staticmethod
    def _check_body(body):
        text = body.get("text")
        assert text is None or len(text) <= 4000, "текст длиннее 4000"
        for a in body.get("attachments") or []:
            if a["type"] == "inline_keyboard":
                rows = a["payload"]["buttons"]
                assert 1 <= len(rows) <= 30, "строк кнопок должно быть 1..30"
                for row in rows:
                    assert 1 <= len(row) <= 7, "в строке 1..7 кнопок"
                    for b in row:
                        assert b["type"] in ("callback", "link")
                        assert 1 <= len(b["text"]) <= 128, "текст кнопки 1..128"
                        if b["type"] == "callback":
                            assert 1 <= len(b["payload"]) <= 1024
            else:
                assert a["type"] in ("image", "file"), a["type"]
                assert a["payload"], "пустой payload вложения"

    def _record(self, kind, to, body):
        self._check_body(body)
        buttons = [b["payload"] for a in body.get("attachments") or [] if a["type"] == "inline_keyboard"
                   for row in a["payload"]["buttons"] for b in row if b["type"] == "callback"]
        atts = [a["type"] for a in body.get("attachments") or [] if a["type"] != "inline_keyboard"]
        self.out.append({"kind": kind, "to": to, "text": body.get("text") or "", "buttons": buttons,
                         "attachments": atts})

    # --- методы MaxApi ---
    def get_me(self):
        return {"user_id": 999, "first_name": "Спорт ИИТ", "username": "test_bot", "is_bot": True}

    def set_commands(self, commands):
        self.commands = commands

    def get_subscriptions(self):
        return [{"url": u} for u in self.subscriptions]

    def unsubscribe(self, url):
        self.subscriptions.remove(url)

    def get_updates(self, marker=None, timeout=30, limit=100):
        return {"updates": [], "marker": marker}

    def send_message(self, to, text=None, keyboard=None, attachments=None, fmt="markdown"):
        self._record("send", to, MaxApi.message_body(text, keyboard, attachments, fmt))
        return {"message": {}}

    def answer_callback(self, callback_id, notification=None, message=None):
        if message is not None:
            self._record("edit", None, message)
        else:
            self.out.append({"kind": "notify", "to": None, "text": notification or "", "buttons": [],
                             "attachments": []})
        return {"success": True}

    def typing(self, chat_id):
        pass

    def upload_image(self, filename, data):
        assert data, "пустая картинка"
        self.uploads.append(("image", filename, len(data)))
        return {"photos": {"p": {"token": f"tok-{filename}"}}}

    def upload_file(self, filename, data):
        assert data
        self.uploads.append(("file", filename, data))
        return {"token": f"file-{filename}"}


class ErrorCatcher(logging.Handler):
    """Собирает ошибки из логов: исключения в обработчиках не должны теряться в тестах."""

    def __init__(self):
        super().__init__(logging.ERROR)
        self.records = []

    def emit(self, record):
        self.records.append(record)


class Harness:
    def __init__(self, admin_password="secret", admin_ids=None):
        self.tmp = tempfile.TemporaryDirectory()
        cfg = Config(token="t", data_dir=Path(self.tmp.name), images_dir=BASE_DIR / "images",
                     admin_password=admin_password, admin_ids=set(admin_ids or []))
        self.api = FakeApi()
        self.app = App(cfg, api=self.api)
        self.app.prepare()
        self.db = self.app.db
        self.errors = ErrorCatcher()
        logging.getLogger().addHandler(self.errors)

    def close(self):
        logging.getLogger().removeHandler(self.errors)
        self.db.close()
        self.tmp.cleanup()

    # --- имитация действий пользователя ---
    def msg(self, text, uid=1, name="Дима", attachments=None):
        n = len(self.api.out)
        self.app.handle({"update_type": "message_created", "timestamp": 1, "message": {
            "sender": {"user_id": uid, "first_name": name, "is_bot": False},
            "recipient": {"chat_id": 1000 + uid, "chat_type": "dialog"}, "timestamp": 1,
            "body": {"mid": f"m{next(_ids)}", "seq": 1, "text": text, "attachments": attachments}}})
        return self.api.out[n:]

    def press(self, payload, uid=1, name="Дима"):
        n = len(self.api.out)
        self.app.handle({"update_type": "message_callback", "timestamp": 1, "callback": {
            "timestamp": 1, "callback_id": f"cb{next(_ids)}", "payload": payload,
            "user": {"user_id": uid, "first_name": name, "is_bot": False}},
            "message": {"recipient": {"chat_id": 1000 + uid, "chat_type": "dialog"}, "timestamp": 1,
                        "body": {"mid": "m", "seq": 1}}})
        return self.api.out[n:]

    def start(self, uid=1, name="Дима"):
        n = len(self.api.out)
        self.app.handle({"update_type": "bot_started", "timestamp": 1, "chat_id": 1000 + uid,
                         "user": {"user_id": uid, "first_name": name, "is_bot": False}})
        return self.api.out[n:]

    def fill_profile(self, uid=1, name="Дима", gender="m", age="20", height="178", weight="70",
                     activity="mid", goal="lose"):
        self.press("prof:all", uid)
        self.msg(name, uid)
        self.press(f"prof:set:gender:{gender}", uid)
        self.msg(age, uid)
        self.msg(height, uid)
        self.msg(weight, uid)
        self.press(f"prof:set:activity:{activity}", uid)
        return self.press(f"prof:set:goal:{goal}", uid)


def texts(outs):
    return "\n---\n".join(o["text"] for o in outs)


def buttons(outs):
    return [b for o in outs for b in o["buttons"]]
