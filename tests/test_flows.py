"""Сценарные тесты: бот целиком, пользователь пишет и нажимает кнопки."""
import os
import sys
import time
import unittest
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from harness import Harness, buttons, texts  # noqa: E402

from sportbot.scheduler import Scheduler  # noqa: E402


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.h = Harness()

    def tearDown(self):
        errors = [r.getMessage() for r in self.h.errors.records]
        self.h.close()
        self.assertEqual(errors, [], "в логах есть ошибки")

    # ---------- старт и профиль ----------
    def test_start_and_greeting_without_profile(self):
        out = self.h.start()
        self.assertIn("спортивный помощник", out[0]["text"])
        self.assertIn("prof:all", out[0]["buttons"])
        out = self.h.msg("привет")
        self.assertIn("не заполнил профиль", texts(out))

    def test_profile_wizard(self):
        h = self.h
        out = h.press("prof:all")
        self.assertIn("шаг 1 из 7", texts(out))
        h.msg("Дима")
        h.press("prof:set:gender:m")
        out = h.msg("абв")  # неверный возраст
        self.assertIn("числом", texts(out))
        h.msg("20")
        h.msg("178")
        h.msg("70,5")
        h.press("prof:set:activity:mid")
        out = h.press("prof:set:goal:lose")
        t = texts(out)
        self.assertIn("Профиль сохранен", t)
        self.assertIn("Вес: 70.5 кг", t)
        u = h.db.user(1)
        self.assertEqual((u["gender"], u["age"], u["height"], u["weight"], u["goal"]), ("m", 20, 178, 70.5, "lose"))
        self.assertEqual(len(h.db.weights(1)), 1)  # вес из профиля попал в историю
        self.assertIsNone(h.db.get_state(1)[0])
        out = h.msg("привет")
        self.assertIn("Привет, Дима!", texts(out))

    def test_edit_single_field_and_cancel(self):
        h = self.h
        h.fill_profile()
        h.press("prof:edit:height")
        out = h.msg("181")
        self.assertIn("Рост: 181 см", texts(out))
        h.press("prof:edit:age")
        out = h.press("prof:cancel")
        self.assertIn("отменено", texts(out))
        self.assertEqual(h.db.user(1)["age"], 20)

    def test_navigation_interrupts_input(self):
        h = self.h
        h.press("weight:input")
        h.press("sched")  # ушёл в другой раздел
        out = h.msg("72")
        self.assertNotIn("Записал 72", texts(out))  # «72» уже не считается вводом веса

    # ---------- тренировки ----------
    def test_training_requires_goal(self):
        out = self.h.msg("хочу план тренировок")
        self.assertIn("сначала зайди в профиль", texts(out))

    def test_training_program_and_log(self):
        h = self.h
        h.fill_profile(goal="gain", activity="low")
        out = h.press("train:prog")
        self.assertIn("набрать массу", texts(out).lower())
        self.assertIn("начальный", texts(out))
        out = h.press("train:day")
        self.assertIn("Тренировка дня", texts(out))
        h.press("train:log")
        h.press("train:kind:cardio")
        out = h.press("train:min:cardio:30")
        self.assertIn("≈280 ккал", texts(out))  # MET 8 × 70 кг × 0.5 ч
        h.press("train:kind:strength")
        out = h.msg("45")
        self.assertIn("45 мин", texts(out))
        out = h.press("train:stats")
        t = texts(out)
        self.assertIn("За 7 дней: 2", t)
        self.assertIn("Серия: 1 день", t)
        self.assertIn("image", out[-1]["attachments"])  # график

    # ---------- питание и калькуляторы ----------
    def test_nutrition_original_formula(self):
        """Неполный профиль → формула из Android-приложения: вес × 33 − 400."""
        h = self.h
        h.press("prof:edit:weight")
        h.msg("70.5")
        h.press("prof:edit:goal")
        h.press("prof:set:goal:lose")
        h.press("prof:edit:name")
        h.msg("Дима")
        out = h.msg("что по питанию?")
        t = texts(out)
        self.assertIn("Норма: ~2326 ккал", t)
        self.assertIn("**1926 ккал**", t)

    def test_nutrition_mifflin(self):
        h = self.h
        h.fill_profile()
        out = h.press("food:norm")
        t = texts(out)
        self.assertIn("Миффлин", t)
        target = round(round(1718 * 1.55) * 0.85)
        self.assertIn(f"**{target} ккал**", t)
        self.assertIn("Белки: 140 г", t)

    def test_calculators(self):
        h = self.h
        out = h.press("calc:bmi")
        self.assertIn("заполни в профиле", texts(out))
        h.fill_profile()
        self.assertIn("22.1", texts(h.press("calc:bmi")))
        self.assertIn("194", texts(h.press("calc:pulse")))
        self.assertIn("2.6 л", texts(h.press("calc:water")))

    # ---------- трекеры ----------
    def test_water_tracker(self):
        h = self.h
        h.fill_profile()
        h.press("water:add:250")
        out = h.msg("выпил 500")
        self.assertIn("Выпито: 750 мл из 2600 мл", texts(out))
        h.press("water:custom")
        out = h.msg("5000")
        self.assertIn("от 10 до 3000", texts(out))
        out = h.press("water:reset")
        self.assertIn("Выпито: 0 мл", texts(out))

    def test_weight_tracker_and_chart(self):
        h = self.h
        h.fill_profile(weight="72")
        out = h.msg("вес 71.4")
        self.assertIn("-0.6 кг", texts(out))
        self.assertIn("Движешься к цели", texts(out))
        out = h.press("weight:chart")
        self.assertIn("image", out[-1]["attachments"])
        out = h.msg("вес 500")
        self.assertIn("от 30 до 300", texts(out))

    # ---------- события ----------
    def test_events_registration(self):
        h = self.h
        out = h.press("ev")
        t = texts(out)
        self.assertIn("Турнир по волейболу", t)
        self.assertIn("Шахматный турнир", t)
        ev_id = h.db.events()[0]["id"]
        out = h.press(f"ev:open:{ev_id}")
        self.assertIn("Правила", texts(out))
        self.assertIn("image", out[-1]["attachments"])  # фото из приложения
        self.assertIn(f"ev:reg:{ev_id}", buttons(out))
        out = h.press(f"ev:reg:{ev_id}")
        self.assertIn("Ты записан", texts(out))
        self.assertIn(f"ev:unreg:{ev_id}", buttons(out))
        self.assertIn("Турнир по волейболу", texts(h.press("ev:my")))
        h.press(f"ev:unreg:{ev_id}")
        self.assertIn("никуда не записан", texts(h.press("ev:my")))
        # картинка загружается в MAX один раз
        h.press(f"ev:open:{ev_id}")
        self.assertEqual(sum(1 for u in h.api.uploads if u[1] == "volleyball.jpg"), 1)

    def test_event_capacity(self):
        h = self.h
        eid = h.db.add_event(title="Мини-турнир", capacity=1)
        h.press(f"ev:reg:{eid}", uid=1)
        out = h.press(f"ev:reg:{eid}", uid=2, name="Петя")
        self.assertIn("Мест больше нет", texts(out))
        self.assertEqual(h.db.event(eid)["registered"], 1)

    def test_schedule(self):
        out = self.h.press("sched")
        t = texts(out)
        for line in ("ПН: 10:00 — Волейбол", "ВТ: 14:00 — Футзал", "СР: 12:00 — Шахматы", "ПТ: 16:00 — Бег"):
            self.assertIn(line, t)
        self.assertIn("Сегодня", texts(self.h.press("sched:today")))

    # ---------- викторина ----------
    def test_quiz_full_game(self):
        h = self.h
        out = h.press("quiz:start")
        for _ in range(5):
            payloads = [b for b in buttons(out) if b.startswith("quiz:a:")]
            self.assertEqual(len(payloads), 4)
            out = h.press(payloads[0])
        self.assertIn("Результат:", texts(out))
        self.assertEqual(h.db.scalar("SELECT COUNT(*) FROM quiz_results"), 1)
        # повторное нажатие старого варианта ничего не ломает
        out = h.press("quiz:a:0:1")
        self.assertIn("позади", texts(out))
        self.assertIn("Дима", texts(h.press("quiz:top")))

    # ---------- напоминания ----------
    def test_workout_reminder(self):
        h = self.h
        h.press("rem:set:19-30")
        u = h.db.user(1)
        self.assertEqual((u["remind_time"], u["remind_workout"]), ("19:30", 1))
        sched = Scheduler(h.app)
        now = h.db.now().replace(hour=19, minute=31, second=0)
        n = len(h.api.out)
        sched.tick(now)
        self.assertIn("время тренировки", h.api.out[-1]["text"])
        sched.tick(now + timedelta(minutes=1))
        self.assertEqual(len(h.api.out), n + 1, "второй раз в тот же день не напоминаем")

    def test_no_reminder_if_trained(self):
        h = self.h
        h.press("rem:set:08-00")
        h.press("train:min:walk:30")
        n = len(h.api.out)
        Scheduler(h.app).tick(h.db.now().replace(hour=8, minute=0, second=5))
        self.assertEqual(len(h.api.out), n)

    def test_event_reminder(self):
        h = self.h
        start = (h.db.now() + timedelta(hours=5)).isoformat()
        eid = h.db.add_event(title="Кросс", starts_at=start, place="Стадион")
        h.press(f"ev:reg:{eid}")
        sched = Scheduler(h.app)
        sched.tick()
        self.assertIn("Напоминание: **Кросс**", h.api.out[-1]["text"])
        n = len(h.api.out)
        sched.tick()
        self.assertEqual(len(h.api.out), n)

    # ---------- обратная связь и админка ----------
    def test_feedback_reaches_admin(self):
        h = self.h
        h.msg("/admin secret", uid=50, name="Админ")
        h.press("fb", uid=1)
        out = h.msg("Добавьте баскетбол", uid=1)
        self.assertIn("Спасибо", texts(out))
        self.assertTrue(any(o["to"] == {"user_id": 50} and "баскетбол" in o["text"] for o in h.api.out))
        self.assertIn("Добавьте баскетбол", texts(h.press("adm:fb", uid=50)))

    def test_admin_access(self):
        h = self.h
        self.assertIn("только для администраторов", texts(h.press("adm:stats")))
        self.assertIn("Неверный пароль", texts(h.msg("/admin wrong")))
        self.assertNotIn("adm", buttons(h.press("menu")))
        self.assertIn("администратор", texts(h.msg("/admin secret")))
        self.assertIn("adm", buttons(h.press("menu")))
        self.assertIn("Пользователей: 1", texts(h.press("adm:stats")))

    def test_admin_ids_from_config(self):
        h2 = Harness(admin_ids=[77])
        try:
            self.assertIn("Админ-панель", texts(h2.msg("/admin", uid=77)))
        finally:
            h2.close()

    def test_admin_add_event_with_photo(self):
        h = self.h
        h.msg("/admin secret", uid=50, name="Админ")
        h.fill_profile(uid=2, name="Петя")  # будущий получатель анонса
        h.press("adm:evadd", uid=50)
        for answer in ("Кубок ИИТ по футзалу", "Командный турнир", "25.11.2030 15:00", "Спортзал",
                       "-", "Сидорова Анна", "12"):
            h.msg(answer, uid=50)
        out = h.msg("", uid=50, attachments=[{"type": "image", "payload": {"token": "PHOTO", "url": "u"}}])
        self.assertIn("Событие добавлено", texts(out))
        e = [e for e in h.db.events() if e["title"] == "Кубок ИИТ по футзалу"][0]
        self.assertEqual(e["capacity"], 12)
        self.assertTrue(e["starts_at"].startswith("2030-11-25T15:00"))
        self.assertIn("PHOTO", e["image_payload"])
        self.assertIn("25.11.2030 в 15:00", texts(out))
        h.press(f"adm:evann:{e['id']}", uid=50)
        time.sleep(0.5)
        self.assertTrue(any(o["to"] == {"user_id": 2} and "Новое событие" in o["text"] for o in h.api.out))
        # участники и CSV
        h.press(f"ev:reg:{e['id']}", uid=2)
        self.assertIn("Петя", texts(h.press(f"adm:part:{e['id']}", uid=50)))
        out = h.press(f"adm:partcsv:{e['id']}", uid=50)
        self.assertIn("file", out[-1]["attachments"])
        csv_data = h.api.uploads[-1][2].decode("utf-8-sig")
        self.assertIn("Петя", csv_data)
        self.assertIn(";", csv_data)
        # удаление
        h.press(f"adm:evdel:{e['id']}", uid=50)
        h.press(f"adm:evdelok:{e['id']}", uid=50)
        self.assertNotIn("Кубок ИИТ", texts(h.press("ev", uid=2)))

    def test_admin_broadcast(self):
        h = self.h
        for uid in (2, 3):
            h.msg("привет", uid=uid)
        h.msg("/admin secret", uid=50)
        h.press("adm:bc", uid=50)
        out = h.msg("Завтра забег!", uid=50)
        self.assertIn("Предпросмотр", texts(out))
        h.press("adm:bcgo", uid=50)
        for _ in range(30):
            if any("Рассылка завершена" in o["text"] for o in h.api.out):
                break
            time.sleep(0.1)
        got = {o["to"]["user_id"] for o in h.api.out if o["to"] and "user_id" in o["to"] and "Завтра забег" in o["text"]}
        self.assertEqual(got, {2, 3, 50})
        self.assertIn("доставлено 3 из 3", h.api.out[-1]["text"])

    def test_admin_schedule_edit(self):
        h = self.h
        h.msg("/admin secret", uid=50)
        h.press("adm:schadd", uid=50)
        out = h.msg("неправильно", uid=50)
        self.assertIn("Формат", texts(out))
        out = h.msg("ЧТ 18:00 Баскетбол | Спортзал", uid=50)
        self.assertIn("ЧТ 18:00 — Баскетбол", texts(out))
        self.assertIn("ЧТ: 18:00 — Баскетбол (Спортзал)", texts(h.press("sched")))
        item = [i for i in h.db.schedule() if i["title"] == "Баскетбол"][0]
        h.press(f"adm:schdel:{item['id']}", uid=50)
        self.assertNotIn("Баскетбол", texts(h.press("sched")))

    def test_users_csv(self):
        h = self.h
        h.fill_profile()
        h.msg("/admin secret", uid=50)
        out = h.press("adm:users", uid=50)
        self.assertIn("file", out[-1]["attachments"])
        self.assertIn("Дима", h.api.uploads[-1][2].decode("utf-8-sig"))

    # ---------- прочее ----------
    def test_unknown_and_sticker(self):
        h = self.h
        self.assertIn("не знаю ответ", texts(h.msg("кто ты")))
        self.assertIn("только текст", texts(h.msg("", attachments=[{"type": "sticker", "payload": {}}])))

    def test_stale_button(self):
        self.assertIn("устарела", texts(self.h.press("oldbutton")))

    def test_every_callback_answered(self):
        """На каждое нажатие бот отвечает (редактированием или уведомлением)."""
        h = self.h
        for p in ("menu", "train", "food", "ev", "quiz", "rem", "prof", "calc", "water", "weight"):
            out = h.press(p)
            self.assertTrue(any(o["kind"] in ("edit", "notify") for o in out), p)

    def test_webhook_removed_on_start(self):
        h2 = Harness()
        try:
            h2.api.subscriptions = ["https://old/hook"]
            h2.app.prepare()
            self.assertEqual(h2.api.subscriptions, [])
        finally:
            h2.close()

    def test_migration_from_v1(self):
        import json
        from pathlib import Path
        h2 = Harness()
        try:
            old = Path(h2.app.cfg.data_dir) / "state.json"
            old.write_text(json.dumps({"profiles": {"5": {"name": "Аня", "age": "19", "weight": "55",
                                                          "height": "165", "goal": "Похудеть"}},
                                       "marker": 42}), encoding="utf-8")
            h2.app.prepare()
            u = h2.db.user(5)
            self.assertEqual((u["name"], u["age"], u["weight"], u["goal"]), ("Аня", 19, 55.0, "lose"))
            self.assertEqual(h2.db.get_kv("marker"), "42")
            self.assertFalse(old.exists())
        finally:
            h2.close()


if __name__ == "__main__":
    unittest.main()
