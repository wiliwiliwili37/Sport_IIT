"""Модульные тесты расчётов, распознавания текста и тренировочных программ."""
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sportbot.handlers.training import streak_days  # noqa: E402
from sportbot.services import calc, charts, nlp, training  # noqa: E402


class CalcTest(unittest.TestCase):
    def test_bmi(self):
        b = calc.bmi(70, 178)
        self.assertEqual(b.value, 22.1)
        self.assertEqual(b.category, "норма")
        self.assertEqual(calc.bmi(55, 180).category, "недостаточная масса")
        self.assertEqual(calc.bmi(100, 175).category, "ожирение I степени")

    def test_healthy_range(self):
        self.assertEqual(calc.healthy_weight_range(178), (58.6, 78.9))

    def test_bmr_mifflin(self):
        # 10·70 + 6.25·178 − 5·20 + 5 = 1717.5
        self.assertEqual(calc.bmr(70, 178, 20, "m"), 1718)
        # 10·60 + 6.25·165 − 5·25 − 161 = 1345.25
        self.assertEqual(calc.bmr(60, 165, 25, "f"), 1345)

    def test_tdee_and_target(self):
        t = calc.tdee(70, 178, 20, "m", "mid")
        self.assertEqual(t, round(1718 * 1.55))
        self.assertEqual(calc.target_calories(2000, "lose"), 1700)
        self.assertEqual(calc.target_calories(2000, "gain"), 2200)
        self.assertEqual(calc.target_calories(2000, "keep"), 2000)

    def test_macros_balance(self):
        m = calc.macros(2000, 70, "keep")
        kcal = m.protein * 4 + m.fat * 9 + m.carbs * 4
        self.assertLess(abs(kcal - 2000), 10)

    def test_water(self):
        self.assertEqual(calc.water_norm(70), 2100)
        self.assertEqual(calc.water_norm(70, "mid"), 2600)

    def test_heart_zones(self):
        hr, zones = calc.heart_zones(20)
        self.assertEqual(hr, 194)
        self.assertEqual(len(zones), 5)
        self.assertEqual(zones[-1][2], hr)

    def test_workout_kcal(self):
        self.assertEqual(calc.workout_kcal("cardio", 30, 70), 280)
        self.assertEqual(calc.workout_kcal("strength", 60, None), 350)  # вес по умолчанию 70

    def test_progress_bar(self):
        self.assertEqual(calc.progress_bar(5, 10, 10), "█████░░░░░")
        self.assertEqual(calc.progress_bar(50, 10, 4), "████")


class NlpTest(unittest.TestCase):
    CASES = {
        # фразы и ключевые слова из исходного ChatActivity
        "Привет!": "greeting",
        "здравствуйте": "greeting",
        "хочу план тренировок": "training",
        "дай программу": "training",
        "что по питанию?": "nutrition",
        "какая диета нужна": "nutrition",
        "когда волейбол": "schedule",
        "расписание": "schedule",
        "мне лень": "motivation",
        "я устал": "motivation",
        # новые
        "посчитай имт": "bmi",
        "тренировка дня": "workout_day",
        "сколько пить воды": "water",
        "какие турниры есть": "events",
        "спасибо": "thanks",
        "кто ты": "unknown",
        "весело": "unknown",
    }

    def test_intents(self):
        for text, intent in self.CASES.items():
            with self.subTest(text=text):
                self.assertEqual(nlp.detect(text)[0], intent)

    def test_numbers(self):
        self.assertEqual(nlp.detect("вес 72,5"), ("log_weight", 72.5))
        self.assertEqual(nlp.detect("Мой вес: 80 кг"), ("log_weight", 80.0))
        self.assertEqual(nlp.detect("выпил 300 мл"), ("log_water", 300))
        self.assertEqual(nlp.detect("+250"), ("log_water", 250))


class TrainingTest(unittest.TestCase):
    def test_all_programs_reference_known_exercises(self):
        for goal, levels in training.PROGRAMS.items():
            for lvl, days in levels.items():
                self.assertEqual(len(days), 3)
                for _, items in days:
                    for key, _ in items:
                        self.assertIn(key, training.EX, f"{goal}/{lvl}: {key}")

    def test_level(self):
        self.assertEqual(training.level_for(None), "beginner")
        self.assertEqual(training.level_for("high"), "intermediate")

    def test_workout_of_day_is_stable(self):
        a = training.workout_of_day("lose", "mid", "1:2026-10-20")
        b = training.workout_of_day("lose", "mid", "1:2026-10-20")
        self.assertEqual(a, b)
        self.assertEqual(a.count("\n    ↳"), 5)

    def test_streak(self):
        today = date(2026, 10, 20)
        self.assertEqual(streak_days(["2026-10-20", "2026-10-19", "2026-10-17"], today), 2)
        self.assertEqual(streak_days(["2026-10-19", "2026-10-18"], today), 2)  # сегодня ещё не было
        self.assertEqual(streak_days(["2026-10-15"], today), 0)


class ChartsTest(unittest.TestCase):
    def test_sparkline(self):
        self.assertEqual(charts.sparkline([1, 2, 3]), "▁▄█")
        self.assertEqual(len(charts.sparkline([5, 5])), 2)

    @unittest.skipUnless(charts.HAVE_MPL, "matplotlib не установлен")
    def test_weight_chart_png(self):
        rows = [{"weight": 72, "ts": "2026-10-01T10:00:00+03:00"},
                {"weight": 71.2, "ts": "2026-10-08T10:00:00+03:00"},
                {"weight": 70.5, "ts": "2026-10-15T10:00:00+03:00"}]
        png = charts.weight_chart(rows, (58.6, 78.9))
        self.assertTrue(png.startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
