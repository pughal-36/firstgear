import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


class TestSkillRatings(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_ratings.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.today = date.today().isoformat()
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
                (self.inst_id, self.today),
            )
            conn.commit()
            res = rules.book_lesson(conn, self.staff_id, self.learner_id, self.inst_id, self.car1, self.today, "08:00")
            self.lesson_id = res["lesson"]["id"]
            rules.complete_lesson(conn, self.inst_id, self.lesson_id)
        finally:
            conn.close()
        self.app = create_app(db_path=self.db_path, testing=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_prog_03_save_and_view_1_to_5_skill_ratings(self):
        self.client.post("/login", data={"phone": "OPEN-INST-01", "password": config.DEMO_PASSWORD})

        # Out-of-range rating -> 409
        bad = self.client.post(
            f"/lessons/{self.lesson_id}/notes",
            json={"skill_notes": "Test", "ratings": {"steering": 6}},
        )
        self.assertEqual(bad.status_code, 409)

        # Valid ratings for all 5 skills + free-text note
        good = self.client.post(
            f"/lessons/{self.lesson_id}/notes",
            json={
                "skill_notes": "Solid clutch control",
                "ratings": {
                    "steering": 4,
                    "reverse parking": 3,
                    "hill start": 5,
                    "clutch": 4,
                    "brake": 5,
                },
            },
        )
        self.assertEqual(good.status_code, 200)

        # Verify DB rows
        conn = db.get_db(self.db_path)
        try:
            rows = {
                r["skill"]: r["rating"]
                for r in conn.execute(
                    "SELECT skill, rating FROM lesson_ratings WHERE lesson_id = ?", (self.lesson_id,)
                ).fetchall()
            }
            self.assertEqual(rows["steering"], 4)
            self.assertEqual(rows["reverse parking"], 3)
            self.assertEqual(rows["hill start"], 5)
            self.assertEqual(rows["clutch"], 4)
            self.assertEqual(rows["brake"], 5)
        finally:
            conn.close()

        # Learner sees ratings and notes on /progress
        self.client.post("/logout")
        self.client.post("/login", data={"phone": "OPEN-LEARNER-01", "password": config.DEMO_PASSWORD})
        prog = self.client.get("/progress")
        self.assertEqual(prog.status_code, 200)
        html = prog.get_data(as_text=True)
        self.assertIn("Solid clutch control", html)
        self.assertIn("hill start: 5/5", html)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))


if __name__ == "__main__":
    unittest.main()
