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


class TestProgressAndSkillNotes(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_progress.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.today = date.today().isoformat()
        conn = db.get_db(self.db_path)
        try:
            self.staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            self.inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            self.parent_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-PARENT-1'").fetchone()["id"]
            self.learner1_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            self.learner2_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-02'"
            ).fetchone()["id"]
            self.car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
            conn.execute(
                "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, ?, 'morning')",
                (self.inst_id, self.today),
            )
            conn.commit()
            self.lesson_id = rules.book_lesson(
                conn, self.staff_id, self.learner1_id, self.inst_id, self.car1, self.today, "08:00"
            )["lesson"]["id"]
            rules.link_guardian(conn, self.staff_id, self.parent_id, self.learner1_id)
        finally:
            conn.close()
        self.app = create_app(db_path=self.db_path, testing=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _login(self, phone):
        return self.client.post("/login", data={"phone": phone, "password": config.DEMO_PASSWORD})

    def test_req_prog_01_notes_require_completed_and_enforced_privacy(self):
        # Logged out -> 401
        self.assertEqual(self.client.get("/progress").status_code, 401)

        # Instructor cannot add notes before lesson is completed -> 409
        self._login("OPEN-INST-01")
        early = self.client.post(
            f"/lessons/{self.lesson_id}/notes",
            data={"skill_notes": "Good clutch control"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(early.status_code, 409)

        # Mark completed, then add notes -> 200
        comp = self.client.post(f"/lessons/{self.lesson_id}/complete", headers={"Accept": "application/json"})
        self.assertEqual(comp.status_code, 200)
        noted = self.client.post(
            f"/lessons/{self.lesson_id}/notes",
            data={"skill_notes": "Smooth hill start"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(noted.status_code, 200)

        # REQ-PROG-02: Instructor progress view lists taught learner + count + last note
        prog = self.client.get("/progress")
        self.assertEqual(prog.status_code, 200)
        html = prog.get_data(as_text=True)
        self.assertIn("Smooth hill start", html)
        self.assertIn("Learner 01", html)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))
        self.client.post("/logout")

        # Learner 01 sees own note; 403 for Learner 02
        self._login("OPEN-LEARNER-01")
        l1 = self.client.get(f"/learners/{self.learner1_id}/progress")
        self.assertEqual(l1.status_code, 200)
        self.assertIn("Smooth hill start", l1.get_data(as_text=True))
        self.assertEqual(self.client.get(f"/learners/{self.learner2_id}/progress").status_code, 403)
        self.client.post("/logout")

        # Linked parent sees Learner 01's note; 403 for Learner 02
        self._login("OPEN-PARENT-1")
        p1 = self.client.get(f"/learners/{self.learner1_id}/progress")
        self.assertEqual(p1.status_code, 200)
        self.assertIn("Smooth hill start", p1.get_data(as_text=True))
        self.assertEqual(self.client.get(f"/learners/{self.learner2_id}/progress").status_code, 403)


if __name__ == "__main__":
    unittest.main()
