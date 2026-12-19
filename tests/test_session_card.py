import re
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


class TestInstructorSessionCard(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_sess.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.demo_date = "2026-12-19"
        conn = db.get_db(self.db_path)
        try:
            self.staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            self.inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            self.learner_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            self.car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
            conn.execute(
                "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, ?, 'morning')",
                (self.inst_id, self.demo_date),
            )
            conn.commit()
            rules.book_lesson(conn, self.staff_id, self.learner_id, self.inst_id, self.car1, self.demo_date, "08:00")
            rules.book_lesson(conn, self.staff_id, self.learner_id, self.inst_id, self.car1, self.demo_date, "09:00")
        finally:
            conn.close()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_sess_01_active_and_next_lesson_with_fixed_ist_clock(self):
        # 02:45 UTC = 08:15 IST -> inside 08:00-08:45 lesson; next is 09:00-09:45
        fixed_during = lambda: datetime(2026, 12, 19, 2, 45, 0, tzinfo=timezone.utc)
        app = create_app(db_path=self.db_path, testing=True, clock=fixed_during)
        client = app.test_client()
        client.post("/login", data={"phone": "OPEN-INST-01", "password": config.DEMO_PASSWORD})
        resp = client.get("/dashboard")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Current Session", html)
        self.assertIn("08:00", html)
        self.assertIn("09:00", html)
        self.assertNotIn("No lesson now.", html)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))

    def test_req_sess_01_no_lesson_now_shows_message_and_next_lesson(self):
        # 01:30 UTC = 07:00 IST -> before 08:00 lesson
        fixed_before = lambda: datetime(2026, 12, 19, 1, 30, 0, tzinfo=timezone.utc)
        app = create_app(db_path=self.db_path, testing=True, clock=fixed_before)
        client = app.test_client()
        client.post("/login", data={"phone": "OPEN-INST-01", "password": config.DEMO_PASSWORD})
        resp = client.get("/dashboard")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("No lesson now.", html)
        self.assertIn("08:00", html)


if __name__ == "__main__":
    unittest.main()
