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


class TestInstructorCalendar(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_calendar.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.today = date.today().isoformat()
        conn = db.get_db(self.db_path)
        try:
            self.staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            self.inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            self.inst2_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-02'").fetchone()["id"]
            self.learner_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            self.car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
            conn.execute(
                "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, ?, 'morning')",
                (self.inst_id, self.today),
            )
            conn.commit()
        finally:
            conn.close()
        self.app = create_app(db_path=self.db_path, testing=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _login(self, phone):
        return self.client.post("/login", data={"phone": phone, "password": config.DEMO_PASSWORD})

    def test_req_cal_01_day_and_week_views_and_role_checks(self):
        # Logged out -> 401
        self.assertEqual(self.client.get("/calendar").status_code, 401)

        # Learner/parent -> 403
        self._login("OPEN-LEARNER-01")
        self.assertEqual(self.client.get("/calendar").status_code, 403)
        self.client.post("/logout")

        # Instructor -> 200 day & week views, 15-min grid, no external URLs
        self._login("OPEN-INST-01")
        day_resp = self.client.get(f"/calendar?view=day&date={self.today}")
        self.assertEqual(day_resp.status_code, 200)
        day_html = day_resp.get_data(as_text=True)
        self.assertIn("07:00", day_html)
        self.assertIn("07:15", day_html)
        self.assertIn("12:00–12:15", day_html)
        self.assertIn("Lunch Break", day_html)
        self.assertNotIn("06:00", day_html)
        self.assertIsNone(re.search(r"https?://", day_html, re.IGNORECASE))

        week_resp = self.client.get(f"/calendar?view=week&date={self.today}")
        self.assertEqual(week_resp.status_code, 200)
        week_html = week_resp.get_data(as_text=True)
        self.assertIn(self.today, week_html)
        self.assertIsNone(re.search(r"https?://", week_html, re.IGNORECASE))

    def test_req_cal_02_lunch_block_rules_and_booking_rejection(self):
        conn = db.get_db(self.db_path)
        try:
            # Block extending past 16:30 operating hours -> 409
            bad = rules.add_instructor_block(conn, self.staff_id, self.inst_id, self.today, "16:00", "lunch")
            self.assertFalse(bad["ok"])
            self.assertEqual(bad["status"], 409)

            # Valid 60-min lunch block 11:00-12:00
            good = rules.add_instructor_block(conn, self.staff_id, self.inst_id, self.today, "11:00", "lunch")
            self.assertTrue(good["ok"])
            self.assertEqual(good["block"]["end_time"], "12:00")
            block_id = good["block"]["id"]

            # Booking overlapping 11:00-12:00 -> 409
            clash = rules.book_lesson(conn, self.staff_id, self.learner_id, self.inst_id, self.car1, self.today, "10:30")
            self.assertFalse(clash["ok"])
            self.assertEqual(clash["status"], 409)

            # Remove lunch block -> slot is free again
            rem = rules.remove_instructor_block(conn, self.staff_id, block_id)
            self.assertTrue(rem["ok"])
            free_now = rules.book_lesson(conn, self.staff_id, self.learner_id, self.inst_id, self.car1, self.today, "10:30")
            self.assertTrue(free_now["ok"])
        finally:
            conn.close()

    def test_req_cal_02_instructor_can_manage_only_own_lunch_block_via_route(self):
        self._login("OPEN-INST-01")
        # Adding for another instructor -> 403
        other = self.client.post(
            "/calendar/blocks",
            data={"instructor_id": self.inst2_id, "block_date": self.today, "start_time": "10:00"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(other.status_code, 403)

        # Adding own -> 200
        own = self.client.post(
            "/calendar/blocks",
            data={"instructor_id": self.inst_id, "block_date": self.today, "start_time": "10:00"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(own.status_code, 200)
        block_id = own.get_json()["block"]["id"]

        # Calendar page shows Lunch block
        html = self.client.get(f"/calendar?view=day&date={self.today}").get_data(as_text=True)
        self.assertIn("Lunch", html)

        # Delete own -> 200
        dele = self.client.post(f"/calendar/blocks/{block_id}/delete", headers={"Accept": "application/json"})
        self.assertEqual(dele.status_code, 200)


if __name__ == "__main__":
    unittest.main()
