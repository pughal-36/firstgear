import re
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


class TestBookingScreens(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_booking_ui.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.future_date = (date.today() + timedelta(days=2)).isoformat()
        conn = db.get_db(self.db_path)
        try:
            self.staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            self.car_course_id = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
            self.inst_f = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            self.inst_m = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-05'").fetchone()["id"]
            self.learner1_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            self.learner2_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-02'"
            ).fetchone()["id"]
            self.car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
            self.car2 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 02'").fetchone()["id"]
            conn.execute(
                "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, ?, 'morning')",
                (self.inst_f, self.future_date),
            )
            conn.execute(
                "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, ?, 'morning')",
                (self.inst_m, self.future_date),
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

    def test_req_book_06_free_slot_finder_respects_gender_and_lunch_block(self):
        conn = db.get_db(self.db_path)
        try:
            # Block female instructor 09:00-10:00
            rules.add_instructor_block(conn, self.staff_id, self.inst_f, self.future_date, "09:00", "lunch")
            slots_f = rules.find_free_slots(conn, self.future_date, self.car_course_id, female_only=True, limit=200)
            self.assertTrue(len(slots_f) > 0)
            inst_f_slots = [s for s in slots_f if s["instructor_id"] == self.inst_f]
            self.assertTrue(len(inst_f_slots) > 0)
            for s in slots_f:
                self.assertEqual(s["instructor_gender"], "female")
                if s["instructor_id"] == self.inst_f:
                    self.assertFalse(rules.slots_overlap(s["start_time"], s["end_time"], "09:00", "10:00"))
        finally:
            conn.close()

        # Route checks
        self.assertEqual(self.client.get("/bookings").status_code, 401)
        self._login("OPEN-LEARNER-01")
        self.assertEqual(self.client.get("/bookings").status_code, 403)
        self.client.post("/logout")

        self._login("OPEN-STAFF-1")
        resp = self.client.get(
            f"/bookings?date={self.future_date}&course_id={self.car_course_id}&female_only=1"
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Free Slots", html)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))

    def test_req_book_05_learner_book_move_cancel_own_and_403_for_other(self):
        # Logged out -> 401
        self.assertEqual(self.client.get("/my/lessons").status_code, 401)

        # Instructor -> 403
        self._login("OPEN-INST-01")
        self.assertEqual(self.client.get("/my/lessons").status_code, 403)
        self.client.post("/logout")

        # Learner 01 -> 200, books own lesson
        self._login("OPEN-LEARNER-01")
        page = self.client.get(f"/my/lessons?date={self.future_date}")
        self.assertEqual(page.status_code, 200)
        self.assertIsNone(re.search(r"https?://", page.get_data(as_text=True), re.IGNORECASE))

        # Cannot book for Learner 02 -> 403
        forbidden = self.client.post(
            "/lessons",
            json={
                "learner_id": self.learner2_id,
                "instructor_id": self.inst_f,
                "vehicle_id": self.car1,
                "lesson_date": self.future_date,
                "start_time": "08:00",
            },
        )
        self.assertEqual(forbidden.status_code, 403)

        # Book own lesson at 08:00
        booked = self.client.post(
            "/my/lessons/book",
            data={
                "instructor_id": self.inst_f,
                "vehicle_id": self.car1,
                "lesson_date": self.future_date,
                "start_time": "08:00",
                "lesson_type": "driving",
            },
            headers={"Accept": "application/json"},
        )
        self.assertEqual(booked.status_code, 200)
        lesson_id = booked.get_json()["lesson"]["id"]

        # Move own lesson to 10:00
        moved = self.client.post(
            f"/lessons/{lesson_id}/move",
            data={
                "new_date": self.future_date,
                "new_start_time": "10:00",
            },
            headers={"Accept": "application/json"},
        )
        self.assertEqual(moved.status_code, 200)
        self.assertEqual(moved.get_json()["lesson"]["start_time"], "10:00")

        # Learner 02 cannot move or cancel Learner 01's lesson -> 403
        self.client.post("/logout")
        self._login("OPEN-LEARNER-02")
        self.assertEqual(
            self.client.post(
                f"/lessons/{lesson_id}/move",
                data={"new_date": self.future_date, "new_start_time": "11:00"},
                headers={"Accept": "application/json"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/lessons/{lesson_id}/cancel",
                headers={"Accept": "application/json"},
            ).status_code,
            403,
        )


if __name__ == "__main__":
    unittest.main()
