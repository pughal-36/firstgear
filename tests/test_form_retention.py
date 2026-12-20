import io
import re
import tempfile
import unittest
from pathlib import Path

from flask import render_template_string

import app as app_module
import config
import db
import rules
import seed_demo
from tests import helpers


SIG_DATA_URL = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


class TestFormRetention(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_forms.db"
        helpers.seed_legacy_demo_db(self.db_path)
        self.app = app_module.create_app(db_path=self.db_path, testing=True, demo_logins_enabled=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_shared_form_helper_and_macros(self):
        with self.app.test_request_context("/login"):
            html, status = app_module._render_form_error(
                "login.html",
                {"phone": "OPEN-HELPER-1"},
                "Invalid phone number",
                error_field="phone",
                has_files=True,
                demo_logins_enabled=False,
                demo_roles=[],
            )
            self.assertEqual(status, 400)
            self.assertIn("Invalid phone number", html)

            macro_html = render_template_string(
                """
                {% import '_form_helpers.html' as fh %}
                <input name="phone" class="form-control{{ fh.invalid_cls(field_errors, 'phone') }}" value="{{ fh.val(form_data, 'phone') }}">
                <input type="checkbox" name="agree"{{ fh.checked(form_data, 'agree') }}>
                {{ fh.field_error(field_errors, 'phone') }}
                {{ fh.form_alerts(error, file_notice) }}
                """,
                form_data={"phone": "OPEN-X", "agree": "1"},
                field_errors={"phone": "Bad phone"},
                error="Bad phone",
                file_notice="Please reattach your files.",
            )
            self.assertIn('value="OPEN-X"', macro_html)
            self.assertIn("checked", macro_html)
            self.assertIn("is-invalid", macro_html)
            self.assertIn("Bad phone", macro_html)
            self.assertIn("Please reattach your files.", macro_html)

        with self.assertRaises(ValueError):
            app_module._safe_int({"course_id": "abc"}, "course_id")

    def _login(self, phone, password=None):
        return self.client.post(
            "/login",
            data={"phone": phone, "password": password or config.DEMO_PASSWORD},
        )

    def _assert_offline_html(self, resp):
        html = resp.get_data(as_text=True)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))
        return html

    def test_login_keeps_phone_on_auth_error(self):
        resp = self.client.post("/login", data={"phone": "OPEN-OWNER-1", "password": "wrong"})
        self.assertEqual(resp.status_code, 401)
        html = self._assert_offline_html(resp)
        self.assertIn('value="OPEN-OWNER-1"', html)
        self.assertIn("Invalid phone or password", html)

    def test_register_retention_and_signature_ll_error(self):
        conn = db.get_db(self.db_path)
        try:
            car_id = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
        finally:
            conn.close()

        resp = self.client.post(
            "/register",
            data={
                "name": "Test Learner",
                "phone": "OPEN-RET-REG1",
                "password": "pw123",
                "role": "learner",
                "gender": "female",
                "pickup_address": "12 MG Road (OPEN)",
                "guardian_name": "Guardian X (OPEN)",
                "guardian_phone": "OPEN-GUARD-X",
                "preferred_vehicle_type": "car",
                "prefer_female_instructor": "1",
                "course_id": str(car_id),
                "has_existing_ll": "yes",
                "ll_issue_date": "2026-12-01",
                "signature_data": SIG_DATA_URL,
                "consent_accepted": "1",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 400)
        html = resp.get_data(as_text=True)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))
        self.assertIn("Test Learner", html)
        self.assertIn("OPEN-RET-REG1", html)
        self.assertIn("12 MG Road (OPEN)", html)
        self.assertIn("Guardian X (OPEN)", html)
        self.assertIn(SIG_DATA_URL, html)
        self.assertIn("Please reattach your files", html)
        self.assertIn("LL number and issue date are required", html)

        js_src = (Path(config.BASE_DIR) / "static" / "js" / "signature.js").read_text(encoding="utf-8")
        self.assertIn("data:image/", js_src)
        self.assertIn("savedImg", js_src)

    def test_staff_retention_on_error(self):
        self._login("OPEN-OWNER-1")
        resp = self.client.post(
            "/staff",
            data={
                "name": "Sticky Staff (OPEN)",
                "phone": "OPEN-INST-01",
                "password": "pw123",
                "role": "instructor",
                "gender": "female",
                "hourly_rate": "450",
            },
        )
        self.assertEqual(resp.status_code, 400)
        html = self._assert_offline_html(resp)
        self.assertIn("Sticky Staff (OPEN)", html)
        self.assertIn("OPEN-INST-01", html)
        self.assertIn('value="450"', html)
        self.assertIn("already registered", html)

    def test_enquiries_retention_on_error(self):
        self._login("OPEN-STAFF-1")
        resp = self.client.post(
            "/enquiries",
            data={
                "name": "Sticky Enquiry (OPEN)",
                "phone": "OPEN-ENQ-ST1",
                "source": "bad-source",
                "interest": "Car + Licence",
            },
        )
        self.assertEqual(resp.status_code, 400)
        html = self._assert_offline_html(resp)
        self.assertIn("Sticky Enquiry (OPEN)", html)
        self.assertIn("OPEN-ENQ-ST1", html)
        self.assertIn("Car + Licence", html)
        self.assertIn("Invalid enquiry source", html)

    def test_enrol_and_guardian_retention_on_error(self):
        self._login("OPEN-STAFF-1")
        resp = self.client.post(
            "/enrol",
            data={
                "name": "Sticky Enrol (OPEN)",
                "phone": "OPEN-STAFF-1",
                "course_id": "invalid-course",
                "prefer_female_instructor": "1",
            },
        )
        self.assertEqual(resp.status_code, 400)
        html = self._assert_offline_html(resp)
        self.assertIn("Sticky Enrol (OPEN)", html)
        self.assertIn("OPEN-STAFF-1", html)
        self.assertIn("Invalid", html)

    def test_documents_and_signature_retention_on_error(self):
        self._login("OPEN-STAFF-1")
        conn = db.get_db(self.db_path)
        try:
            lid = conn.execute("SELECT id FROM learners ORDER BY id LIMIT 1").fetchone()["id"]
        finally:
            conn.close()

        doc_resp = self.client.post(
            f"/learners/{lid}/documents",
            data={
                "doc_type": "Address Proof",
                "file": (io.BytesIO(b"bad"), "notes.txt"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(doc_resp.status_code, 400)
        doc_html = self._assert_offline_html(doc_resp)
        self.assertIn("Please reattach your files", doc_html)
        self.assertIn("Address Proof", doc_html)
        self.assertIn("PDF, JPG, and PNG", doc_html)

        sig_resp = self.client.post(
            f"/learners/{lid}/signature",
            data={"signature_data": "not-a-png-data-url"},
        )
        self.assertEqual(sig_resp.status_code, 400)
        sig_html = self._assert_offline_html(sig_resp)
        self.assertIn("not-a-png-data-url", sig_html)
        self.assertIn("Invalid PNG signature data", sig_html)

    def test_registrations_review_and_assign_retention_on_error(self):
        self._login("OPEN-STAFF-1")
        conn = db.get_db(self.db_path)
        try:
            pend_uid = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-PENDING-01'").fetchone()["id"]
            inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            fem_learner = conn.execute(
                "SELECT id FROM learners WHERE prefer_female_instructor = 1 LIMIT 1"
            ).fetchone()["id"]
            male_inst = conn.execute(
                "SELECT id FROM users WHERE role = 'instructor' AND gender = 'male' LIMIT 1"
            ).fetchone()["id"]
            cid = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
            conn.execute(
                "INSERT INTO learners (user_id, learner_code, access_code, application_no, course_id, total_lessons, remaining_lessons) VALUES (?, '9875', '654321', 'APP-2026-9875', ?, 20, 20)",
                (pend_uid, cid),
            )
            conn.commit()
        finally:
            conn.close()

        rev_resp = self.client.post(
            f"/registrations/{pend_uid}/review",
            data={
                "decision": "approved",
                "ll_verified": "1",
                "assigned_instructor_id": str(inst_id),
            },
        )
        self.assertEqual(rev_resp.status_code, 400)
        rev_html = self._assert_offline_html(rev_resp)
        self.assertIn("Documents must be verified", rev_html)

        assign_resp = self.client.post(
            f"/learners/{fem_learner}/assign-instructor",
            data={"instructor_id": str(male_inst)},
        )
        self.assertEqual(assign_resp.status_code, 400)
        assign_html = self._assert_offline_html(assign_resp)
        self.assertIn("Female instructor required", assign_html)

    def test_bookings_and_my_lessons_retention_on_error(self):
        conn = db.get_db(self.db_path)
        try:
            lid = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            veh_id = conn.execute("SELECT id FROM vehicles WHERE vehicle_type = 'car' ORDER BY id LIMIT 1").fetchone()["id"]
        finally:
            conn.close()

        self._login("OPEN-STAFF-1")
        resp = self.client.post(
            "/bookings",
            data={
                "learner_id": str(lid),
                "instructor_id": str(inst_id),
                "vehicle_id": str(veh_id),
                "lesson_date": config.DEMO_DATE,
                "start_time": "05:00",
                "lesson_type": "extra",
            },
        )
        self.assertEqual(resp.status_code, 400)
        html = self._assert_offline_html(resp)
        self.assertIn('value="05:00"', html)
        self.assertIn("07:00 to 16:30", html)
        self.client.post("/logout")

        self._login("OPEN-LEARNER-01")
        l_resp = self.client.post(
            "/my/lessons/book",
            data={
                "instructor_id": str(inst_id),
                "vehicle_id": str(veh_id),
                "lesson_date": config.DEMO_DATE,
                "start_time": "05:15",
                "lesson_type": "driving",
            },
        )
        self.assertEqual(l_resp.status_code, 400)
        l_html = self._assert_offline_html(l_resp)
        self.assertIn("07:00 to 16:30", l_html)

    def test_calendar_lunch_block_retention_on_error(self):
        self._login("OPEN-INST-01")
        conn = db.get_db(self.db_path)
        try:
            inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
        finally:
            conn.close()

        resp = self.client.post(
            "/calendar/blocks",
            data={
                "instructor_id": str(inst_id),
                "block_date": config.DEMO_DATE,
                "start_time": "19:30",
                "block_type": "lunch",
            },
        )
        self.assertEqual(resp.status_code, 400)
        html = self._assert_offline_html(resp)
        self.assertIn('value="19:30"', html)
        self.assertIn("07:00 to 16:30", html)

    def test_payments_retention_on_error(self):
        self._login("OPEN-STAFF-1")
        conn = db.get_db(self.db_path)
        try:
            lid = conn.execute("SELECT id FROM learners ORDER BY id LIMIT 1").fetchone()["id"]
        finally:
            conn.close()

        resp = self.client.post(
            "/payments",
            data={
                "learner_id": str(lid),
                "school_fee": "3500",
                "govt_rto_fee": "500",
                "amount_paid": "-10",
                "method": "upi",
                "paid_date": config.DEMO_DATE,
            },
        )
        self.assertEqual(resp.status_code, 400)
        html = self._assert_offline_html(resp)
        self.assertIn('value="3500"', html)
        self.assertIn('value="500"', html)
        self.assertIn('value="-10"', html)
        self.assertIn("negative", html.lower())

    def test_vehicles_breakdown_and_papers_retention_on_error(self):
        self._login("OPEN-STAFF-1")
        conn = db.get_db(self.db_path)
        try:
            car7 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 07'").fetchone()["id"]
            conn.execute("UPDATE vehicles SET status = 'maintenance', maintenance_reason = 'scheduled_service' WHERE vehicle_type = 'car' AND id != ?", (car7,))
            conn.commit()
        finally:
            conn.close()

        resp = self.client.post(
            f"/vehicles/{car7}/breakdown",
            data={
                "incident_date": config.DEMO_DATE,
                "incident_time": "07:00",
                "notes": "Clutch cable snapped (OPEN)",
            },
        )
        self.assertEqual(resp.status_code, 400)
        html = self._assert_offline_html(resp)
        self.assertIn("Clutch cable snapped (OPEN)", html)
        self.assertIn("backup vehicle", html.lower())

    def test_progress_skill_notes_retention_on_error(self):
        self._login("OPEN-INST-01")
        conn = db.get_db(self.db_path)
        try:
            les_id = conn.execute(
                "SELECT id FROM lessons WHERE status = 'completed' ORDER BY id LIMIT 1"
            ).fetchone()["id"]
        finally:
            conn.close()

        resp = self.client.post(
            f"/lessons/{les_id}/notes",
            data={
                "skill_notes": "Keep this note text (OPEN)",
                "rating_steering": "9",
            },
        )
        self.assertEqual(resp.status_code, 400)
        html = self._assert_offline_html(resp)
        self.assertIn("Keep this note text (OPEN)", html)
        self.assertIn("between 1 and 5", html)

    def test_assessments_retention_on_error(self):
        self._login("OPEN-LEARNER-01")
        resp = self.client.post(
            "/assessments",
            data={
                "lesson_id": "999999",
                "note": "Check parallel park (OPEN)",
            },
        )
        self.assertEqual(resp.status_code, 400)
        html = self._assert_offline_html(resp)
        self.assertIn("Check parallel park (OPEN)", html)
        self.assertIn("not found", html.lower())
        self.client.post("/logout")

        conn = db.get_db(self.db_path)
        try:
            lid = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            ar = rules.create_assessment_request(conn, lid, lid, None, "Closed test")
            rules.close_assessment_request(conn, staff_id, ar["assessment"]["id"], "Already done")
            ar_id = ar["assessment"]["id"]
        finally:
            conn.close()

        self._login("OPEN-STAFF-1")
        close_resp = self.client.post(
            f"/assessments/{ar_id}/close",
            data={"office_note": "Retest sticky note (OPEN)"},
        )
        self.assertEqual(close_resp.status_code, 400)
        close_html = self._assert_offline_html(close_resp)
        self.assertIn("already closed", close_html.lower())

    def test_demo_clock_and_rto_retention_on_error(self):
        self._login("OPEN-OWNER-1")
        clk_resp = self.client.post(
            "/demo-clock",
            data={"date": "2026-99-99", "time": "25:99"},
        )
        self.assertEqual(clk_resp.status_code, 400)
        clk_html = self._assert_offline_html(clk_resp)
        self.assertIn('value="2026-99-99"', clk_html)
        self.assertIn('value="25:99"', clk_html)
        self.assertIn("Invalid date or time", clk_html)

        conn = db.get_db(self.db_path)
        try:
            lid = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
        finally:
            conn.close()

        rto_resp = self.client.post(
            f"/learners/{lid}/stage",
            data={"stage": "passed", "ll_number": "OPEN-LL-STUCK"},
        )
        self.assertEqual(rto_resp.status_code, 400)
        rto_html = self._assert_offline_html(rto_resp)
        self.assertIn("OPEN-LL-STUCK", rto_html)
        self.assertIn("Invalid stage transition", rto_html)

        ch_resp = self.client.post(
            "/challans",
            data={"vehicle_id": "1", "challan_date": config.DEMO_DATE, "challan_time": "08:15", "amount": "abc"},
        )
        self.assertEqual(ch_resp.status_code, 400)
        ch_html = self._assert_offline_html(ch_resp)
        self.assertIn('value="abc"', ch_html)
        self.assertIn('value="08:15"', ch_html)


if __name__ == "__main__":
    unittest.main()
