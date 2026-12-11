"""Конструкторы inline-клавиатур MAX."""


def btn(text, payload):
    """Callback-кнопка: нажатие приходит боту событием message_callback с этим payload."""
    return {"type": "callback", "text": text[:128], "payload": payload[:1024]}


def link(text, url):
    return {"type": "link", "text": text[:128], "url": url}


def kb(*rows):
    """kb([btn, btn], [btn]) — строки кнопок. Пустые строки пропускаются."""
    rows = [list(r) for r in rows if r]
    return {"type": "inline_keyboard", "payload": {"buttons": rows}}


def grid(buttons, cols=2):
    return [buttons[i:i + cols] for i in range(0, len(buttons), cols)]


BACK_MENU = btn("⬅️ В меню", "menu")


def back(payload="menu", text="⬅️ Назад"):
    return btn(text, payload)


def main_menu(is_admin=False):
    rows = [
        [btn("🏋️ Тренировки", "train"), btn("🍎 Питание", "food")],
        [btn("💧 Вода", "water"), btn("⚖️ Вес", "weight")],
        [btn("🧮 Калькуляторы", "calc"), btn("📅 Расписание", "sched")],
        [btn("🏆 События", "ev"), btn("🧠 Викторина", "quiz")],
        [btn("🔥 Мотивация", "motiv"), btn("⏰ Напоминания", "rem")],
        [btn("👤 Профиль", "prof"), btn("✉️ Обратная связь", "fb")],
    ]
    if is_admin:
        rows.append([btn("🛠 Админ-панель", "adm")])
    return kb(*rows)


def cancel(payload="cancel"):
    return kb([btn("✖️ Отмена", payload)])
