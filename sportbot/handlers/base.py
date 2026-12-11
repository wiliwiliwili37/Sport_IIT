"""Общие помощники для обработчиков."""
import re

from .. import keyboards as K

FIELD_NAMES = {
    "name": "имя", "gender": "пол", "age": "возраст", "height": "рост",
    "weight": "вес", "activity": "активность", "goal": "цель",
}

_MD = re.compile(r"[*_~`\[\]]")


def clean(text, limit=None):
    """Убирает символы разметки из пользовательского текста, чтобы не сломать форматирование."""
    text = _MD.sub("", (text or "").strip())
    return text[:limit] if limit else text


def parse_float(text, lo, hi):
    m = re.search(r"\d+(?:[.,]\d+)?", text or "")
    if not m:
        return None
    v = float(m.group(0).replace(",", "."))
    return v if lo <= v <= hi else None


def fnum(v):
    """70.0 → '70', 70.5 → '70.5'."""
    if v is None:
        return "—"
    v = float(v)
    return str(int(v)) if v == int(v) else f"{v:.1f}"


def need_profile(ctx, fields, why="для этого расчёта"):
    """Если в профиле не хватает полей — сообщает об этом и возвращает False."""
    missing = [f for f in fields if ctx.user.get(f) in (None, "")]
    if not missing:
        return True
    names = ", ".join(FIELD_NAMES[f] for f in missing)
    first = missing[0]
    ctx.reply(f"⚠️ Чтобы {why}, заполни в профиле: **{names}**.",
              K.kb([K.btn(f"✏️ Указать {FIELD_NAMES[first]}", f"prof:edit:{first}")],
                   [K.btn("👤 Профиль", "prof"), K.BACK_MENU]))
    return False


def ru_plural(n, one, few, many):
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many
