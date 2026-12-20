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


class TestRemindersFleetAndRtoUI(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_rem_fleet.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.today = date.today()
        self.today_str = self.today.isoformat()
        self.tomorrow_str = (self.today + timedelta(days=1)).isoformat()
        self.in_10_days = (self.today + timedelta(days=10)).isoformat()
        self.in_30_days = (self.today + timedelta(days=30)).isoformat()
        # ll_issue_date so expiry (+180d) is in 10 days
        self.ll_expiring_issue = (self.today - timedelta(days=170)).isoformat()

        conn = db.get_db(self.db_path)
        try:
            self.staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            self.inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            self.parent_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-PARENT-1'").fetchone()["id"]
            self.learner1_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            self.car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
            self.car2 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 02'").fetchone()["id"]
            conn.execute(
                "UPDATE vehicles SET insurance_expiry = ?, next_service_date = ? WHERE id = ?",
                (self.in_10_days, self.in_30_days, self.car1),
            )
            conn.execute(
                "UPDATE vehicles SET insurance_expiry = ?, next_service_date = ? WHERE id = ?",
                (self.in_30_days, self.in_30_days, self.car2),
            )
            conn.execute(
                "UPDATE learners SET stage = 'll_issued', ll_number = 'OPEN-LL-01', ll_issue_date = ? WHERE id = ?",
                (self.ll_expiring_issue, self.learner1_id),
            )
            conn.commit()
            rules.book_lesson(
                conn, self.staff_id, self.learner1_id, self.inst_id, self.car1, self.tomorrow_str, "08:00"
            )
            rules.link_guardian(conn, self.staff_id, self.parent_id, self.learner1_id)
        finally:
            conn.close()

        self.app = create_app(db_path=self.db_path, testing=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _login(self, phone):
        return self.client.post("/login", data={"phone": phone, "password": config.DEMO_PASSWORD})

    def test_req_veh_01_vehicle_papers_flag_within_14_days(self):
        self.assertEqual(self.client.get("/vehicles").status_code, 401)
        self._login("OPEN-LEARNER-01")
        self.assertEqual(self.client.get("/vehicles").status_code, 403)
        self.client.post("/logout")

        self._login("OPEN-STAFF-1")
        resp = self.client.get("/vehicles")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Car 01", html)
        self.assertIn("Due Soon", html)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))

        # Maintenance button via form POST works atomically and keeps page 200
        bd = self.client.post(
            f"/vehicles/{self.car1}/breakdown",
            data={"incident_date": self.tomorrow_str, "incident_time": "08:00", "notes": "Flat tyre"},
            follow_redirects=True,
        )
        self.assertEqual(bd.status_code, 200)
        self.assertIn("maintenance", bd.get_data(as_text=True).lower())

    def test_req_rem_01_reminders_window_shows_lessons_licence_and_vehicle_alerts(self):
        self.assertEqual(self.client.get("/reminders").status_code, 401)
        self._login("OPEN-INST-01")
        self.assertEqual(self.client.get("/reminders").status_code, 403)
        self.client.post("/logout")

        self._login("OPEN-STAFF-1")
        resp = self.client.get(f"/reminders?today={self.today_str}")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn(self.tomorrow_str, html)  # lesson tomorrow
        self.assertIn("OPEN-LL-01", html)  # licence expiry within 14 days
        self.assertIn("Car 01", html)  # insurance within 14 days
        self.assertNotIn("Car 02</td>", html)  # Car 02 is 30 days away
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))

    def test_req_rto_screens_and_req_ui_02_all_pages_offline(self):
        self.assertEqual(self.client.get("/rto").status_code, 401)
        self.assertEqual(self.client.get("/my/rto").status_code, 401)

        self._login("OPEN-STAFF-1")
        rto = self.client.get("/rto")
        self.assertEqual(rto.status_code, 200)
        self.assertIsNone(re.search(r"https?://", rto.get_data(as_text=True), re.IGNORECASE))
        self.client.post("/logout")

        self._login("OPEN-LEARNER-01")
        my_rto = self.client.get("/my/rto")
        self.assertEqual(my_rto.status_code, 200)
        self.assertIn("ll_issued", my_rto.get_data(as_text=True))
        self.assertIsNone(re.search(r"https?://", my_rto.get_data(as_text=True), re.IGNORECASE))
        self.client.post("/logout")

        self._login("OPEN-OWNER-1")
        owner_pages = [
            "/dashboard",
            "/vehicles",
            "/owner",
            "/owner/reports",
            "/staff",
            "/courses",
            "/leave-approvals",
            "/activity-logs",
            "/backups",
        ]
        for path in owner_pages:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"{path} returned {resp.status_code}")
            html = resp.get_data(as_text=True)
            self.assertIn("bootstrap.min.css", html, f"{path} missing local Bootstrap")
            self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE), f"{path} has external URL")
        for forbidden_for_owner in ("/enrol", "/progress", "/payments", "/reminders"):
            self.assertEqual(self.client.get(forbidden_for_owner).status_code, 403)
        self.client.post("/logout")

        self._login("OPEN-STAFF-1")
        for path in ("/bookings", "/enquiries", "/enrol", "/progress", "/payments", "/reminders", "/rto"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"staff {path} returned {resp.status_code}")
            html = resp.get_data(as_text=True)
            self.assertIn("bootstrap.min.css", html, f"{path} missing local Bootstrap")
            self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE), f"{path} has external URL")


if __name__ == "__main__":
    unittest.main()
