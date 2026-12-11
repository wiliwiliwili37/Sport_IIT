"""Фитнес-калькуляторы. Чистые функции без зависимостей — их легко тестировать.

Формулы:
  * ИМТ = вес / рост² (классификация ВОЗ);
  * базовый обмен (BMR) — формула Миффлина — Сан Жеора (1990);
  * суточная норма (TDEE) = BMR × коэффициент активности;
  * калории на тренировку = MET × вес × время в часах (Compendium of Physical Activities);
  * максимальный пульс — формула Танаки: 208 − 0,7 × возраст.
"""
from dataclasses import dataclass

GOALS = {
    "lose": "Похудеть",
    "gain": "Набрать массу",
    "keep": "Поддержание формы",
}

# ключ: (название, коэффициент активности, добавка воды в мл)
ACTIVITY = {
    "min": ("Минимальная — сидячий образ жизни", 1.2, 0),
    "low": ("Низкая — 1–3 тренировки в неделю", 1.375, 300),
    "mid": ("Средняя — 3–5 тренировок в неделю", 1.55, 500),
    "high": ("Высокая — 6–7 тренировок в неделю", 1.725, 700),
    "extreme": ("Очень высокая — спорт каждый день", 1.9, 1000),
}

GENDERS = {"m": "Мужской", "f": "Женский"}

# ключ: (название, MET)
WORKOUT_KINDS = {
    "strength": ("💪 Силовая", 5.0),
    "cardio": ("🏃 Бег / кардио", 8.0),
    "games": ("🏐 Игровой спорт", 6.5),
    "swim": ("🏊 Плавание", 7.0),
    "bike": ("🚴 Велосипед", 7.5),
    "walk": ("🚶 Ходьба", 3.5),
    "stretch": ("🧘 Растяжка / йога", 2.5),
}


@dataclass
class Bmi:
    value: float
    category: str
    emoji: str


def bmi(weight, height_cm):
    h = height_cm / 100
    v = round(weight / (h * h), 1)
    if v < 16:
        cat, em = "выраженный дефицит массы", "🔴"
    elif v < 18.5:
        cat, em = "недостаточная масса", "🟡"
    elif v < 25:
        cat, em = "норма", "🟢"
    elif v < 30:
        cat, em = "избыточная масса", "🟡"
    elif v < 35:
        cat, em = "ожирение I степени", "🟠"
    elif v < 40:
        cat, em = "ожирение II степени", "🔴"
    else:
        cat, em = "ожирение III степени", "🔴"
    return Bmi(v, cat, em)


def healthy_weight_range(height_cm):
    h = height_cm / 100
    return round(18.5 * h * h, 1), round(24.9 * h * h, 1)


def bmr(weight, height_cm, age, gender):
    base = 10 * weight + 6.25 * height_cm - 5 * age
    return round(base + (5 if gender == "m" else -161))


def tdee(weight, height_cm, age, gender, activity):
    factor = ACTIVITY.get(activity, ACTIVITY["min"])[1]
    return round(bmr(weight, height_cm, age, gender) * factor)


def target_calories(maintenance, goal):
    if goal == "lose":
        return round(maintenance * 0.85)   # дефицит 15 %
    if goal == "gain":
        return round(maintenance * 1.10)   # профицит 10 %
    return maintenance


@dataclass
class Macros:
    kcal: int
    protein: int
    fat: int
    carbs: int


def macros(kcal, weight, goal):
    protein_per_kg = {"lose": 2.0, "gain": 1.8}.get(goal, 1.6)
    fat_per_kg = {"lose": 0.8, "gain": 1.0}.get(goal, 0.9)
    protein = round(weight * protein_per_kg)
    fat = round(weight * fat_per_kg)
    carbs = max(0, round((kcal - protein * 4 - fat * 9) / 4))
    return Macros(kcal, protein, fat, carbs)


def water_norm(weight, activity=None):
    extra = ACTIVITY.get(activity, ACTIVITY["min"])[2] if activity else 0
    return int(round((weight * 30 + extra) / 50) * 50)


def max_heart_rate(age):
    return round(208 - 0.7 * age)


def heart_zones(age):
    hr = max_heart_rate(age)
    zones = [
        ("1️⃣ Восстановление", 0.50, 0.60),
        ("2️⃣ Жиросжигание", 0.60, 0.70),
        ("3️⃣ Аэробная", 0.70, 0.80),
        ("4️⃣ Анаэробная", 0.80, 0.90),
        ("5️⃣ Максимальная", 0.90, 1.00),
    ]
    return hr, [(n, round(hr * a), round(hr * b)) for n, a, b in zones]


def workout_kcal(kind, minutes, weight):
    met = WORKOUT_KINDS.get(kind, ("", 5.0))[1]
    return round(met * (weight or 70) * minutes / 60)


def progress_bar(value, total, width=10):
    if total <= 0:
        return "░" * width
    filled = min(width, int(round(width * value / total)))
    return "█" * filled + "░" * (width - filled)


def missing_fields(user, need=("gender", "age", "height", "weight", "activity", "goal")):
    return [f for f in need if not user or user.get(f) in (None, "")]
