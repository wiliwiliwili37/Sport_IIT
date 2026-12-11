"""Обработчики разделов бота. Импорт модуля регистрирует его обработчики в router."""
from . import common, profile, training, nutrition, calculators, trackers  # noqa: F401
from . import events, schedule, quiz, reminders, feedback, admin  # noqa: F401
