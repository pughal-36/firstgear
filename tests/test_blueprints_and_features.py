import re
import tempfile
import unittest
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


class TestBlueprintsAndNewFeatures(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_bp.db"
        seed_demo.seed_demo_db(self.db_path)
        self.app = create_app(db_path=self.db_path, testing=True, demo_logins_enabled=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _login(self, phone):
        return self.client.post("/login", data={"phone": phone, "password": config.DEMO_PASSWORD})

    def _assert_offline_and_no_inline_js(self, resp):
        html = resp.get_data(as_text=True)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))
        # No inline <script> blocks anywhere; only local static .js tags allowed
        for tag in re.findall(r"<script\b[^>]*>", html, flags=re.IGNORECASE):
            self.assertIn("src=", tag.lower())
        return html

    def test_parent_public_track_progress_hides_pii_and_notes(self):
        conn = db.get_db(self.db_path)
        try:
            row = conn.execute(
                """
                SELECT l.id, l.learner_code, l.application_no, u.phone
                FROM learners l
                JOIN users u ON u.id = l.user_id
                WHERE u.phone = 'OPEN-LEARNER-01'
                """
            ).fetchone()
            conn.execute(
                "UPDATE learners SET pickup_address = 'SECRET PICKUP 999', test_date = '2027-01-20' WHERE id = ?",
                (row["id"],),
            )
            les = conn.execute(
                "SELECT id FROM lessons WHERE learner_id = ? AND status = 'completed' LIMIT 1",
                (row["id"],),
            ).fetchone()
            inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            conn.commit()
            rules.save_skill_notes(
                conn,
                inst_id,
                les["id"],
                "INTERNAL SKILL NOTE SECRET",
                ratings={"steering": 5, "brake": 4},
            )
        finally:
            conn.close()

        # Public landing page (no login required)
        landing = self.client.get("/track")
        self.assertEqual(landing.status_code, 200)
        self._assert_offline_and_no_inline_js(landing)

        # GET lookup with valid 4-digit code
        resp = self.client.get(f"/track?learner_code={row['learner_code']}")
        self.assertEqual(resp.status_code, 200)
        html = self._assert_offline_and_no_inline_js(resp)
        self.assertIn("Learner 01 (OPEN)", html)
        self.assertIn(row["application_no"], html)
        self.assertIn("2027-01-20", html)
        self.assertIn("steering: 5/5", html)
        self.assertIn("brake: 4/5", html)
        # Sensitive fields MUST NOT be exposed on public tracker
        self.assertNotIn("OPEN-LEARNER-01", html)
        self.assertNotIn("SECRET PICKUP 999", html)
        self.assertNotIn("INTERNAL SKILL NOTE SECRET", html)

        # POST lookup also works
        post_resp = self.client.post("/track", data={"learner_code": row["learner_code"]})
        self.assertEqual(post_resp.status_code, 200)
        self.assertIn(row["application_no"], post_resp.get_data(as_text=True))

        # Invalid format -> 400 with sticky value
        bad = self.client.get("/track?learner_code=12")
        self.assertEqual(bad.status_code, 400)
        self.assertIn('value="12"', bad.get_data(as_text=True))

        # Unknown 4-digit code -> 404
        miss = self.client.post("/track", data={"learner_code": "0000"})
        self.assertEqual(miss.status_code, 404)

    def test_booking_search_bar_matches_name_phone_code_and_application_no(self):
        conn = db.get_db(self.db_path)
        try:
            row = conn.execute(
                """
                SELECT l.learner_code, l.application_no, u.name, u.phone
                FROM learners l
                JOIN users u ON u.id = l.user_id
                WHERE u.phone = 'OPEN-LEARNER-03'
                """
            ).fetchone()
        finally:
            conn.close()

        self._login("OPEN-STAFF-1")
        for query in ("Learner 03", "OPEN-LEARNER-03", row["learner_code"], row["application_no"]):
            resp = self.client.get(f"/bookings?q={query}")
            self.assertEqual(resp.status_code, 200)
            html = self._assert_offline_and_no_inline_js(resp)
            self.assertIn(f'value="{query}"', html)
            self.assertIn(row["learner_code"], html)
            self.assertIn(row["application_no"], html)
            self.assertIn("Learner 03 (OPEN)", html)

    def test_vehicles_maintenance_ui_reasons_and_reactivate(self):
        conn = db.get_db(self.db_path)
        try:
            car7 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 07'").fetchone()["id"]
        finally:
            conn.close()

        self._login("OPEN-STAFF-1")
        page = self.client.get("/vehicles")
        self.assertEqual(page.status_code, 200)
        page_html = self._assert_offline_and_no_inline_js(page)
        self.assertIn("Active", page_html)
        self.assertNotIn("out_of_service", page_html)
        self.assertNotIn("Out of service", page_html)

        # Put Car 07 into maintenance with insurance_complaint reason & notes
        maint = self.client.post(
            f"/vehicles/{car7}/maintenance",
            data={
                "reason": "insurance_complaint",
                "incident_date": config.DEMO_DATE,
                "incident_time": "07:00",
                "notes": "Policy claim inspection",
            },
            follow_redirects=True,
        )
        self.assertEqual(maint.status_code, 200)
        m_html = self._assert_offline_and_no_inline_js(maint)
        self.assertIn("Maintenance", m_html)
        self.assertIn("Insurance Complaint", m_html)
        self.assertIn("Policy claim inspection", m_html)
        self.assertNotIn("out_of_service", m_html)

        # Return vehicle to Active
        act = self.client.post(f"/vehicles/{car7}/activate", follow_redirects=True)
        self.assertEqual(act.status_code, 200)
        conn = db.get_db(self.db_path)
        try:
            v = conn.execute("SELECT status, maintenance_reason FROM vehicles WHERE id = ?", (car7,)).fetchone()
            self.assertEqual(v["status"], "active")
            self.assertIsNone(v["maintenance_reason"])
        finally:
            conn.close()

    def test_owner_courses_activity_logs_and_instructor_shifts_routes(self):
        # Logged out -> 401
        for path in ("/courses", "/activity-logs", "/shifts"):
            self.assertEqual(self.client.get(path).status_code, 401)

        # Instructor can open /shifts (200) but cannot open /courses or /activity-logs (403) or POST /shifts (403)
        self._login("OPEN-INST-01")
        self.assertEqual(self.client.get("/shifts").status_code, 200)
        self.assertEqual(self.client.post("/shifts", data={}).status_code, 403)
        self.assertEqual(self.client.get("/courses").status_code, 403)
        self.assertEqual(self.client.get("/activity-logs").status_code, 403)
        self.client.post("/logout")

        # Owner opens /courses, updates a course fee, assigns a shift, and checks /activity-logs
        self._login("OPEN-OWNER-1")
        courses_resp = self.client.get("/courses")
        self.assertEqual(courses_resp.status_code, 200)
        self._assert_offline_and_no_inline_js(courses_resp)

        conn = db.get_db(self.db_path)
        try:
            cid = conn.execute("SELECT id FROM courses WHERE name = 'Refresher'").fetchone()["id"]
            inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
        finally:
            conn.close()

        upd = self.client.post(
            "/courses",
            data={"course_id": str(cid), "fee_rupees": "750.00", "extra_rupees": "500.00"},
            follow_redirects=True,
        )
        self.assertEqual(upd.status_code, 200)
        self.assertIn("₹750.00", upd.get_data(as_text=True))

        sh = self.client.post(
            "/shifts",
            data={"instructor_id": str(inst_id), "shift_date": "2026-12-28", "shift": "evening"},
            follow_redirects=True,
        )
        self.assertEqual(sh.status_code, 200)
        self.assertIn("2026-12-28", sh.get_data(as_text=True))

        logs_resp = self.client.get("/activity-logs?action=update_course")
        self.assertEqual(logs_resp.status_code, 200)
        l_html = self._assert_offline_and_no_inline_js(logs_resp)
        self.assertIn("update_course", l_html)

    def test_db_reset_and_cli_commands(self):
        cli_db = Path(self.tmpdir.name) / "cli_reset.db"
        db.reset_db(cli_db, with_demo=False)
        conn = db.get_db(cli_db)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0], 4)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM learners").fetchone()[0], 0)
        finally:
            conn.close()

        cli_app = create_app(db_path=cli_db, testing=True)
        runner = cli_app.test_cli_runner()
        res = runner.invoke(args=["reset-db", "--demo"])
        self.assertEqual(res.exit_code, 0)
        conn = db.get_db(cli_db)
        try:
            self.assertGreaterEqual(conn.execute("SELECT COUNT(*) FROM learners").fetchone()[0], 20)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
