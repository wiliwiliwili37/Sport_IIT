"""Обход всех кнопок бота: каждая должна вести в существующий раздел и давать ответ без ошибок."""
import os
import sys
import unittest
from collections import deque

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from harness import Harness  # noqa: E402

from sportbot.router import router  # noqa: E402

# Необратимые действия обходчик не нажимает — они проверены в test_flows
SKIP = ("adm:evdelok:", "adm:bcgo", "adm:evann:", "adm:schdel:")


def crawl(h, uid, start=("menu",), limit=600):
    seen, queue, pressed = set(start), deque(start), 0
    while queue and pressed < limit:
        payload = queue.popleft()
        out = h.press(payload, uid=uid)
        pressed += 1
        assert out, f"нет ответа на кнопку {payload}"
        assert not any("устарела" in o["text"] for o in out), f"кнопка {payload} ведёт в никуда"
        for o in out:
            for b in o["buttons"]:
                assert b.split(":")[0] in router.callbacks, f"{payload} → неизвестный раздел {b}"
                if b not in seen and not b.startswith(SKIP):
                    seen.add(b)
                    queue.append(b)
    return seen, pressed


class CrawlTest(unittest.TestCase):
    def check(self, h):
        errors = [r.getMessage() for r in h.errors.records]
        self.assertEqual(errors, [], "ошибки в логах")

    def test_new_user(self):
        h = Harness()
        try:
            h.start(uid=1)
            seen, pressed = crawl(h, 1)
            self.assertGreater(pressed, 40)
            self.check(h)
        finally:
            h.close()

    def test_admin_with_full_profile_and_data(self):
        h = Harness()
        try:
            h.msg("/admin secret", uid=1)
            h.fill_profile(uid=1)
            h.msg("вес 69.5", uid=1)
            h.press("train:min:cardio:30", uid=1)
            h.press(f"ev:reg:{h.db.events()[0]['id']}", uid=1)
            h.press("fb", uid=1)
            h.msg("Тестовый отзыв", uid=1)
            seen, pressed = crawl(h, 1)
            self.assertGreater(pressed, 80)
            for must in ("adm:stats", "adm:users", "weight:chart", "train:stats", "quiz:top", "calc:pulse"):
                self.assertIn(must, seen)
            self.check(h)
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main()
