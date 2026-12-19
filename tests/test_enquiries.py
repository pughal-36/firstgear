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


class TestEnquiriesAndTrials(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_enquiries.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.future_date = (date.today() + timedelta(days=2)).isoformat()
        conn = db.get_db(self.db_path)
        try:
            self.car_course_id = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
            self.inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            self.car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
            conn.execute(
                "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, ?, 'morning')",
                (self.inst_id, self.future_date),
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

    def test_req_enq_01_list_add_status_and_role_checks(self):
        # Logged out -> 401
        self.assertEqual(self.client.get("/enquiries").status_code, 401)

        # Learner -> 403
        self._login("OPEN-LEARNER-01")
        self.assertEqual(self.client.get("/enquiries").status_code, 403)
        self.client.post("/logout")

        # Office staff -> 200
        self._login("OPEN-STAFF-1")
        page = self.client.get("/enquiries")
        self.assertEqual(page.status_code, 200)
        self.assertIsNone(re.search(r"https?://", page.get_data(as_text=True), re.IGNORECASE))

        # Add enquiry
        create = self.client.post(
            "/enquiries",
            data={
                "name": "Prospect A (OPEN)",
                "phone": "OPEN-ENQ-01",
                "source": "WhatsApp",
                "interest": "Car Learner",
            },
            headers={"Accept": "application/json"},
        )
        self.assertEqual(create.status_code, 200)
        enq_id = create.get_json()["enquiry"]["id"]
        self.assertEqual(create.get_json()["enquiry"]["status"], "new")

        # Update status
        upd = self.client.post(
            f"/enquiries/{enq_id}/status",
            data={"status": "lost"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.get_json()["enquiry"]["status"], "lost")

        # Invalid status -> 409
        bad = self.client.post(
            f"/enquiries/{enq_id}/status",
            data={"status": "unknown"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(bad.status_code, 409)

    def test_req_enq_02_trial_booking_uses_trial_type_and_overlap_rules(self):
        self._login("OPEN-STAFF-1")
        enq_resp = self.client.post(
            "/enquiries",
            data={
                "name": "Trial Prospect (OPEN)",
                "phone": "OPEN-ENQ-TRIAL-1",
                "source": "walk-in",
                "interest": "Car Learner",
            },
            headers={"Accept": "application/json"},
        )
        enq_id = enq_resp.get_json()["enquiry"]["id"]

        # Book trial at 09:00
        t1 = self.client.post(
            f"/enquiries/{enq_id}/trial",
            data={
                "course_id": self.car_course_id,
                "instructor_id": self.inst_id,
                "vehicle_id": self.car1,
                "lesson_date": self.future_date,
                "start_time": "09:00",
            },
            headers={"Accept": "application/json"},
        )
        self.assertEqual(t1.status_code, 200)
        lesson = t1.get_json()["lesson"]
        self.assertEqual(lesson["lesson_type"], "trial")

        # Verify enquiry moved to 'trial booked'
        conn = db.get_db(self.db_path)
        try:
            enq = conn.execute("SELECT status, learner_id FROM enquiries WHERE id = ?", (enq_id,)).fetchone()
            self.assertEqual(enq["status"], "trial booked")
            self.assertIsNotNone(enq["learner_id"])
        finally:
            conn.close()

        # Overlapping trial at 09:15 -> 409
        enq2_resp = self.client.post(
            "/enquiries",
            data={
                "name": "Trial Prospect 2 (OPEN)",
                "phone": "OPEN-ENQ-TRIAL-2",
                "source": "call",
                "interest": "Car Learner",
            },
            headers={"Accept": "application/json"},
        )
        enq2_id = enq2_resp.get_json()["enquiry"]["id"]
        t2 = self.client.post(
            f"/enquiries/{enq2_id}/trial",
            data={
                "course_id": self.car_course_id,
                "instructor_id": self.inst_id,
                "vehicle_id": self.car1,
                "lesson_date": self.future_date,
                "start_time": "09:15",
            },
            headers={"Accept": "application/json"},
        )
        self.assertEqual(t2.status_code, 409)


if __name__ == "__main__":
    unittest.main()
