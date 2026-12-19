import re
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


class TestFoundation(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_foundation.db"
        self.backup_dir = Path(self.tmpdir.name) / "backups"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.app = create_app(db_path=self.db_path, testing=True, backups_dir=self.backup_dir)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _login(self, phone):
        return self.client.post("/login", data={"phone": phone, "password": config.DEMO_PASSWORD})

    def test_schema_includes_full_app_tables_and_signature_column(self):
        conn = db.get_db(self.db_path)
        try:
            tables = {
                row["name"]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
            }
            for required in ("instructor_blocks", "enquiries", "guardians", "learner_documents"):
                self.assertIn(required, tables)
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(learners)").fetchall()}
            self.assertIn("signature_path", cols)
        finally:
            conn.close()

    def test_req_set_03_ist_fixed_offset_clock_and_cancel_rule(self):
        # Fixed UTC instant: 2026-12-19 01:30 UTC == 2026-12-19 07:00 IST
        utc_dt = datetime(2026, 12, 19, 1, 30, 0, tzinfo=timezone.utc)
        ist_now = rules.now_ist(clock=lambda: utc_dt)
        self.assertEqual(ist_now.utcoffset(), timedelta(hours=5, minutes=30))
        self.assertEqual(ist_now.hour, 7)
        self.assertEqual(ist_now.minute, 0)
        self.assertEqual(rules.today_ist(clock=lambda: utc_dt), "2026-12-19")

        # Book a lesson at 10:00 IST today, then cancel at 07:00 IST (exactly 3h -> cancelled)
        conn = db.get_db(self.db_path)
        try:
            today = rules.today_ist(clock=lambda: utc_dt)
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            learner_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
            conn.execute(
                "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, ?, 'morning')",
                (inst_id, today),
            )
            conn.commit()
            booked = rules.book_lesson(conn, staff_id, learner_id, inst_id, car1, today, "10:00")
            self.assertTrue(booked["ok"])
            lesson_id = booked["lesson"]["id"]

            # 01:30 UTC = 07:00 IST -> exactly 3h before 10:00 IST -> restored
            res_ok = rules.cancel_lesson(conn, staff_id, lesson_id, now=utc_dt)
            self.assertTrue(res_ok["ok"])
            self.assertEqual(res_ok["lesson"]["status"], "cancelled")
            self.assertTrue(res_ok["restored"])

            # Book another lesson at 10:00 IST, cancel at 01:31 UTC = 07:01 IST (2h59m -> late)
            booked2 = rules.book_lesson(conn, staff_id, learner_id, inst_id, car1, today, "10:00")
            self.assertTrue(booked2["ok"])
            late_utc = datetime(2026, 12, 19, 1, 31, 0, tzinfo=timezone.utc)
            res_late = rules.cancel_lesson(conn, staff_id, booked2["lesson"]["id"], now=late_utc)
            self.assertTrue(res_late["ok"])
            self.assertEqual(res_late["lesson"]["status"], "cancelled_late")
            self.assertFalse(res_late["restored"])
        finally:
            conn.close()

    def test_req_bkp_01_backup_creates_valid_sqlite_and_gitignored(self):
        gitignore = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("backups/", gitignore)

        # Logged out -> 401
        self.assertEqual(self.client.get("/backups").status_code, 401)
        self.assertEqual(self.client.post("/backups").status_code, 401)

        # Wrong role -> 403
        self._login("OPEN-STAFF-1")
        self.assertEqual(self.client.get("/backups").status_code, 403)
        self.assertEqual(self.client.post("/backups").status_code, 403)
        self.client.post("/logout")

        # Owner -> 200 and valid SQLite backup
        self._login("OPEN-OWNER-1")
        get_resp = self.client.get("/backups")
        self.assertEqual(get_resp.status_code, 200)
        self.assertIsNone(re.search(r"https?://", get_resp.get_data(as_text=True), re.IGNORECASE))

        post_resp = self.client.post("/backups", follow_redirects=True)
        self.assertEqual(post_resp.status_code, 200)
        files = list(self.backup_dir.glob("firstgear-*.db"))
        self.assertEqual(len(files), 1)
        bconn = sqlite3.connect(files[0])
        try:
            count = bconn.execute("SELECT COUNT(*) FROM courses").fetchone()[0]
            self.assertEqual(count, 4)
        finally:
            bconn.close()

    def test_req_staff_01_owner_creates_staff_and_instructor_with_unique_phone(self):
        # Logged out -> 401
        self.assertEqual(self.client.get("/staff").status_code, 401)
        self.assertEqual(self.client.post("/staff", data={}).status_code, 401)

        # Non-owner -> 403
        self._login("OPEN-INST-01")
        self.assertEqual(self.client.get("/staff").status_code, 403)
        self.assertEqual(self.client.post("/staff", data={"name": "X"}).status_code, 403)
        self.client.post("/logout")

        # Owner -> 200
        self._login("OPEN-OWNER-1")
        page = self.client.get("/staff")
        self.assertEqual(page.status_code, 200)
        self.assertIsNone(re.search(r"https?://", page.get_data(as_text=True), re.IGNORECASE))

        create_resp = self.client.post(
            "/staff",
            data={
                "name": "Staff Test (OPEN)",
                "phone": "OPEN-NEW-STAFF-1",
                "password": "temp-password-1",
                "role": "office_staff",
                "gender": "",
                "hourly_rate": "",
            },
            headers={"Accept": "application/json"},
        )
        self.assertEqual(create_resp.status_code, 200)

        # Duplicate phone -> 409
        dup_resp = self.client.post(
            "/staff",
            data={
                "name": "Duplicate",
                "phone": "OPEN-NEW-STAFF-1",
                "password": "temp-password-2",
                "role": "instructor",
                "gender": "female",
                "hourly_rate": "300",
            },
            headers={"Accept": "application/json"},
        )
        self.assertEqual(dup_resp.status_code, 409)

        conn = db.get_db(self.db_path)
        try:
            logs = conn.execute(
                "SELECT COUNT(*) FROM activity_logs WHERE action = 'create_staff'"
            ).fetchone()[0]
            self.assertEqual(logs, 1)
        finally:
            conn.close()

    def test_req_nav_01_and_ui_02_role_menus_hide_forbidden_links(self):
        # Owner sees /owner, /staff, /backups
        self._login("OPEN-OWNER-1")
        owner_html = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn('href="/owner"', owner_html)
        self.assertIn('href="/staff"', owner_html)
        self.assertIn('href="/backups"', owner_html)
        self.assertIsNone(re.search(r"https?://", owner_html, re.IGNORECASE))
        self.client.post("/logout")

        # Instructor must NOT see /owner, /staff, /backups, and direct URL returns 403
        self._login("OPEN-INST-01")
        inst_html = self.client.get("/dashboard").get_data(as_text=True)
        self.assertNotIn('href="/owner"', inst_html)
        self.assertNotIn('href="/staff"', inst_html)
        self.assertNotIn('href="/backups"', inst_html)
        self.assertIsNone(re.search(r"https?://", inst_html, re.IGNORECASE))
        self.assertEqual(self.client.get("/owner").status_code, 403)
        self.assertEqual(self.client.get("/staff").status_code, 403)
        self.assertEqual(self.client.get("/backups").status_code, 403)


if __name__ == "__main__":
    unittest.main()
