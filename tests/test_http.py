"""Протокольный тест: настоящий HTTP-клиент MaxApi против локального сервера, имитирующего MAX."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sportbot.app import App  # noqa: E402
from sportbot.config import BASE_DIR, Config  # noqa: E402

TOKEN = "TEST-TOKEN"


def upd_msg(text, uid=7):
    return {"update_type": "message_created", "timestamp": 1, "message": {
        "sender": {"user_id": uid, "first_name": "Тест", "is_bot": False},
        "recipient": {"chat_id": 700, "chat_type": "dialog"}, "timestamp": 1,
        "body": {"mid": "m", "seq": 1, "text": text}}}


def upd_cb(payload, uid=7):
    return {"update_type": "message_callback", "timestamp": 1, "callback": {
        "timestamp": 1, "callback_id": "cb-" + payload, "payload": payload,
        "user": {"user_id": uid, "first_name": "Тест", "is_bot": False}},
        "message": {"recipient": {"chat_id": 700, "chat_type": "dialog"}, "timestamp": 1, "body": {"mid": "m"}}}


class FakeMax:
    def __init__(self, script):
        self.script = list(script)
        self.log = []
        self.subs = ["https://old.example/hook"]
        self.errors = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def _handle(self, method):
                try:
                    fake.route(self, method)
                except AssertionError as e:
                    fake.errors.append(f"{method} {self.path}: {e}")
                    self._json(400, {"code": "test.assert", "message": str(e)})

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

            def do_PATCH(self):
                self._handle("PATCH")

            def do_DELETE(self):
                self._handle("DELETE")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def route(self, h, method):
        u = urlparse(h.path)
        q = parse_qs(u.query)
        n = int(h.headers.get("Content-Length") or 0)
        raw = h.rfile.read(n) if n else b""
        if u.path == "/upload":
            assert "multipart/form-data" in h.headers["Content-Type"]
            assert "Authorization" not in h.headers, "токен не должен уходить на сервер загрузки"
            self.log.append(("upload", len(raw)))
            return h._json(200, {"photos": {"x": {"token": "PHOTO"}}})
        assert h.headers.get("Authorization") == TOKEN, "нет токена в заголовке Authorization"
        assert "access_token" not in q, "токен нельзя передавать в query"
        body = json.loads(raw) if raw else None
        key = (method, u.path)
        if key == ("GET", "/me"):
            return h._json(200, {"user_id": 1, "first_name": "Спорт ИИТ", "username": "test_bot", "is_bot": True})
        if key == ("GET", "/subscriptions"):
            return h._json(200, {"subscriptions": [{"url": s, "time": 1} for s in self.subs]})
        if key == ("DELETE", "/subscriptions"):
            self.subs.remove(q["url"][0])
            self.log.append(("unsubscribe", q["url"][0]))
            return h._json(200, {"success": True})
        if key == ("PATCH", "/me/commands"):
            assert all(1 <= len(c["name"]) <= 64 for c in body["commands"])
            self.log.append(("commands", len(body["commands"])))
            return h._json(200, {})
        if key == ("GET", "/updates"):
            if self.subs:  # как в MAX: при активном webhook long polling ничего не отдаёт
                time.sleep(0.05)
                return h._json(200, {"updates": [], "marker": None})
            if not self.script:
                time.sleep(0.05)
                return h._json(200, {"updates": [], "marker": 100})
            return h._json(200, {"updates": [self.script.pop(0)], "marker": 100 - len(self.script)})
        if key == ("POST", "/messages"):
            assert "chat_id" in q or "user_id" in q
            assert body["text"] and len(body["text"]) <= 4000
            self.log.append(("send", body["text"], [a["type"] for a in body["attachments"]]))
            return h._json(200, {"message": {}})
        if key == ("POST", "/answers"):
            assert q.get("callback_id")
            assert body.get("message") or body.get("notification")
            self.log.append(("answer", (body.get("message") or {}).get("text") or body.get("notification"),
                             [a["type"] for a in (body.get("message") or {}).get("attachments") or []]))
            return h._json(200, {"success": True})
        if key == ("POST", "/uploads"):
            assert q["type"] in (["image"], ["file"])
            return h._json(200, {"url": self.url + "/upload"})
        raise AssertionError(f"неожиданный запрос {key}")

    def close(self):
        self.server.shutdown()


class HttpTest(unittest.TestCase):
    def test_full_cycle(self):
        script = [upd_msg("/start"), upd_msg("привет"), upd_cb("ev"), upd_cb("ev:open:1"),
                  upd_cb("ev:reg:1"), upd_msg("вес 70"), upd_cb("sched")]
        fake = FakeMax(script)
        tmp = tempfile.TemporaryDirectory()
        cfg = Config(token=TOKEN, api_url=fake.url, data_dir=Path(tmp.name), images_dir=BASE_DIR / "images")
        app = App(cfg)
        t = threading.Thread(target=app.run, daemon=True)
        t.start()
        for _ in range(100):
            if not fake.script and len([x for x in fake.log if x[0] in ("send", "answer")]) >= len(script):
                break
            time.sleep(0.05)
        time.sleep(0.3)
        app.stop_event.set()
        t.join(5)
        fake.close()
        app.db.close()
        tmp.cleanup()

        self.assertEqual(fake.errors, [])
        self.assertIn(("unsubscribe", "https://old.example/hook"), fake.log)
        texts = " | ".join(str(x[1]) for x in fake.log if x[0] in ("send", "answer"))
        self.assertIn("спортивный помощник", texts)
        self.assertIn("Турнир по волейболу", texts)
        self.assertIn("Ты записан", texts)
        self.assertIn("Записал 70 кг", texts)
        self.assertIn("ПН: 10:00 — Волейбол", texts)
        self.assertTrue(any(x[0] == "upload" for x in fake.log), "картинка события загружена")
        self.assertTrue(any(x[0] == "answer" and "image" in x[2] for x in fake.log), "карточка с фото")


if __name__ == "__main__":
    unittest.main()
