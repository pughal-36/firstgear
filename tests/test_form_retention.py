import tempfile
import unittest
from pathlib import Path

from flask import render_template_string

import app as app_module
import seed_demo


class TestFormRetention(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_forms.db"
        seed_demo.seed_demo_db(self.db_path)
        self.app = app_module.create_app(db_path=self.db_path, testing=True, demo_logins_enabled=True)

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


if __name__ == "__main__":
    unittest.main()
