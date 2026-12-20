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
            self.app = create_app(db_path=self.db_path, testing=True)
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
