import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import config
import db
import rules
from app import create_app
from tests import helpers


class TestStage3AHardening(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_hardening.db"
        conn = helpers.init_demo_db(self.db_path)
        try:
            self.staff_id = conn.execute(
                "SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'"
            ).fetchone()["id"]
            self.owner_id = conn.execute(
                "SELECT id FROM users WHERE phone = 'OPEN-OWNER-1'"
            ).fetchone()["id"]
            learners = conn.execute(
                "SELECT l.id, l.user_id, l.assigned_instructor_id FROM learners l ORDER BY l.id LIMIT 2"
            ).fetchall()
            self.learner1_id = learners[0]["id"]
            self.learner2_id = learners[1]["id"]
            self.inst_id = learners[0]["assigned_instructor_id"] or helpers.get_first_instructor_id(conn)
            self.car1_id = helpers.get_first_vehicle_id(conn, "car")
            self.app = create_app(
                db_path=self.db_path,
                testing=True,
                uploads_dir=Path(self.tmpdir.name) / "uploads",
            )
            self.client = self.app.test_client()
        finally:
            conn.close()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_item1_advance_rto_stage_dates_30_day_rule_and_duplicate_ll(self):
        conn = db.get_db(self.db_path)
        try:
            rules.advance_rto_stage(conn, self.staff_id, self.learner1_id, "docs_collected")
            bad_issue = rules.advance_rto_stage(
                conn,
                self.staff_id,
                self.learner1_id,
                "ll_issued",
                ll_number="MH12-LL-0001",
                ll_issue_date="not-a-date",
            )
            self.assertFalse(bad_issue["ok"])
            self.assertEqual(bad_issue["status"], 400)

            ok_ll = rules.advance_rto_stage(
                conn,
                self.staff_id,
                self.learner1_id,
                "ll_issued",
                ll_number="MH12-LL-0001",
                ll_issue_date="2026-01-10",
            )
            self.assertTrue(ok_ll["ok"])

            bad_test_date = rules.advance_rto_stage(
                conn,
                self.staff_id,
                self.learner1_id,
                "ready_for_test",
                test_date="2026-02-01",
            )
            self.assertFalse(bad_test_date["ok"])
            self.assertEqual(bad_test_date["status"], 400)

            ok_test_date = rules.advance_rto_stage(
                conn,
                self.staff_id,
                self.learner1_id,
                "ready_for_test",
                test_date="2026-02-09",
            )
            self.assertTrue(ok_test_date["ok"])

            # Duplicate ll_number must return 409, not IntegrityError 500
            rules.advance_rto_stage(conn, self.staff_id, self.learner2_id, "docs_collected")
            dup = rules.advance_rto_stage(
                conn,
                self.staff_id,
                self.learner2_id,
                "ll_issued",
                ll_number="MH12-LL-0001",
                ll_issue_date="2026-01-12",
            )
            self.assertFalse(dup["ok"])
            self.assertEqual(dup["status"], 409)
        finally:
            conn.close()

    def test_item1_cancel_lesson_exact_3h_timedelta(self):
        conn = db.get_db(self.db_path)
        try:
            # Book a lesson on DEMO_DATE + 1 at 10:00 (ensure shift exists in 3A)
            conn.execute(
                "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, '2026-12-22', 'morning')",
                (self.inst_id,),
            )
            conn.commit()
            res = rules.book_lesson(
                conn, self.staff_id, self.learner1_id, self.inst_id, self.car1_id, "2026-12-22", "10:00"
            )
            self.assertTrue(res["ok"])
            lid = res["lesson"]["id"]
            # Exactly 3h00m before start -> cancelled (restored)
            c_res = rules.cancel_lesson(
                conn, self.staff_id, lid, now=datetime(2026, 12, 22, 7, 0, tzinfo=rules.IST)
            )
            self.assertTrue(c_res["ok"])
            self.assertEqual(c_res["lesson"]["status"], "cancelled")
        finally:
            conn.close()

    def test_item2_register_applicant_bad_base64_signature_returns_400(self):
        conn = db.get_db(self.db_path)
        try:
            two_wheeler = conn.execute(
                "SELECT id FROM courses WHERE name = 'Two-Wheeler'"
            ).fetchone()["id"]
            res = rules.register_applicant(
                conn,
                name="Test Bad Sig",
                phone="9000011223",
                password="secret",
                role="learner",
                course_id=two_wheeler,
                consent_accepted=True,
                signature_data="data:image/png;base64,!!!not-valid-base64!!!",
                uploads_dir=Path(self.tmpdir.name) / "uploads",
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], 400)
            user_row = conn.execute("SELECT id FROM users WHERE phone = '9000011223'").fetchone()
            self.assertIsNone(user_row)
        finally:
            conn.close()

    def test_item3_enrol_page_non_integer_enquiry_id_returns_400(self):
        helpers.login_as(self.client, "OPEN-STAFF-1")
        conn = db.get_db(self.db_path)
        try:
            course_id = conn.execute("SELECT id FROM courses LIMIT 1").fetchone()["id"]
        finally:
            conn.close()
        resp = self.client.post(
            "/enrol",
            data={
                "name": "Bad Enquiry Learner",
                "phone": "9000099111",
                "course_id": str(course_id),
                "enquiry_id": "not-an-int",
            },
        )
        self.assertEqual(resp.status_code, 400)
        html = resp.get_data(as_text=True)
        self.assertIn("Bad Enquiry Learner", html)
        self.assertIn("Invalid enquiry", html)

    def test_item4_booking_date_lesson_type_restriction_and_learner_self_overlap(self):
        conn = db.get_db(self.db_path)
        try:
            other_inst = conn.execute(
                "SELECT id FROM users WHERE role = 'instructor' AND id != ? ORDER BY id LIMIT 1",
                (self.inst_id,),
            ).fetchone()["id"]
            car2_id = conn.execute(
                "SELECT id FROM vehicles WHERE vehicle_type = 'car' AND id != ? ORDER BY id LIMIT 1",
                (self.car1_id,),
            ).fetchone()["id"]
            for iid in (self.inst_id, other_inst):
                conn.execute(
                    "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, '2026-12-23', 'morning')",
                    (iid,),
                )
            conn.commit()

            # Bad date -> 400 (book_lesson, move_lesson, book_trial_from_enquiry)
            bad_date = rules.book_lesson(
                conn, self.staff_id, self.learner1_id, self.inst_id, self.car1_id, "2026-99-99", "08:00"
            )
            self.assertFalse(bad_date["ok"])
            self.assertEqual(bad_date["status"], 400)

            # Invalid lesson_type -> 400
            bad_type = rules.book_lesson(
                conn, self.staff_id, self.learner1_id, self.inst_id, self.car1_id, "2026-12-23", "08:00",
                lesson_type="invalid_type",
            )
            self.assertFalse(bad_type["ok"])
            self.assertEqual(bad_type["status"], 400)

            # Refresher lesson_type on counted Car Learner -> 400/409 rejected
            wrong_type = rules.book_lesson(
                conn, self.staff_id, self.learner1_id, self.inst_id, self.car1_id, "2026-12-23", "08:00",
                lesson_type="refresher",
            )
            self.assertFalse(wrong_type["ok"])
            self.assertIn(wrong_type["status"], (400, 409))

            # Learner self-overlap: book slot 08:00 with inst1/car1, then try same learner at 08:15 with other_inst/car2 -> 409
            ok_book = rules.book_lesson(
                conn, self.staff_id, self.learner1_id, self.inst_id, self.car1_id, "2026-12-23", "08:00"
            )
            self.assertTrue(ok_book["ok"])
            self_overlap = rules.book_lesson(
                conn, self.staff_id, self.learner1_id, other_inst, car2_id, "2026-12-23", "08:15"
            )
            self.assertFalse(self_overlap["ok"])
            self.assertEqual(self_overlap["status"], 409)

            # Book second lesson for same learner at 10:00, then try moving it onto 08:15 -> 409 self-overlap; bad move date -> 400
            ok_book2 = rules.book_lesson(
                conn, self.staff_id, self.learner1_id, other_inst, car2_id, "2026-12-23", "10:00"
            )
            self.assertTrue(ok_book2["ok"])
            bad_move_date = rules.move_lesson(
                conn, self.staff_id, ok_book2["lesson"]["id"], "bad-date", "09:00"
            )
            self.assertFalse(bad_move_date["ok"])
            self.assertEqual(bad_move_date["status"], 400)
            move_overlap = rules.move_lesson(
                conn, self.staff_id, ok_book2["lesson"]["id"], "2026-12-23", "08:15"
            )
            self.assertFalse(move_overlap["ok"])
            self.assertEqual(move_overlap["status"], 409)

            # Trial booking bad date -> 400
            enq = rules.create_enquiry(conn, self.staff_id, "Trial Date Check", "9000012345", "call", "Car Learner")["enquiry"]
            car_course_id = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
            bad_trial = rules.book_trial_from_enquiry(
                conn, self.staff_id, enq["id"], car_course_id, other_inst, car2_id, "not-a-date", "09:00"
            )
            self.assertFalse(bad_trial["ok"])
            self.assertEqual(bad_trial["status"], 400)
        finally:
            conn.close()

    def test_item5_vehicle_block_and_challan_validation_and_multiple_matches(self):
        conn = db.get_db(self.db_path)
        try:
            # Vehicle papers bad date -> 400
            bad_papers = rules.update_vehicle_papers(
                conn, self.staff_id, self.car1_id, insurance_expiry="bad-date"
            )
            self.assertFalse(bad_papers["ok"])
            self.assertEqual(bad_papers["status"], 400)

            # Breakdown bad date / time -> 400
            bad_bd = rules.report_vehicle_breakdown(
                conn, self.staff_id, self.car1_id, "bad-date", "99:99"
            )
            self.assertFalse(bad_bd["ok"])
            self.assertEqual(bad_bd["status"], 400)

            # Block bad date -> 400, nonexistent instructor -> 404
            bad_blk_date = rules.add_instructor_block(
                conn, self.staff_id, self.inst_id, "bad-date", "11:00", "unavailable"
            )
            self.assertFalse(bad_blk_date["ok"])
            self.assertEqual(bad_blk_date["status"], 400)
            bad_blk_inst = rules.add_instructor_block(
                conn, self.staff_id, 999999, "2026-12-24", "11:00", "unavailable"
            )
            self.assertFalse(bad_blk_inst["ok"])
            self.assertEqual(bad_blk_inst["status"], 404)

            # Challan bad date / nonexistent vehicle -> 400 / 404
            bad_ch_date = rules.match_and_record_challan(
                conn, self.staff_id, self.car1_id, "bad-date", "10:15", 50000
            )
            self.assertFalse(bad_ch_date["ok"])
            self.assertEqual(bad_ch_date["status"], 400)
            bad_ch_veh = rules.match_and_record_challan(
                conn, self.staff_id, 999999, "2026-12-24", "10:15", 50000
            )
            self.assertFalse(bad_ch_veh["ok"])
            self.assertEqual(bad_ch_veh["status"], 404)

            # Challan ignores cancelled_late and flags multiple booked/completed matches
            conn.execute(
                "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, '2026-12-24', 'morning')",
                (self.inst_id,),
            )
            l_late = rules.book_lesson(
                conn, self.staff_id, self.learner1_id, self.inst_id, self.car1_id, "2026-12-24", "08:00"
            )["lesson"]["id"]
            rules.cancel_lesson(
                conn, self.staff_id, l_late, now=datetime(2026, 12, 24, 7, 30, tzinfo=rules.IST)
            )
            ch_late = rules.match_and_record_challan(
                conn, self.staff_id, self.car1_id, "2026-12-24", "08:15", 50000
            )
            self.assertTrue(ch_late["ok"])
            self.assertEqual(ch_late["match_status"], "no match")

            # Multiple overlapping booked/completed lessons on same vehicle/time (inserted directly to simulate legacy/corrupt overlap)
            other_inst = conn.execute(
                "SELECT id FROM users WHERE role = 'instructor' AND id != ? ORDER BY id LIMIT 1",
                (self.inst_id,),
            ).fetchone()["id"]
            conn.execute(
                "INSERT INTO lessons (learner_id, instructor_id, vehicle_id, lesson_type, lesson_date, start_time, end_time, status) VALUES (?, ?, ?, 'driving', '2026-12-24', '09:00', '09:45', 'booked')",
                (self.learner1_id, self.inst_id, self.car1_id),
            )
            conn.execute(
                "INSERT INTO lessons (learner_id, instructor_id, vehicle_id, lesson_type, lesson_date, start_time, end_time, status) VALUES (?, ?, ?, 'driving', '2026-12-24', '09:00', '09:45', 'completed')",
                (self.learner2_id, other_inst, self.car1_id),
            )
            conn.commit()
            ch_multi = rules.match_and_record_challan(
                conn, self.staff_id, self.car1_id, "2026-12-24", "09:15", 50000
            )
            self.assertTrue(ch_multi["ok"])
            self.assertEqual(ch_multi["match_status"], "multiple")
            self.assertTrue(ch_multi["flagged_for_owner"])
            self.assertEqual(len(ch_multi["matches"]), 2)
        finally:
            conn.close()

        helpers.login_as(self.client, "OPEN-OWNER-1")
        rto_html = self.client.get("/rto").get_data(as_text=True)
        self.assertIn("Multiple matches", rto_html)

    def test_item6_get_payload_invalid_json_and_ratings_type_check(self):
        # Empty / malformed / non-dict JSON on POST routes must return 400 JSON, never 500
        helpers.login_as(self.client, "OPEN-STAFF-1")
        r_empty = self.client.post("/lessons", data="", content_type="application/json")
        self.assertEqual(r_empty.status_code, 400)
        r_list = self.client.post("/lessons", json=["not", "a", "dict"])
        self.assertEqual(r_list.status_code, 400)
        r_login_list = self.client.post("/login", json=[1, 2, 3])
        self.assertEqual(r_login_list.status_code, 400)

        # Non-dict ratings in save_skill_notes must return 400, never AttributeError 500
        conn = db.get_db(self.db_path)
        try:
            conn.execute(
                "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, '2026-12-25', 'morning')",
                (self.inst_id,),
            )
            lid = rules.book_lesson(
                conn, self.staff_id, self.learner1_id, self.inst_id, self.car1_id, "2026-12-25", "08:00"
            )["lesson"]["id"]
            rules.complete_lesson(conn, self.staff_id, lid)
            bad_ratings = rules.save_skill_notes(
                conn, self.staff_id, lid, "Good", ratings=["bad"]
            )
            self.assertFalse(bad_ratings["ok"])
            self.assertEqual(bad_ratings["status"], 400)
        finally:
            conn.close()

        r_bad_rat = self.client.post(
            f"/lessons/{lid}/notes",
            json={"skill_notes": "Good", "ratings": ["bad"]},
        )
        self.assertEqual(r_bad_rat.status_code, 400)

    def test_item7_malformed_query_param_dates_and_months_never_500(self):
        helpers.login_as(self.client, "OPEN-OWNER-1")
        for url in (
            "/owner?period=month&month=bad-month",
            "/owner/reports?period=month&month=2026-99",
            "/vehicles?today=not-a-date",
        ):
            resp = self.client.get(url)
            self.assertIn(resp.status_code, (200, 400), f"{url} returned {resp.status_code}")

        helpers.login_as(self.client, "OPEN-STAFF-1")
        for url in (
            "/reminders?today=not-a-date",
            "/calendar?view=week&date=not-a-date",
            "/bookings?date=not-a-date",
        ):
            resp = self.client.get(url)
            self.assertIn(resp.status_code, (200, 400), f"{url} returned {resp.status_code}")

    def test_item8_challan_route_uses_to_paise_no_float(self):
        import ast

        owner_src = (Path(__file__).resolve().parent.parent / "routes" / "owner.py").read_text(encoding="utf-8")
        tree = ast.parse(owner_src)
        float_calls = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "float"
        ]
        self.assertEqual(float_calls, [], f"routes/owner.py still calls float() at lines {float_calls}")

        helpers.login_as(self.client, "OPEN-STAFF-1")
        for bad_amt in ("", "NaN", "inf", "abc", "-50"):
            resp = self.client.post(
                "/challans",
                data={
                    "vehicle_id": str(self.car1_id),
                    "amount": bad_amt,
                    "challan_date": "2026-12-19",
                    "challan_time": "10:00",
                },
            )
            self.assertEqual(resp.status_code, 400, f"amount={bad_amt!r} returned {resp.status_code}")

        ok_resp = self.client.post(
            "/challans",
            json={
                "vehicle_id": self.car1_id,
                "amount": "19.99",
                "challan_date": "2026-12-19",
                "challan_time": "10:00",
            },
        )
        self.assertEqual(ok_resp.status_code, 200)
        conn = db.get_db(self.db_path)
        try:
            amt = conn.execute("SELECT amount_paise FROM challans ORDER BY id DESC LIMIT 1").fetchone()["amount_paise"]
            self.assertEqual(amt, 1999)
        finally:
            conn.close()

    def test_item9_csrf_protection_cookie_flags_and_form_dict_strips_password(self):
        import re

        # 1. Cookie flags and form_dict password stripping
        self.assertTrue(self.app.config.get("SESSION_COOKIE_HTTPONLY"))
        self.assertEqual(self.app.config.get("SESSION_COOKIE_SAMESITE"), "Lax")
        import utils
        cleaned = utils.form_dict({"name": "Alice", "password": "my-secret-password"})
        self.assertEqual(cleaned.get("name"), "Alice")
        self.assertNotIn("password", cleaned)

        # 2. Every <form method="post"> in templates/*.html includes csrf_token
        tmpl_dir = Path(__file__).resolve().parent.parent / "templates"
        for tmpl in sorted(tmpl_dir.glob("*.html")):
            txt = tmpl.read_text(encoding="utf-8")
            post_forms = re.findall(r'<form\b[^>]*method=["\']post["\'][^>]*>(.*?)</form>', txt, re.I | re.S)
            for idx, body in enumerate(post_forms):
                self.assertIn(
                    "csrf_token",
                    body,
                    f"{tmpl.name} POST form #{idx + 1} is missing csrf_token",
                )

        # 3. Live CSRF enforcement when testing=False
        live_app = create_app(db_path=self.db_path, testing=False)
        live_client = live_app.test_client()
        no_tok = live_client.post("/login", data={"phone": "OPEN-OWNER-1", "password": config.DEMO_PASSWORD})
        self.assertEqual(no_tok.status_code, 403)

        bad_tok = live_client.post(
            "/login",
            data={"phone": "OPEN-OWNER-1", "password": config.DEMO_PASSWORD, "csrf_token": "bogus"},
        )
        self.assertEqual(bad_tok.status_code, 403)

        login_html = live_client.get("/login").get_data(as_text=True)
        m = re.search(r'name="csrf_token"\s+value="([^"]+)"', login_html)
        self.assertIsNotNone(m)
        ok_resp = live_client.post(
            "/login",
            data={"phone": "OPEN-OWNER-1", "password": config.DEMO_PASSWORD, "csrf_token": m.group(1)},
        )
        self.assertEqual(ok_resp.status_code, 302)

    def test_item10_upload_magic_bytes_doc_type_nosniff_and_path_containment(self):
        import base64
        import io

        tiny_png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        )
        helpers.login_as(self.client, "OPEN-STAFF-1")

        # 1. Invalid doc_type -> 400
        bad_dt = self.client.post(
            f"/learners/{self.learner1_id}/documents",
            data={"doc_type": "Executable", "file": (io.BytesIO(tiny_png), "id.png")},
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(bad_dt.status_code, 400)

        # 2. Disguised HTML with .png extension (invalid magic bytes) -> 400
        bad_magic = self.client.post(
            f"/learners/{self.learner1_id}/documents",
            data={"doc_type": "ID Proof", "file": (io.BytesIO(b"<script>alert(1)</script>"), "fake.png")},
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(bad_magic.status_code, 400)

        # 3. Valid PDF magic bytes -> 200, download has nosniff & attachment
        ok_pdf = self.client.post(
            f"/learners/{self.learner1_id}/documents",
            data={"doc_type": "ID Proof", "file": (io.BytesIO(b"%PDF-1.4\n%fake"), "id.pdf")},
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(ok_pdf.status_code, 200)
        doc_id = ok_pdf.get_json()["document"]["id"]
        dl = self.client.get(f"/documents/{doc_id}/file")
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("attachment", dl.headers.get("Content-Disposition", ""))
        dl.close()

        # 4. Path traversal in DB file_path must be blocked with 403
        conn = db.get_db(self.db_path)
        try:
            conn.execute(
                "INSERT INTO learner_documents (learner_id, doc_type, file_path, uploaded_at) VALUES (?, 'ID Proof', '../../app.py', '2026-12-19T10:00:00')",
                (self.learner1_id,),
            )
            trav_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.commit()
        finally:
            conn.close()
        trav_resp = self.client.get(f"/documents/{trav_id}/file")
        self.assertEqual(trav_resp.status_code, 403)

    def test_item11_role_required_checks_approval_startup_warning_and_random_enrol_password(self):
        # 1. Startup warning when DEMO_LOGINS_ENABLED is on and testing=False
        with self.assertLogs("app", level="WARNING") as cm:
            create_app(db_path=self.db_path, testing=False, demo_logins_enabled=True)
        self.assertTrue(any("DEMO_LOGINS_ENABLED" in msg for msg in cm.output))

        # 2. role_required blocks user whose approval_status becomes rejected/pending after login
        helpers.login_as(self.client, "OPEN-STAFF-1")
        self.assertEqual(self.client.get("/enrol").status_code, 200)
        conn = db.get_db(self.db_path)
        try:
            conn.execute("UPDATE users SET approval_status = 'rejected' WHERE id = ?", (self.staff_id,))
            conn.commit()
        finally:
            conn.close()
        blocked = self.client.get("/enrol")
        self.assertEqual(blocked.status_code, 403)
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

        # Restore staff approval for next check
        conn = db.get_db(self.db_path)
        try:
            conn.execute("UPDATE users SET approval_status = 'approved' WHERE id = ?", (self.staff_id,))
            course_id = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
            conn.commit()
        finally:
            conn.close()

        # 3. Blank password on /enrol generates random password shown once (not DEMO_PASSWORD)
        helpers.login_as(self.client, "OPEN-STAFF-1")
        enrol_resp = self.client.post(
            "/enrol",
            data={
                "name": "Temp Pass Learner",
                "phone": "9000088776",
                "course_id": str(course_id),
                "password": "",
            },
            follow_redirects=True,
        )
        self.assertEqual(enrol_resp.status_code, 200)
        enrol_html = enrol_resp.get_data(as_text=True)
        self.assertIn("Temporary password (shown once):", enrol_html)
        import re
        m = re.search(r"Temporary password \(shown once\):\s*([^\s<]+)", enrol_html)
        self.assertIsNotNone(m)
        gen_pw = m.group(1)
        self.assertNotEqual(gen_pw, config.DEMO_PASSWORD)

        # New learner can log in with generated password, not DEMO_PASSWORD
        self.client.post("/logout")
        bad_login = helpers.login_as(self.client, "9000088776", password=config.DEMO_PASSWORD)
        self.assertEqual(bad_login.status_code, 401)
        good_login = helpers.login_as(self.client, "9000088776", password=gen_pw)
        self.assertEqual(good_login.status_code, 302)

    def test_item12_form_error_fixes_p5_07_to_p5_09(self):
        # P5-07: missing course_id for learner -> 400; has_existing_ll=yes keeps ll-fields visible and separates ll_issue_date error
        r_no_course = self.client.post(
            "/register",
            data={"name": "No Course", "phone": "9000055111", "password": "pw", "role": "learner", "course_id": ""},
        )
        self.assertEqual(r_no_course.status_code, 400)
        self.assertIn("Please select a course", r_no_course.get_data(as_text=True))

        conn = db.get_db(self.db_path)
        try:
            car_cid = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
        finally:
            conn.close()
        r_ll = self.client.post(
            "/register",
            data={
                "name": "LL Check",
                "phone": "9000055112",
                "password": "pw",
                "role": "learner",
                "course_id": str(car_cid),
                "has_existing_ll": "yes",
                "ll_number": "MH12-TEMP-01",
                "ll_issue_date": "",
            },
        )
        self.assertEqual(r_ll.status_code, 400)
        ll_html = r_ll.get_data(as_text=True)
        self.assertNotIn("ll-fields d-none", ll_html)
        self.assertIn("MH12-TEMP-01", ll_html)
        sig_js = (Path(__file__).resolve().parent.parent / "static" / "js" / "signature.js").read_text(encoding="utf-8")
        self.assertIn("has_existing_ll", sig_js)

        # P5-08: courses blank/bad decimal, payments bad decimal without ConversionSyntax, RTO duplicate LL error_field
        helpers.login_as(self.client, "OPEN-OWNER-1")
        bad_course = self.client.post(
            "/courses",
            data={"course_id": str(car_cid), "fee_rupees": "", "extra_rupees": "450"},
        )
        self.assertEqual(bad_course.status_code, 400)
        self.assertNotIn("ConversionSyntax", bad_course.get_data(as_text=True))
        self.assertIn("is-invalid", bad_course.get_data(as_text=True))

        helpers.login_as(self.client, "OPEN-STAFF-1")
        bad_pay = self.client.post(
            "/payments",
            data={
                "learner_id": str(self.learner1_id),
                "school_fee": "abc",
                "govt_rto_fee": "0",
                "amount_paid": "100",
                "method": "cash",
                "paid_date": "2026-12-19",
            },
        )
        self.assertEqual(bad_pay.status_code, 400)
        pay_html = bad_pay.get_data(as_text=True)
        self.assertNotIn("ConversionSyntax", pay_html)
        self.assertIn('name="school_fee"', pay_html)

        # P5-09: HTML POST to /lessons for another learner returns HTML 403, not JSON
        helpers.login_as(self.client, "OPEN-OWNER-1")
        # Create a learner login via enrol to test learner HTML 403
        self.client.post(
            "/enrol",
            data={"name": "HTML Forbidden Test", "phone": "9000055999", "course_id": str(car_cid), "password": "pw1"},
        )
        self.client.post("/logout")
        helpers.login_as(self.client, "9000055999", password="pw1")
        html_403 = self.client.post(
            "/lessons",
            data={
                "learner_id": str(self.learner1_id),
                "instructor_id": str(self.inst_id),
                "vehicle_id": str(self.car1_id),
                "lesson_date": "2026-12-26",
                "start_time": "08:00",
            },
            headers={"Accept": "text/html"},
        )
        self.assertEqual(html_403.status_code, 403)
        self.assertNotEqual(html_403.mimetype, "application/json")
