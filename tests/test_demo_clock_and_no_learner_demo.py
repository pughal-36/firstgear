import re
import tempfile
import unittest
from pathlib import Path

import config
import db
import seed
import seed_demo
from app import create_app


class TestDemoClockAndLearnerRemoval(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_clock.db"
        seed.seed_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_schema_and_lesson_plans_seeded_draft(self):
        conn = db.get_db(self.db_path)
        try:
            tables = {
                r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            for t in ("lesson_plans", "assessment_requests", "lesson_ratings"):
                self.assertIn(t, tables)

            counts = {
                r["name"]: r["cnt"]
                for r in conn.execute(
                    """
                    SELECT c.name, COUNT(lp.id) AS cnt
                    FROM courses c LEFT JOIN lesson_plans lp ON lp.course_id = c.id
                    GROUP BY c.id, c.name
                    """
                ).fetchall()
            }
            self.assertEqual(counts["Two-Wheeler"], 10)
            self.assertEqual(counts["Car Learner"], 20)
            self.assertEqual(counts["Car + Licence"], 20)
            self.assertEqual(counts["Refresher"], 5)

            non_draft = conn.execute("SELECT COUNT(*) FROM lesson_plans WHERE status != 'draft'").fetchone()[0]
            self.assertEqual(non_draft, 0)
        finally:
            conn.close()

    def test_req_seed_05_no_demo_learner_login_or_linked_parent(self):
        self.assertNotIn("learner", config.DEMO_ACCOUNTS)
        self.assertEqual(set(config.DEMO_ACCOUNTS.keys()), {"owner", "office_staff", "instructor", "parent"})

        conn = db.get_db(self.db_path)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM learners").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM guardians").fetchone()[0], 0)
        finally:
            conn.close()

        app = create_app(db_path=self.db_path, testing=True, demo_logins_enabled=True)
        client = app.test_client()
        login_html = client.get("/login").get_data(as_text=True)
        self.assertNotIn("/demo-login/learner", login_html)
        self.assertEqual(client.post("/demo-login/learner").status_code, 404)

    def test_req_dem_01_demo_clock_set_reset_roles_and_flag_off_404(self):
        # Flag off -> 404
        app_off = create_app(db_path=self.db_path, testing=True, demo_logins_enabled=False)
        c_off = app_off.test_client()
        c_off.post("/login", data={"phone": config.DEMO_ACCOUNTS["owner"], "password": config.DEMO_PASSWORD})
        self.assertEqual(c_off.get("/demo-clock").status_code, 404)
        self.assertEqual(c_off.post("/demo-clock", data={"date": "2026-12-19", "time": "08:15"}).status_code, 404)

        # Flag on
        app_on = create_app(db_path=self.db_path, testing=True, demo_logins_enabled=True)
        client = app_on.test_client()
        self.assertEqual(client.get("/demo-clock").status_code, 401)

        client.post("/login", data={"phone": config.DEMO_ACCOUNTS["instructor"], "password": config.DEMO_PASSWORD})
        self.assertEqual(client.get("/demo-clock").status_code, 403)
        client.post("/logout")

        client.post("/login", data={"phone": config.DEMO_ACCOUNTS["owner"], "password": config.DEMO_PASSWORD})
        page = client.get("/demo-clock")
        self.assertEqual(page.status_code, 200)
        self.assertIsNone(re.search(r"https?://", page.get_data(as_text=True), re.IGNORECASE))

        set_resp = client.post(
            "/demo-clock",
            data={"date": "2026-12-19", "time": "08:15"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(set_resp.status_code, 200)
        self.assertIn("2026-12-19T08:15:00+05:30", set_resp.get_json()["demo_clock"])

        reset_resp = client.post("/demo-clock/reset", headers={"Accept": "application/json"})
        self.assertEqual(reset_resp.status_code, 200)
        self.assertIsNone(reset_resp.get_json()["demo_clock"])

    def test_d36_learner_has_no_dashboard_route(self):
        seed_demo.seed_multi_actor_db(self.db_path)
        app = create_app(db_path=self.db_path, testing=True)
        client = app.test_client()
        login_resp = client.post("/login", data={"phone": "OPEN-LEARNER-01", "password": config.DEMO_PASSWORD})
        self.assertEqual(login_resp.status_code, 302)
        self.assertNotIn("/dashboard", login_resp.location)
        self.assertEqual(client.get("/dashboard").status_code, 404)


if __name__ == "__main__":
    unittest.main()
