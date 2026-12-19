import re
import tempfile
import unittest
from pathlib import Path

import config
import db
import seed_demo
from app import create_app


class TestRegistrationAndApproval(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_reg.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.app = create_app(db_path=self.db_path, testing=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _login(self, phone, password=None):
        return self.client.post("/login", data={"phone": phone, "password": password or config.DEMO_PASSWORD})

    def test_req_reg_01_register_pending_duplicate_409_and_login_gate_403(self):
        # Login page links to /register
        login_html = self.client.get("/login").get_data(as_text=True)
        self.assertIn("/register", login_html)

        reg_page = self.client.get("/register")
        self.assertEqual(reg_page.status_code, 200)
        self.assertIsNone(re.search(r"https?://", reg_page.get_data(as_text=True), re.IGNORECASE))

        # Cannot self-register as owner or instructor -> 409
        bad_role = self.client.post(
            "/register",
            data={"name": "Sneaky", "phone": "OPEN-REG-BAD", "password": "pw123", "role": "owner"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(bad_role.status_code, 409)

        # Register pending learner
        ok = self.client.post(
            "/register",
            data={"name": "New Learner (OPEN)", "phone": "OPEN-REG-01", "password": "pw123", "role": "learner"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.get_json()["user"]["approval_status"], "pending")

        # Duplicate phone -> 409
        dup = self.client.post(
            "/register",
            data={"name": "Dup Learner", "phone": "OPEN-REG-01", "password": "pw456", "role": "parent"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(dup.status_code, 409)

        # Pending user cannot log in -> 403 with clear message
        login_resp = self._login("OPEN-REG-01", "pw123")
        self.assertEqual(login_resp.status_code, 403)
        self.assertIn("pending", login_resp.get_data(as_text=True).lower())

    def test_req_reg_02_office_approves_and_rejects_non_office_gets_403(self):
        # Register two pending users
        r1 = self.client.post(
            "/register",
            data={"name": "Approve Me", "phone": "OPEN-REG-APP", "password": "pw123", "role": "learner"},
            headers={"Accept": "application/json"},
        )
        r2 = self.client.post(
            "/register",
            data={"name": "Reject Me", "phone": "OPEN-REG-REJ", "password": "pw123", "role": "parent"},
            headers={"Accept": "application/json"},
        )
        u1 = r1.get_json()["user"]["id"]
        u2 = r2.get_json()["user"]["id"]

        # Logged out -> 401
        self.assertEqual(self.client.get("/registrations").status_code, 401)

        # Non-office (owner, instructor, learner) -> 403
        for phone in ("OPEN-OWNER-1", "OPEN-INST-01", "OPEN-LEARNER-01"):
            self._login(phone)
            self.assertEqual(self.client.get("/registrations").status_code, 403, f"phone={phone}")
            self.assertEqual(
                self.client.post(f"/registrations/{u1}/review", data={"decision": "approved"}).status_code,
                403,
            )
            self.client.post("/logout")

        # Office staff approves u1 and rejects u2
        self._login("OPEN-STAFF-1")
        queue = self.client.get("/registrations")
        self.assertEqual(queue.status_code, 200)
        q_html = queue.get_data(as_text=True)
        self.assertIn("Approve Me", q_html)
        self.assertIsNone(re.search(r"https?://", q_html, re.IGNORECASE))

        app_resp = self.client.post(
            f"/registrations/{u1}/review",
            data={"decision": "approved"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(app_resp.status_code, 200)
        rej_resp = self.client.post(
            f"/registrations/{u2}/review",
            data={"decision": "rejected"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(rej_resp.status_code, 200)
        self.client.post("/logout")

        # Approved user can log in; rejected user gets 403
        self.assertEqual(self._login("OPEN-REG-APP", "pw123").status_code, 302)
        self.client.post("/logout")
        self.assertEqual(self._login("OPEN-REG-REJ", "pw123").status_code, 403)

        # Verify activity_logs rows exist
        conn = db.get_db(self.db_path)
        try:
            cnt = conn.execute(
                "SELECT COUNT(*) FROM activity_logs WHERE action IN ('approve_registration', 'reject_registration')"
            ).fetchone()[0]
            self.assertEqual(cnt, 2)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
