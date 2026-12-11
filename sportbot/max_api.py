"""Клиент Bot API мессенджера MAX (https://dev.max.ru/docs-api).

Используемые методы:
  GET    /me             — информация о боте
  PATCH  /me/commands    — команды бота в меню «/»
  GET    /subscriptions  — webhook-подписки (снимаем их перед long polling)
  DELETE /subscriptions
  GET    /updates        — получение событий (long polling)
  POST   /messages       — отправка сообщения
  POST   /answers        — ответ на нажатие callback-кнопки (в т.ч. редактирование сообщения)
  POST   /uploads        — загрузка картинок и файлов
  POST   /chats/{id}/actions — индикатор «печатает…»
"""
import json
import logging
import time

import requests

log = logging.getLogger("max_api")

MAX_TEXT = 4000  # ограничение MAX на длину текста сообщения


class MaxApiError(Exception):
    def __init__(self, status, body):
        super().__init__(f"MAX API {status}: {body}")
        self.status = status
        self.body = body


class MaxApi:
    def __init__(self, token, base_url="https://platform-api2.max.ru", verify=True):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        # Токен передаётся только в заголовке Authorization (требование MAX)
        self.session.headers.update({"Authorization": token})
        # verify передаём в каждый запрос явно: иначе переменные окружения
        # REQUESTS_CA_BUNDLE / CURL_CA_BUNDLE молча подменяют сертификаты
        self.verify = verify

    # ---------- базовый запрос ----------
    def _request(self, method, path, params=None, body=None, timeout=40):
        url = self.base_url + path
        for attempt in range(5):
            resp = self.session.request(method, url, params=params, json=body,
                                        timeout=timeout, verify=self.verify)
            if resp.status_code == 429:  # слишком часто — подождать и повторить
                time.sleep(1 + attempt)
                continue
            if resp.status_code >= 400:
                raise MaxApiError(resp.status_code, resp.text)
            return resp.json() if resp.content else {}
        raise MaxApiError(429, "too many requests")

    # ---------- бот ----------
    def get_me(self):
        return self._request("GET", "/me")

    def set_commands(self, commands):
        body = {"commands": [{"name": n, "description": d} for n, d in commands]}
        return self._request("PATCH", "/me/commands", body=body)

    def get_subscriptions(self):
        return self._request("GET", "/subscriptions").get("subscriptions", [])

    def unsubscribe(self, url):
        return self._request("DELETE", "/subscriptions", params={"url": url})

    def get_updates(self, marker=None, timeout=30, limit=100):
        params = {"timeout": timeout, "limit": limit}
        if marker is not None:
            params["marker"] = marker
        return self._request("GET", "/updates", params=params, timeout=timeout + 15)

    # ---------- сообщения ----------
    def send_message(self, to, text=None, keyboard=None, attachments=None, fmt="markdown"):
        """to — {"chat_id": ...} или {"user_id": ...}."""
        return self._request("POST", "/messages", params=to,
                             body=self.message_body(text, keyboard, attachments, fmt))

    def answer_callback(self, callback_id, notification=None, message=None):
        body = {}
        if notification:
            body["notification"] = notification
        if message is not None:
            body["message"] = message
        return self._request("POST", "/answers", params={"callback_id": callback_id}, body=body)

    def typing(self, chat_id):
        try:
            self._request("POST", f"/chats/{chat_id}/actions", body={"action": "typing_on"}, timeout=10)
        except (MaxApiError, requests.RequestException):
            pass

    # ---------- загрузки ----------
    def _upload(self, kind, filename, data):
        info = self._request("POST", "/uploads", params={"type": kind})
        # Сам файл уходит на отдельный сервер загрузки, без токена бота
        resp = requests.post(info["url"], files={"data": (filename, data)},
                             timeout=120, verify=self.verify)
        if resp.status_code >= 400:
            raise MaxApiError(resp.status_code, resp.text)
        payload = resp.json() if resp.content else {}
        # Для файлов MAX может вернуть token в ответе /uploads, а не загрузчика
        if not payload.get("token") and not payload.get("photos") and info.get("token"):
            payload = {"token": info["token"]}
        return payload

    def upload_image(self, filename, data: bytes):
        """Возвращает payload для вложения {"type": "image"}."""
        return self._upload("image", filename, data)

    def upload_file(self, filename, data: bytes):
        """Возвращает payload для вложения {"type": "file"}."""
        return self._upload("file", filename, data)

    # ---------- вспомогательное ----------
    @staticmethod
    def message_body(text, keyboard=None, attachments=None, fmt="markdown"):
        if text is not None and len(text) > MAX_TEXT:
            text = text[:MAX_TEXT - 1] + "…"
        body = {"text": text}
        if fmt:
            body["format"] = fmt
        att = list(attachments or [])
        if keyboard:
            att.append(keyboard)
        body["attachments"] = att
        return body


def dump(obj):
    return json.dumps(obj, ensure_ascii=False)
