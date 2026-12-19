import re
import tempfile
import unittest
from pathlib import Path

from flask import render_template_string

import app as app_module
import config
import db
import seed_demo


SIG_DATA_URL = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


class TestFormRetention(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_forms.db"
        seed_demo.seed_demo_db(self.db_path)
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
                "preferred_time_window": "evening",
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


if __name__ == "__main__":
    unittest.main()
