import re
import tempfile
import unittest
from pathlib import Path

import config
import seed
from app import create_app


DEMO_ROLES = ("owner", "office_staff", "instructor", "learner", "parent")


class TestLoginUIAndDemoAccess(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_login_ui.db"
        seed.seed_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_auth_03_flag_on_shows_five_demo_buttons(self):
        app = create_app(db_path=self.db_path, testing=True, demo_logins_enabled=True)
        client = app.test_client()
        resp = client.get("/login")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Demo access (offline build)", html)
        for role in DEMO_ROLES:
            self.assertIn(f"/demo-login/{role}", html)

    def test_req_auth_03_flag_off_hides_buttons_and_returns_404(self):
        app = create_app(db_path=self.db_path, testing=True, demo_logins_enabled=False)
        client = app.test_client()
        resp = client.get("/login")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertNotIn("Demo access (offline build)", html)
        for role in DEMO_ROLES:
            self.assertNotIn(f"/demo-login/{role}", html)
            post_resp = client.post(f"/demo-login/{role}")
            self.assertEqual(post_resp.status_code, 404)

    def test_req_auth_03_each_demo_role_logs_in_and_redirects(self):
        app = create_app(db_path=self.db_path, testing=True, demo_logins_enabled=True)
        for role in DEMO_ROLES:
            client = app.test_client()
            resp = client.post(f"/demo-login/{role}")
            self.assertEqual(resp.status_code, 302, f"role={role}")
            with client.session_transaction() as sess:
                self.assertIn("user_id", sess)
                self.assertNotIn("role", sess)
            dash = client.get("/dashboard")
            self.assertEqual(dash.status_code, 200)
            self.assertIn(role, dash.get_data(as_text=True))

    def test_req_auth_03_unknown_role_returns_404(self):
        app = create_app(db_path=self.db_path, testing=True, demo_logins_enabled=True)
        client = app.test_client()
        resp = client.post("/demo-login/superadmin")
        self.assertEqual(resp.status_code, 404)

    def test_req_ui_01_login_html_has_no_external_urls_or_demo_password(self):
        app = create_app(db_path=self.db_path, testing=True, demo_logins_enabled=True)
        client = app.test_client()
        html = client.get("/login").get_data(as_text=True)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))
        self.assertNotIn(config.DEMO_PASSWORD, html)

        raw_template = (Path(__file__).resolve().parent.parent / "templates" / "login.html").read_text(
            encoding="utf-8"
        )
        self.assertIsNone(re.search(r"https?://", raw_template, re.IGNORECASE))
        self.assertNotIn(config.DEMO_PASSWORD, raw_template)


if __name__ == "__main__":
    unittest.main()
