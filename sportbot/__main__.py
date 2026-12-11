"""Точка входа: python -m sportbot"""
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

import requests

from . import __version__, certs
from .config import BASE_DIR, Config


def disable_quick_edit():
    """Windows: щелчок мышью по окну консоли «замораживает» программу (режим выделения).
    Отключаем этот режим, чтобы бот не зависал от случайного клика."""
    if os.name != "nt":
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.GetStdHandle(-10)  # STD_INPUT_HANDLE
        mode = ctypes.c_uint32()
        if k32.GetConsoleMode(h, ctypes.byref(mode)):
            k32.SetConsoleMode(h, (mode.value & ~0x0040) | 0x0080)  # без QUICK_EDIT, с EXTENDED_FLAGS
    except Exception:
        pass


def setup_logging(cfg):
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S"))
    file = RotatingFileHandler(cfg.data_dir / "bot.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    file.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(cfg.log_level)
    root.handlers[:] = [console, file]
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("matplotlib").setLevel(logging.WARNING)
    logging.getLogger("PIL").setLevel(logging.WARNING)


def main():
    disable_quick_edit()
    try:  # кириллица в консоли Windows
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass
    cfg = Config.from_env()
    setup_logging(cfg)
    log = logging.getLogger("sportbot")
    log.info("SportIIT bot v%s", __version__)
    if not cfg.token:
        sys.exit("Не задан MAX_BOT_TOKEN (в .env или переменной окружения).")
    if not cfg.ca_bundle:
        # Список доверенных сертификатов: стандартный + сертификаты Минцифры (нужны для MAX)
        cfg.ca_bundle = certs.ensure_bundle(BASE_DIR)

    from .app import App
    app = App(cfg)
    try:
        app.run()
    except KeyboardInterrupt:
        log.info("Остановлено.")
    except requests.exceptions.SSLError as e:
        log.error("Ошибка SSL при подключении к MAX: %s", e)
        sys.exit("\nНе удалось проверить сертификат MAX. Скачайте корневой и выпускающий сертификаты "
                 "Минцифры на https://www.gosuslugi.ru/crt (версии для Linux, .crt) и положите их "
                 "в папку certs рядом с bot.py, затем запустите бота снова.")
    finally:
        app.stop_event.set()


if __name__ == "__main__":
    main()
