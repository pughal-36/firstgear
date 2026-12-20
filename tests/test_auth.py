import tempfile
import unittest
from pathlib import Path

import config
import seed
from app import create_app


class TestAuthAndRoles(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_auth.db"
        seed.seed_db(self.db_path)
        self.app = create_app(db_path=self.db_path, testing=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_health_endpoint(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["status"], "ok")

    def test_req_auth_01_wrong_password_returns_401(self):
        resp = self.client.post(
            "/login",
            data={"phone": config.DEMO_ACCOUNTS["owner"], "password": "wrong-password"},
        )
        self.assertEqual(resp.status_code, 401)
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

    def test_req_auth_01_unknown_phone_returns_401(self):
        resp = self.client.post(
            "/login",
            data={"phone": "NO-SUCH-USER", "password": config.DEMO_PASSWORD},
        )
        self.assertEqual(resp.status_code, 401)

    def test_req_auth_01_valid_login_sets_session_user_id(self):
        resp = self.client.post(
            "/login",
            data={"phone": config.DEMO_ACCOUNTS["owner"], "password": config.DEMO_PASSWORD},
        )
        self.assertIn(resp.status_code, (200, 302))
        with self.client.session_transaction() as sess:
            self.assertIn("user_id", sess)
            self.assertNotIn("role", sess)

    def test_req_auth_01_logout_clears_session(self):
        self.client.post(
            "/login",
            data={"phone": config.DEMO_ACCOUNTS["owner"], "password": config.DEMO_PASSWORD},
        )
        resp = self.client.post("/logout")
        self.assertEqual(resp.status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

    def test_req_auth_02_logged_out_returns_401(self):
        resp_dash = self.client.get("/dashboard")
        resp_owner = self.client.get("/owner")
        self.assertEqual(resp_dash.status_code, 401)
        self.assertEqual(resp_owner.status_code, 401)

    def test_req_auth_02_instructor_opening_owner_page_returns_403(self):
        self.client.post(
            "/login",
            data={"phone": config.DEMO_ACCOUNTS["instructor"], "password": config.DEMO_PASSWORD},
        )
        resp = self.client.get("/owner")
        self.assertEqual(resp.status_code, 403)

    def test_req_auth_02_owner_can_open_owner_page(self):
        self.client.post(
            "/login",
            data={"phone": config.DEMO_ACCOUNTS["owner"], "password": config.DEMO_PASSWORD},
        )
        resp = self.client.get("/owner")
        self.assertEqual(resp.status_code, 200)

    def test_login_page_loads_offline_bootstrap(self):
        resp = self.client.get("/login")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("/static/css/bootstrap.min.css", html)
        self.assertIn("/static/js/bootstrap.bundle.min.js", html)


if __name__ == "__main__":
    unittest.main()
