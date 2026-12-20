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


class TestStage4InstructorScreens(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_s4_inst.db"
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

    def test_4_3_instructor_leave_screen(self):
        # Logged out -> 401
        self.assertEqual(self.client.get("/leave").status_code, 401)
        self.assertEqual(self.client.post("/leave", data={}).status_code, 401)

        # Wrong roles -> 403
        for phone in ("OPEN-OWNER-1", "OPEN-STAFF-1", "OPEN-LEARNER-01"):
            helpers.login_as(self.client, phone)
            self.assertEqual(self.client.get("/leave").status_code, 403)
            self.assertEqual(self.client.post("/leave", data={}).status_code, 403)
            self.client.post("/logout")

        helpers.login_as(self.client, "OPEN-INST-01")
        nav_html = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn('href="/leave"', nav_html)
        self.assertIn('href="/instructor/learners"', nav_html)

        html = self._assert_screen_ok(self.client.get("/leave"))
        self.assertIn('name="start_date"', html)
        self.assertIn('name="end_date"', html)
        self.assertIn('name="reason"', html)

        # Invalid leave (end_date < start_date) -> 400 keeping submitted values
        bad = self.client.post(
            "/leave",
            data={"start_date": "2026-12-28", "end_date": "2026-12-27", "reason": "Family event"},
        )
        self.assertEqual(bad.status_code, 400)
        bad_html = bad.get_data(as_text=True)
        self.assertIsNone(re.search(r"https?://", bad_html, re.IGNORECASE))
        self.assertIn('value="2026-12-28"', bad_html)
        self.assertIn('value="2026-12-27"', bad_html)
        self.assertIn("Family event", bad_html)

        # Valid leave -> pending row visible and activity_logs written
        ok = self.client.post(
            "/leave",
            data={"start_date": "2026-12-28", "end_date": "2026-12-29", "reason": "Family function"},
            follow_redirects=True,
        )
        ok_html = self._assert_screen_ok(ok)
        self.assertIn("2026-12-28", ok_html)
        self.assertIn("Family function", ok_html)
        self.assertIn("pending", ok_html.lower())

        conn = db.get_db(self.db_path)
        try:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM activity_logs WHERE action = 'apply_leave'").fetchone()[0],
                1,
            )
        finally:
            conn.close()

    def test_req_srch_01_instructor_search_and_readonly(self):
        conn = db.get_db(self.db_path)
        try:
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            inst1_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            inst2_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-02'").fetchone()["id"]
            l1 = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            car_id = helpers.get_first_vehicle_id(conn, "car")
            course_id = conn.execute("SELECT id FROM courses WHERE vehicle_type = 'car' LIMIT 1").fetchone()["id"]

            # Create an unassigned learner belonging to inst2 with distinct PII
            res_u = rules.enrol_learner(
                conn,
                actor_id=staff_id,
                name="Rohan Unassigned",
                phone="9000088881",
                course_id=course_id,
            )
            self.assertTrue(res_u["ok"])
            unassigned_id = res_u["learner"]["id"]
            conn.execute(
                """
                UPDATE learners
                SET assigned_instructor_id = ?, pickup_address = ?, guardian_phone = ?,
                    ll_number = ?, ll_issue_date = ?
                WHERE id = ?
                """,
                (inst2_id, "22 Secret Lane", "9000088882", "MH12-LL-SECRET-99", "2026-10-01", unassigned_id),
            )
            conn.commit()

            # Completed lesson + notes + rating for assigned learner (l1 -> inst1)
            les1 = rules.book_lesson(conn, staff_id, l1, inst1_id, car_id, "2026-12-22", "07:00")["lesson"]
            rules.complete_lesson(conn, inst1_id, les1["id"], instructor_id_limit=inst1_id)
            rules.save_skill_notes(
                conn, inst1_id, les1["id"], "Own mirror check", instructor_id_limit=inst1_id, ratings={"steering": 4}
            )

            # Completed lesson + notes + rating for unassigned learner (unassigned_id -> inst2)
            les2 = rules.book_lesson(conn, staff_id, unassigned_id, inst2_id, car_id, "2026-12-22", "08:00")["lesson"]
            rules.complete_lesson(conn, inst2_id, les2["id"], instructor_id_limit=inst2_id)
            rules.save_skill_notes(
                conn, inst2_id, les2["id"], "Smooth gear shifts", instructor_id_limit=inst2_id, ratings={"clutch": 5}
            )
        finally:
            conn.close()

        # Logged out -> 401
        self.assertEqual(self.client.get("/instructor/learners").status_code, 401)
        self.assertEqual(self.client.get(f"/instructor/learners/{unassigned_id}").status_code, 401)

        # Wrong roles -> 403
        for phone in ("OPEN-OWNER-1", "OPEN-STAFF-1", "OPEN-LEARNER-01"):
            helpers.login_as(self.client, phone)
            self.assertEqual(self.client.get("/instructor/learners").status_code, 403)
            self.assertEqual(self.client.get(f"/instructor/learners/{unassigned_id}").status_code, 403)
            self.client.post("/logout")

        # Instructor search by name shows unassigned learner without PII
        helpers.login_as(self.client, "OPEN-INST-01")
        search_html = self._assert_screen_ok(self.client.get("/instructor/learners?q=Rohan"))
        self.assertIn("Rohan Unassigned", search_html)
        self.assertIn('value="Rohan"', search_html)
        for pii in ("9000088881", "22 Secret Lane", "9000088882", "MH12-LL-SECRET-99"):
            self.assertNotIn(pii, search_html)

        # Unassigned learner detail is read-only (name, course, timeline, notes, ratings only; NO PII; NO note edit form)
        ro_html = self._assert_screen_ok(self.client.get(f"/instructor/learners/{unassigned_id}"))
        self.assertIn("Rohan Unassigned", ro_html)
        self.assertIn("Curriculum Plan", ro_html)
        self.assertIn("Smooth gear shifts", ro_html)
        self.assertIn("clutch: 5", ro_html)
        self.assertIn("Read-only", ro_html)
        self.assertNotIn(f"/lessons/{les2['id']}/notes", ro_html)
        for pii in ("9000088881", "22 Secret Lane", "9000088882", "MH12-LL-SECRET-99"):
            self.assertNotIn(pii, ro_html)

        # Attempting to edit notes/ratings on unassigned learner's lesson returns 403
        edit_resp = self.client.post(
            f"/lessons/{les2['id']}/notes",
            data={"skill_notes": "Tampered", "rating_clutch": "1"},
        )
        self.assertEqual(edit_resp.status_code, 403)

        # Own assigned learner shows editable notes form with CSRF token
        own_html = self._assert_screen_ok(self.client.get(f"/instructor/learners/{l1}"))
        self.assertIn("Own mirror check", own_html)
        self.assertIn(f"/lessons/{les1['id']}/notes", own_html)


class TestStage4LearnerAccountScreen(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_s4_learner_acc.db"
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

    def test_req_acc_01_learner_account_section(self):
        # Logged out -> 401
        self.assertEqual(self.client.get("/my/account").status_code, 401)

        # Other roles -> 403
        for phone in ("OPEN-OWNER-1", "OPEN-STAFF-1", "OPEN-INST-01", "OPEN-PARENT-1"):
            helpers.login_as(self.client, phone)
            self.assertEqual(self.client.get("/my/account").status_code, 403)
            self.client.post("/logout")

        conn = db.get_db(self.db_path)
        try:
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            row1 = conn.execute(
                """
                SELECT l.id, l.learner_code, l.access_code, iu.name AS instructor_name
                FROM learners l
                JOIN users u ON u.id = l.user_id
                LEFT JOIN users iu ON iu.id = l.assigned_instructor_id
                WHERE u.phone = 'OPEN-LEARNER-01'
                """
            ).fetchone()
            rules.record_payment(conn, staff_id, row1["id"], 100000, 0, 100000, "cash", "2026-12-20")
            row2 = conn.execute(
                "SELECT l.learner_code, l.access_code FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-02'"
            ).fetchone()
            pay_hist = rules.get_learner_payment_history(conn, row1["id"])
        finally:
            conn.close()

        helpers.login_as(self.client, "OPEN-LEARNER-01")
        nav_html = self.client.get("/timeline").get_data(as_text=True)
        self.assertIn('href="/my/account"', nav_html)

        html = self._assert_screen_ok(self.client.get("/my/account"))
        self.assertIn(row1["learner_code"], html)
        self.assertIn(row1["access_code"], html)
        self.assertIn(row1["instructor_name"], html)
        self.assertIn("Curriculum Plan", html)
        self.assertIn(pay_hist["payments"][0]["receipt_no"], html)
        self.assertIn(rules.rupees(pay_hist["balance_due_paise"]), html)

        # Must not show another learner's codes
        self.assertNotIn(row2["access_code"], html)


class TestStage4VehicleCostScreens(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_s4_vehicles.db"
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

    def test_req_veh_03_fuel_and_expenses(self):
        conn = db.get_db(self.db_path)
        try:
            car1 = helpers.get_first_vehicle_id(conn, "car")
            scooter1 = helpers.get_first_vehicle_id(conn, "scooter_gearless")
        finally:
            conn.close()

        # Logged out -> 401
        self.assertEqual(self.client.post("/vehicles/fuel", data={}).status_code, 401)
        self.assertEqual(self.client.post("/vehicles/expenses", data={}).status_code, 401)

        # Wrong roles -> 403
        for phone in ("OPEN-INST-01", "OPEN-LEARNER-01"):
            helpers.login_as(self.client, phone)
            self.assertEqual(self.client.post("/vehicles/fuel", data={}).status_code, 403)
            self.assertEqual(self.client.post("/vehicles/expenses", data={}).status_code, 403)
            self.client.post("/logout")

        # Owner GET /vehicles -> 200 with category + fuel & expense forms
        helpers.login_as(self.client, "OPEN-OWNER-1")
        v_html = self._assert_screen_ok(self.client.get("/vehicles"))
        self.assertIn("scooter_gearless", v_html)
        self.assertIn('action="/vehicles/fuel"', v_html)
        self.assertIn('action="/vehicles/expenses"', v_html)

        # Invalid negative fuel amount -> 400 keeping entered values
        bad_fuel = self.client.post(
            "/vehicles/fuel",
            data={
                "vehicle_id": str(car1),
                "log_date": "2026-12-20",
                "litres": "10.5",
                "amount": "-500",
                "odometer": "12345",
            },
        )
        self.assertEqual(bad_fuel.status_code, 400)
        bf_html = bad_fuel.get_data(as_text=True)
        self.assertIsNone(re.search(r"https?://", bf_html, re.IGNORECASE))
        self.assertIn('value="2026-12-20"', bf_html)
        self.assertIn('value="10.5"', bf_html)
        self.assertIn('value="-500"', bf_html)
        self.assertIn('value="12345"', bf_html)

        # Invalid negative expense amount -> 400 keeping entered values
        bad_exp = self.client.post(
            "/vehicles/expenses",
            data={
                "vehicle_id": str(scooter1),
                "expense_date": "2026-12-20",
                "category": "Tyre repair",
                "amount": "-100",
                "note": "Rear tube",
            },
        )
        self.assertEqual(bad_exp.status_code, 400)
        be_html = bad_exp.get_data(as_text=True)
        self.assertIn('value="Tyre repair"', be_html)
        self.assertIn('value="Rear tube"', be_html)

        # Valid fuel log (owner) and expense (office_staff) persist integer paise and log activity_logs
        ok_fuel = self.client.post(
            "/vehicles/fuel",
            data={
                "vehicle_id": str(car1),
                "log_date": "2026-12-20",
                "litres": "15.0",
                "amount": "1500.50",
                "odometer": "24000",
            },
            follow_redirects=True,
        )
        ok_f_html = self._assert_screen_ok(ok_fuel)
        self.assertIn("₹1500.50", ok_f_html)

        self.client.post("/logout")
        helpers.login_as(self.client, "OPEN-STAFF-1")
        ok_exp = self.client.post(
            f"/vehicles/{scooter1}/expenses",
            data={
                "expense_date": "2026-12-20",
                "category": "Servicing",
                "amount": "850",
                "note": "Engine oil",
            },
            follow_redirects=True,
        )
        ok_e_html = self._assert_screen_ok(ok_exp)
        self.assertIn("₹850.00", ok_e_html)

        conn = db.get_db(self.db_path)
        try:
            f_row = conn.execute("SELECT amount_paise, odometer FROM vehicle_fuel_log WHERE vehicle_id = ?", (car1,)).fetchone()
            self.assertEqual(f_row["amount_paise"], 150050)
            self.assertEqual(f_row["odometer"], 24000)
            e_row = conn.execute("SELECT amount_paise, category FROM vehicle_expenses WHERE vehicle_id = ?", (scooter1,)).fetchone()
            self.assertEqual(e_row["amount_paise"], 85000)
            self.assertEqual(e_row["category"], "Servicing")
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM activity_logs WHERE action IN ('add_vehicle_fuel', 'add_vehicle_expense')"
                ).fetchone()[0],
                2,
            )
        finally:
            conn.close()

    def test_req_veh_04_insurance_and_vehicle_costs(self):
        conn = db.get_db(self.db_path)
        try:
            car1 = helpers.get_first_vehicle_id(conn, "car")
            bike1 = helpers.get_first_vehicle_id(conn, "bike_geared")
            inst1_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            l1 = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            # Completed 45m car lesson at 40000 paise/hr => 30000 paise instructor cost
            conn.execute("UPDATE instructors SET hourly_rate_paise = 40000 WHERE user_id = ?", (inst1_id,))
            conn.commit()
            les = rules.book_lesson(conn, staff_id, l1, inst1_id, car1, "2026-12-20", "08:00")["lesson"]
            rules.complete_lesson(conn, inst1_id, les["id"])
        finally:
            conn.close()

        # Logged out -> 401
        self.assertEqual(self.client.post("/vehicles/insurance", data={}).status_code, 401)

        # Wrong role -> 403
        helpers.login_as(self.client, "OPEN-INST-01")
        self.assertEqual(self.client.post("/vehicles/insurance", data={}).status_code, 403)
        self.client.post("/logout")

        # Owner logs fuel (100000 paise) + expense (50000 paise) + insurance (120000 paise) on car1,
        # and insurance on bike1 due within 14 days
        helpers.login_as(self.client, "OPEN-OWNER-1")

        # Invalid renewal_date <= start_date -> 400 keeping submitted inputs
        bad_ins = self.client.post(
            "/vehicles/insurance",
            data={
                "vehicle_id": str(car1),
                "provider": "Demo General Insurance",
                "policy_no": "POL-BAD-01",
                "start_date": "2026-12-20",
                "renewal_date": "2026-12-20",
                "premium": "1200",
            },
        )
        self.assertEqual(bad_ins.status_code, 400)
        bi_html = bad_ins.get_data(as_text=True)
        self.assertIn('value="Demo General Insurance"', bi_html)
        self.assertIn('value="POL-BAD-01"', bi_html)

        self.client.post(
            "/vehicles/fuel",
            data={"vehicle_id": str(car1), "log_date": "2026-12-20", "litres": "10", "amount": "1000"},
            follow_redirects=True,
        )
        self.client.post(
            "/vehicles/expenses",
            data={"vehicle_id": str(car1), "expense_date": "2026-12-20", "category": "Wash", "amount": "500"},
            follow_redirects=True,
        )
        ok_ins = self.client.post(
            "/vehicles/insurance",
            data={
                "vehicle_id": str(car1),
                "provider": "Demo General Insurance",
                "policy_no": "POL-FG-CAR-01",
                "start_date": "2026-12-20",
                "renewal_date": "2027-12-20",
                "premium": "1200",
            },
            follow_redirects=True,
        )
        self._assert_screen_ok(ok_ins)

        # Also add a policy on bike1 expiring within 10 days to check office-only reminders
        today_str = rules.today_ist()
        self.client.post(
            f"/vehicles/{bike1}/insurance",
            data={
                "provider": "Demo Two-Wheeler Cover",
                "policy_no": "POL-FG-BIKE-01",
                "start_date": "2025-12-25",
                "renewal_date": today_str,
                "premium": "600",
            },
            follow_redirects=True,
        )

        # Owner dashboard shows total cost per vehicle:
        # car1: 30000 (lesson) + 100000 (fuel) + 50000 (expense) + 120000 (ins) = 300000 paise (₹3000.00)
        # bike1: 0 (when period is 2026-12, start_date 2025-12-25 is outside 2026-12!)
        dash_html = self._assert_screen_ok(self.client.get("/owner?period=month&month=2026-12"))
        self.assertIn("Cost per Vehicle", dash_html)
        self.assertIn("₹3000.00", dash_html)
        # Insurance & service reminders must NOT appear on owner dashboard
        self.assertNotIn("Expiring Learners Licences", dash_html)
        self.assertNotIn("Vehicle Alerts", dash_html)

        # Office reminders page shows bike1 due insurance alert
        self.client.post("/logout")
        helpers.login_as(self.client, "OPEN-STAFF-1")
        rem_html = self._assert_screen_ok(self.client.get("/reminders"))
        self.assertIn("Bike 01", rem_html)


def _find_unprotected_js_post_calls(js_source):
    """Return matches for POST fetch() or XMLHttpRequest calls lacking a CSRF header or field."""
    violations = []
    # Match fetch(..., { ... method: 'POST' ... }) calls
    for m in re.finditer(r"fetch\s*\(", js_source):
        snippet = js_source[m.start() : m.start() + 600]
        is_post = bool(re.search(r"method\s*:\s*['\"]post['\"]", snippet, re.IGNORECASE))
        has_csrf = bool(re.search(r"X-CSRF-?Token|csrf_token", snippet, re.IGNORECASE))
        if is_post and not has_csrf:
            violations.append(f"fetch() POST without CSRF token near: {snippet[:80]!r}")
    # Match XMLHttpRequest .open('POST', ...) calls
    for m in re.finditer(r"\.open\s*\(\s*['\"]post['\"]", js_source, re.IGNORECASE):
        snippet = js_source[m.start() : m.start() + 600]
        has_csrf = bool(re.search(r"X-CSRF-?Token|csrf_token", snippet, re.IGNORECASE))
        if not has_csrf:
            violations.append(f"XHR POST without CSRF token near: {snippet[:80]!r}")
    return violations


class TestStage4JsCsrf(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parent.parent

    def test_4_6_detector_catches_unprotected_post_fetch_and_xhr(self):
        bad_fetch = "fetch('/api/test', { method: 'POST', body: JSON.stringify({ a: 1 }) });"
        self.assertTrue(_find_unprotected_js_post_calls(bad_fetch))

        bad_xhr = "var x = new XMLHttpRequest(); x.open('POST', '/api/test'); x.send('a=1');"
        self.assertTrue(_find_unprotected_js_post_calls(bad_xhr))

        good_fetch = (
            "fetch('/api/test', { method: 'POST', headers: { 'X-CSRF-Token': tok }, body: '{}' });"
        )
        self.assertEqual(_find_unprotected_js_post_calls(good_fetch), [])

    def test_4_6_all_static_js_and_inline_scripts_send_csrf(self):
        base_html = (self.root / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="csrf-token" content="{{ csrf_token() }}">', base_html)

        js_dir = self.root / "static" / "js"
        for js_file in sorted(js_dir.glob("*.js")):
            if js_file.name == "bootstrap.bundle.min.js":
                continue
            src = js_file.read_text(encoding="utf-8")
            self.assertEqual(_find_unprotected_js_post_calls(src), [], msg=f"In {js_file.name}")

        for tpl_file in sorted((self.root / "templates").glob("*.html")):
            html = tpl_file.read_text(encoding="utf-8")
            for idx, m in enumerate(re.finditer(r"<script\b[^>]*>(.*?)</script>", html, re.IGNORECASE | re.DOTALL)):
                body = m.group(1)
                if body.strip():
                    self.assertEqual(
                        _find_unprotected_js_post_calls(body),
                        [],
                        msg=f"In {tpl_file.name} inline script #{idx + 1}",
                    )

    def test_4_6_live_csrf_header_accepted_on_post(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test_s4_jscsrf.db"
            seed_demo.seed_multi_actor_db(db_path)
            app = create_app(db_path=db_path, testing=False, demo_logins_enabled=True, csrf_enabled=True)
            client = app.test_client()
            login_html = client.get("/login").get_data(as_text=True)
            m = re.search(r'<meta name="csrf-token" content="([^"]+)"', login_html)
            self.assertIsNotNone(m)
            tok = m.group(1)

            # Demo login with JSON + X-CSRFToken header must succeed after staff login
            # Missing token on POST JSON returns 403
            res_missing = client.post("/login", json={"phone": "OPEN-STAFF-1", "password": config.DEMO_PASSWORD})
            self.assertEqual(res_missing.status_code, 403)

            res_ok = client.post(
                "/login",
                data={"phone": "OPEN-STAFF-1", "password": config.DEMO_PASSWORD},
                headers={"X-CSRFToken": tok},
                follow_redirects=False,
            )
            self.assertEqual(res_ok.status_code, 302)


if __name__ == "__main__":
    unittest.main()
