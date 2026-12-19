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


class TestTimelineAndAssessments(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_timeline.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.today = date.today().isoformat()
        conn = db.get_db(self.db_path)
        try:
            self.staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            self.inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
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
            res = rules.book_lesson(conn, self.staff_id, self.learner1_id, self.inst_id, self.car1, self.today, "08:00")
            self.lesson_id = res["lesson"]["id"]
            rules.complete_lesson(conn, self.inst_id, self.lesson_id)
        finally:
            conn.close()
        self.app = create_app(db_path=self.db_path, testing=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _login(self, phone):
        return self.client.post("/login", data={"phone": phone, "password": config.DEMO_PASSWORD})

    def test_req_les_01_timeline_marks_current_lesson_for_learner_and_instructor(self):
        self.assertEqual(self.client.get("/timeline").status_code, 401)

        # Learner login redirects to /timeline (D-36)
        login_resp = self._login("OPEN-LEARNER-01")
        self.assertEqual(login_resp.status_code, 302)
        self.assertIn("/timeline", login_resp.location)

        tl = self.client.get("/timeline")
        self.assertEqual(tl.status_code, 200)
        html = tl.get_data(as_text=True)
        self.assertIn("Controls, mirrors, seating", html)
        self.assertIn("Clutch and gear basics (S)", html)  # 1 completed -> lesson 2 is Current!
        self.assertIn("Current", html)
        self.assertIn("draft", html.lower())
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))

        # Cannot view another learner's timeline -> 403
        self.assertEqual(self.client.get(f"/learners/{self.learner2_id}/timeline").status_code, 403)
        self.client.post("/logout")

        # Instructor can view learner timeline -> 200
        self._login("OPEN-INST-01")
        self.assertEqual(self.client.get(f"/learners/{self.learner1_id}/timeline").status_code, 200)

    def test_req_les_02_assessment_request_and_office_close(self):
        self.assertEqual(self.client.get("/assessments").status_code, 401)

        # Learner requests assessment
        self._login("OPEN-LEARNER-01")
        self.assertEqual(self.client.get("/assessments").status_code, 403)
        req_resp = self.client.post(
            "/assessments",
            data={"lesson_id": self.lesson_id, "note": "Please review my clutch control"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(req_resp.status_code, 200)
        req_id = req_resp.get_json()["assessment"]["id"]
        self.assertEqual(req_resp.get_json()["assessment"]["status"], "open")
        self.client.post("/logout")

        # Instructor cannot open or close office queue -> 403
        self._login("OPEN-INST-01")
        self.assertEqual(self.client.get("/assessments").status_code, 403)
        self.assertEqual(self.client.post(f"/assessments/{req_id}/close", data={"office_note": "Nope"}).status_code, 403)
        self.client.post("/logout")

        # Office sees and closes request
        self._login("OPEN-STAFF-1")
        queue = self.client.get("/assessments")
        self.assertEqual(queue.status_code, 200)
        q_html = queue.get_data(as_text=True)
        self.assertIn("Please review my clutch control", q_html)
        self.assertIsNone(re.search(r"https?://", q_html, re.IGNORECASE))

        close_resp = self.client.post(
            f"/assessments/{req_id}/close",
            data={"office_note": "Reviewed — ready for next lesson"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(close_resp.status_code, 200)
        self.assertEqual(close_resp.get_json()["assessment"]["status"], "closed")

        conn = db.get_db(self.db_path)
        try:
            logs = conn.execute(
                "SELECT COUNT(*) FROM activity_logs WHERE action IN ('request_assessment', 'close_assessment')"
            ).fetchone()[0]
            self.assertEqual(logs, 2)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
