import re
import tempfile
import unittest
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app
from tests import helpers


class TestStage4OwnerScreens(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_s4_owner.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.app = create_app(db_path=self.db_path, testing=True, demo_logins_enabled=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _assert_screen_ok(self, resp):
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))
        self.assertIn("bootstrap.min.css", html)
        for form_tag in re.finditer(r"<form\b[^>]*method=[\"']post[\"'][^>]*>.*?</form>", html, re.IGNORECASE | re.DOTALL):
            self.assertIn('name="csrf_token"', form_tag.group(0))
        return html

    def test_req_nav_02_trimmed_owner_menu(self):
        helpers.login_as(self.client, "OPEN-OWNER-1")
        dash = self.client.get("/dashboard")
        html = self._assert_screen_ok(dash)

        for kept in ("/dashboard", "/owner", "/owner/reports", "/staff", "/vehicles", "/leave-approvals", "/backups", "/demo-clock"):
            self.assertIn(f'href="{kept}"', html)
        for removed in ("/reminders", "/payments", "/progress", "/enrol", "/bookings", "/enquiries", "/rto"):
            self.assertNotIn(f'href="{removed}"', html)

        # Tightened route checks return 403 for owner
        for forbidden in ("/reminders", "/payments", "/progress", "/enrol"):
            self.assertEqual(self.client.get(forbidden).status_code, 403, f"owner GET {forbidden}")
        for forbidden_post in ("/payments", "/enrol"):
            self.assertEqual(self.client.post(forbidden_post, data={}).status_code, 403, f"owner POST {forbidden_post}")

        # Office staff still accesses office routes with 200
        self.client.post("/logout")
        helpers.login_as(self.client, "OPEN-STAFF-1")
        for office_path in ("/reminders", "/payments", "/progress", "/enrol"):
            self.assertEqual(self.client.get(office_path).status_code, 200, f"staff GET {office_path}")

    def test_4_1_employee_edit_screen(self):
        conn = db.get_db(self.db_path)
        try:
            inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            other_inst = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-02'").fetchone()["id"]
        finally:
            conn.close()

        # Logged out -> 401
        self.assertEqual(self.client.get(f"/staff/{inst_id}/edit").status_code, 401)
        self.assertEqual(self.client.post(f"/staff/{inst_id}/edit", data={}).status_code, 401)

        # Wrong roles -> 403
        for phone in ("OPEN-STAFF-1", "OPEN-INST-01", "OPEN-LEARNER-01"):
            helpers.login_as(self.client, phone)
            self.assertEqual(self.client.get(f"/staff/{inst_id}/edit").status_code, 403)
            self.assertEqual(self.client.post(f"/staff/{inst_id}/edit", data={}).status_code, 403)
            self.client.post("/logout")

        # Owner GET -> 200 with offline CSS & CSRF
        helpers.login_as(self.client, "OPEN-OWNER-1")
        get_resp = self.client.get(f"/staff/{inst_id}/edit")
        html = self._assert_screen_ok(get_resp)
        self.assertIn("OPEN-INST-01", html)

        # Invalid POST (duplicate phone from other instructor) -> 400 keeping submitted name, phone, rate, licence
        bad_resp = self.client.post(
            f"/staff/{inst_id}/edit",
            data={
                "name": "Sticky Name (OPEN)",
                "phone": "OPEN-INST-02",
                "hourly_rate": "425.50",
                "licence_no": "MH12-EDIT-999",
                "status": "active",
                "categories_submitted": "1",
                "categories": ["car", "bike_geared"],
            },
        )
        self.assertEqual(bad_resp.status_code, 400)
        bad_html = bad_resp.get_data(as_text=True)
        self.assertIsNone(re.search(r"https?://", bad_html, re.IGNORECASE))
        self.assertIn("Sticky Name (OPEN)", bad_html)
        self.assertIn("OPEN-INST-02", bad_html)
        self.assertIn("425.50", bad_html)
        self.assertIn("MH12-EDIT-999", bad_html)

        # Valid POST -> updates DB in paise and redirects
        ok_resp = self.client.post(
            f"/staff/{inst_id}/edit",
            data={
                "name": "Kavita Deshmukh",
                "phone": "OPEN-INST-01",
                "hourly_rate": "425.50",
                "licence_no": "MH12-EDIT-101",
                "status": "active",
                "categories_submitted": "1",
                "categories": ["car", "bike_geared"],
            },
            follow_redirects=True,
        )
        self._assert_screen_ok(ok_resp)
        conn = db.get_db(self.db_path)
        try:
            row = conn.execute(
                "SELECT u.name, i.hourly_rate_paise, i.licence_no FROM users u JOIN instructors i ON i.user_id = u.id WHERE u.id = ?",
                (inst_id,),
            ).fetchone()
            self.assertEqual(row["name"], "Kavita Deshmukh")
            self.assertEqual(row["hourly_rate_paise"], 42550)
            self.assertEqual(row["licence_no"], "MH12-EDIT-101")
            cats = [
                r["vehicle_type"]
                for r in conn.execute(
                    "SELECT vehicle_type FROM instructor_categories WHERE instructor_id = ? ORDER BY vehicle_type",
                    (inst_id,),
                ).fetchall()
            ]
            self.assertEqual(cats, ["bike_geared", "car"])
        finally:
            conn.close()

    def test_4_1_leave_approvals_screen(self):
        conn = db.get_db(self.db_path)
        try:
            inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            lid = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            car1 = helpers.get_first_vehicle_id(conn, "car")
            rules.book_lesson(conn, staff_id, lid, inst_id, car1, "2026-12-28", "08:00")
            lv = rules.apply_instructor_leave(conn, inst_id, inst_id, "2026-12-28", "2026-12-28", "Medical leave")
            leave_id = lv["leave"]["id"]
        finally:
            conn.close()

        # Logged out -> 401
        self.assertEqual(self.client.get("/leave-approvals").status_code, 401)
        self.assertEqual(self.client.post(f"/leave-approvals/{leave_id}/review", data={}).status_code, 401)

        # Wrong roles -> 403
        for phone in ("OPEN-STAFF-1", "OPEN-INST-01", "OPEN-LEARNER-01"):
            helpers.login_as(self.client, phone)
            self.assertEqual(self.client.get("/leave-approvals").status_code, 403)
            self.assertEqual(self.client.post(f"/leave-approvals/{leave_id}/review", data={}).status_code, 403)
            self.client.post("/logout")

        # Owner GET -> 200 with CSRF forms and reason shown
        helpers.login_as(self.client, "OPEN-OWNER-1")
        page = self.client.get("/leave-approvals")
        html = self._assert_screen_ok(page)
        self.assertIn("Medical leave", html)
        self.assertIn(f"/leave-approvals/{leave_id}/review", html)

        # Invalid decision -> 400 with same page
        bad = self.client.post(
            f"/leave-approvals/{leave_id}/review",
            data={"decision": "maybe"},
        )
        self.assertEqual(bad.status_code, 400)
        self.assertIn("Medical leave", bad.get_data(as_text=True))

        # Approve -> moves lesson and marks leave approved
        ok = self.client.post(
            f"/leave-approvals/{leave_id}/review",
            data={"decision": "approved"},
            follow_redirects=True,
        )
        self._assert_screen_ok(ok)
        conn = db.get_db(self.db_path)
        try:
            st = conn.execute("SELECT status FROM instructor_leaves WHERE id = ?", (leave_id,)).fetchone()["status"]
            self.assertEqual(st, "approved")
        finally:
            conn.close()


class TestStage4OfficeScreens(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_s4_office.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.app = create_app(db_path=self.db_path, testing=True, demo_logins_enabled=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _assert_screen_ok(self, resp):
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))
        self.assertIn("bootstrap.min.css", html)
        for form_tag in re.finditer(r"<form\b[^>]*method=[\"']post[\"'][^>]*>.*?</form>", html, re.IGNORECASE | re.DOTALL):
            self.assertIn('name="csrf_token"', form_tag.group(0))
        return html

    def test_req_inc_01_office_income_reports(self):
        conn = db.get_db(self.db_path)
        try:
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            l1 = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            p1 = rules.record_payment(conn, staff_id, l1, 100000, 10000, 110000, "cash", "2026-12-18")["payment"]
            p2 = rules.record_payment(conn, staff_id, l1, 50000, 0, 50000, "cash", "2026-12-18")["payment"]
            p3 = rules.record_payment(conn, staff_id, l1, 200000, 0, 200000, "upi", "2026-12-19")["payment"]
        finally:
            conn.close()

        # Logged out -> 401
        self.assertEqual(self.client.get("/income-reports").status_code, 401)

        # Wrong roles -> 403
        for phone in ("OPEN-OWNER-1", "OPEN-INST-01", "OPEN-LEARNER-01"):
            helpers.login_as(self.client, phone)
            self.assertEqual(self.client.get("/income-reports").status_code, 403)
            self.client.post("/logout")

        # Office staff GET -> 200, read-only, receipt links on every row, daily cash register
        helpers.login_as(self.client, "OPEN-STAFF-1")
        nav_html = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn('href="/income-reports"', nav_html)
        self.assertIn('href="/reschedule-queue"', nav_html)

        resp = self.client.get("/income-reports?date_from=2026-12-18&date_to=2026-12-19")
        html = self._assert_screen_ok(resp)
        self.assertIn(p1["receipt_no"], html)
        self.assertIn(p2["receipt_no"], html)
        self.assertIn(p3["receipt_no"], html)
        self.assertIn(f"/payments/{p1['id']}/bill", html)
        self.assertIn(f"/payments/{p3['id']}/bill", html)
        # Daily cash register on 2026-12-18 has count=2, total=₹1600.00
        self.assertIn("₹1600.00", html)

        # Method filter = upi shows p3 and hides cash receipts
        upi_html = self._assert_screen_ok(self.client.get("/income-reports?method=upi"))
        self.assertIn(p3["receipt_no"], upi_html)
        self.assertNotIn(p1["receipt_no"], upi_html)

        # Invalid filter date -> 400 keeping submitted value
        bad = self.client.get("/income-reports?date_from=bad-date&date_to=2026-12-19")
        self.assertEqual(bad.status_code, 400)
        self.assertIn('value="bad-date"', bad.get_data(as_text=True))

    def test_4_2_reschedule_queue_screen(self):
        conn = db.get_db(self.db_path)
        try:
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            inst1_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            inst2_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-02'").fetchone()["id"]
            l1 = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            car1 = helpers.get_first_vehicle_id(conn, "car")
            les = rules.book_lesson(conn, staff_id, l1, inst1_id, car1, "2026-12-28", "08:00")["lesson"]
            conn.execute("UPDATE lessons SET status = 'needs_reschedule' WHERE id = ?", (les["id"],))
            conn.commit()
        finally:
            conn.close()

        # Logged out -> 401
        self.assertEqual(self.client.get("/reschedule-queue").status_code, 401)
        self.assertEqual(self.client.post(f"/reschedule-queue/{les['id']}/rebook", data={}).status_code, 401)

        # Wrong roles -> 403
        for phone in ("OPEN-OWNER-1", "OPEN-INST-01", "OPEN-LEARNER-01"):
            helpers.login_as(self.client, phone)
            self.assertEqual(self.client.get("/reschedule-queue").status_code, 403)
            self.assertEqual(self.client.post(f"/reschedule-queue/{les['id']}/rebook", data={}).status_code, 403)
            self.client.post("/logout")

        # Office GET -> 200 showing lesson and CSRF form
        helpers.login_as(self.client, "OPEN-STAFF-1")
        q_resp = self.client.get("/reschedule-queue")
        q_html = self._assert_screen_ok(q_resp)
        self.assertIn("2026-12-28", q_html)

        # Invalid rebook overlapping fixed lunch 12:00-13:00 -> 400 keeping submitted time/date
        bad = self.client.post(
            f"/reschedule-queue/{les['id']}/rebook",
            data={
                "instructor_id": str(inst2_id),
                "vehicle_id": str(car1),
                "lesson_date": "2026-12-30",
                "start_time": "12:00",
            },
        )
        self.assertEqual(bad.status_code, 400)
        bad_html = bad.get_data(as_text=True)
        self.assertIsNone(re.search(r"https?://", bad_html, re.IGNORECASE))
        self.assertIn('value="2026-12-30"', bad_html)
        self.assertIn('value="12:00"', bad_html)

        # Valid rebook -> status becomes booked, activity_logs written
        ok = self.client.post(
            f"/reschedule-queue/{les['id']}/rebook",
            data={
                "instructor_id": str(inst2_id),
                "vehicle_id": str(car1),
                "lesson_date": "2026-12-30",
                "start_time": "09:00",
            },
            follow_redirects=True,
        )
        self._assert_screen_ok(ok)
        conn = db.get_db(self.db_path)
        try:
            row = conn.execute("SELECT status, lesson_date, instructor_id FROM lessons WHERE id = ?", (les["id"],)).fetchone()
            self.assertEqual(row["status"], "booked")
            self.assertEqual(row["lesson_date"], "2026-12-30")
            self.assertEqual(row["instructor_id"], inst2_id)
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM activity_logs WHERE action = 'rebook_reschedule'").fetchone()[0],
                1,
            )
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
