import base64
import io
import re
import tempfile
import unittest
from pathlib import Path

import db
import seed
from app import create_app

TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
SIG_DATA_URL = "data:image/png;base64," + base64.b64encode(TINY_PNG).decode("ascii")


class TestGroup1RegistrationAndApproval(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_group1.db"
        self.uploads_dir = Path(self.tmpdir.name) / "uploads"
        seed.seed_db(self.db_path)
        self.app = create_app(db_path=self.db_path, testing=True, uploads_dir=self.uploads_dir)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _course_ids(self):
        conn = db.get_db(self.db_path)
        try:
            return {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM courses").fetchall()}
        finally:
            conn.close()

    def test_req_reg_03_fixed_course_fees_and_two_wheeler_rename(self):
        """GAP-02 / D-48 / D-52: exact fees in paise and 'Two-Wheeler' name."""
        conn = db.get_db(self.db_path)
        try:
            courses = {r["name"]: dict(r) for r in conn.execute("SELECT * FROM courses").fetchall()}
        finally:
            conn.close()

        self.assertNotIn("Scooter Learner", courses)
        self.assertIn("Two-Wheeler", courses)
        self.assertEqual(courses["Two-Wheeler"]["fee_paise"], 350000)
        self.assertEqual(courses["Two-Wheeler"]["total_lessons"], 10)
        self.assertEqual(courses["Two-Wheeler"]["lesson_minutes"], 30)
        self.assertEqual(courses["Car Learner"]["fee_paise"], 750000)
        self.assertEqual(courses["Car Learner"]["total_lessons"], 20)
        self.assertEqual(courses["Car Learner"]["lesson_minutes"], 45)
        self.assertEqual(courses["Car + Licence"]["fee_paise"], 1050000)
        self.assertEqual(courses["Car + Licence"]["total_lessons"], 20)
        self.assertEqual(courses["Car + Licence"]["lesson_minutes"], 45)
        self.assertEqual(courses["Refresher"]["fee_paise"], 70000)
        self.assertIsNone(courses["Refresher"]["total_lessons"])
        self.assertEqual(courses["Refresher"]["lesson_minutes"], 60)

        html = self.client.get("/register").get_data(as_text=True)
        self.assertIn("Two-Wheeler", html)
        self.assertNotIn("Scooter Learner", html)
        self.assertIn("₹3500.00", html)
        self.assertIn("₹7500.00", html)
        self.assertIn("₹10500.00", html)
        self.assertIn("₹700.00", html)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))

    def test_req_reg_04_full_fields_ll_consent_lock_and_d49_rules(self):
        """GAP-01 / D-49: full registration fields, LL conditional validation, consent lock."""
        cids = self._course_ids()
        page_html = self.client.get("/register").get_data(as_text=True)
        for field_name in (
            "pickup_address",
            "guardian_name",
            "guardian_phone",
            "preferred_vehicle_type",
            "preferred_time_window",
            "has_existing_ll",
            "ll_number",
            "ll_issue_date",
            "consent_accepted",
        ):
            self.assertIn(f'name="{field_name}"', page_html, f"Missing field {field_name}")

        # Two-Wheeler requires signature and consent even though docs are optional (D-49)
        tw_no_sig = self.client.post(
            "/register",
            data={
                "name": "TW No Sig",
                "phone": "OPEN-TW-NOSIG",
                "password": "pw123",
                "role": "learner",
                "course_id": cids["Two-Wheeler"],
                "pickup_address": "OPEN Lane 1",
                "preferred_vehicle_type": "scooter",
                "preferred_time_window": "morning",
                "has_existing_ll": "no",
                "consent_accepted": "1",
            },
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(tw_no_sig.status_code, 409)

        # Missing consent -> 409
        no_consent = self.client.post(
            "/register",
            data={
                "name": "TW No Consent",
                "phone": "OPEN-TW-NOCON",
                "password": "pw123",
                "role": "learner",
                "course_id": cids["Two-Wheeler"],
                "pickup_address": "OPEN Lane 1",
                "preferred_vehicle_type": "scooter",
                "preferred_time_window": "morning",
                "has_existing_ll": "no",
                "signature_data": SIG_DATA_URL,
            },
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(no_consent.status_code, 409)

        # Existing LL = yes without LL number / issue date -> 409
        bad_ll = self.client.post(
            "/register",
            data={
                "name": "LL Missing",
                "phone": "OPEN-LL-MISS",
                "password": "pw123",
                "role": "learner",
                "course_id": cids["Two-Wheeler"],
                "pickup_address": "OPEN Lane 1",
                "preferred_vehicle_type": "scooter",
                "preferred_time_window": "morning",
                "has_existing_ll": "yes",
                "signature_data": SIG_DATA_URL,
                "consent_accepted": "1",
            },
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(bad_ll.status_code, 409)

        # Complete Car Learner registration persists all fields, locks enrolment, logs activity
        ok = self.client.post(
            "/register",
            data={
                "name": "Full Applicant (OPEN)",
                "phone": "OPEN-FULL-01",
                "password": "pw123",
                "role": "learner",
                "course_id": cids["Car Learner"],
                "pickup_address": "OPEN Road 42",
                "guardian_name": "OPEN Guardian",
                "guardian_phone": "OPEN-G-01",
                "preferred_vehicle_type": "car",
                "preferred_time_window": "evening",
                "prefer_female_instructor": "1",
                "has_existing_ll": "yes",
                "ll_number": "OPEN-LL-99",
                "ll_issue_date": "2026-11-01",
                "id_proof": (io.BytesIO(TINY_PNG), "id.png"),
                "address_proof": (io.BytesIO(TINY_PNG), "addr.png"),
                "photo": (io.BytesIO(TINY_PNG), "photo.png"),
                "signature_data": SIG_DATA_URL,
                "consent_accepted": "1",
            },
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(ok.status_code, 200)
        learner_id = ok.get_json()["learner_id"]

        conn = db.get_db(self.db_path)
        try:
            row = dict(conn.execute("SELECT * FROM learners WHERE id = ?", (learner_id,)).fetchone())
            self.assertEqual(row["pickup_address"], "OPEN Road 42")
            self.assertEqual(row["guardian_name"], "OPEN Guardian")
            self.assertEqual(row["guardian_phone"], "OPEN-G-01")
            self.assertEqual(row["preferred_vehicle_type"], "car")
            self.assertEqual(row["preferred_time_window"], "evening")
            self.assertEqual(row["prefer_female_instructor"], 1)
            self.assertEqual(row["has_existing_ll"], 1)
            self.assertEqual(row["ll_number"], "OPEN-LL-99")
            self.assertEqual(row["ll_issue_date"], "2026-11-01")
            self.assertEqual(row["consent_accepted"], 1)
            self.assertIsNotNone(row["consent_accepted_at"])
            self.assertEqual(row["enrolment_locked"], 1)
            logs = conn.execute(
                "SELECT COUNT(*) FROM activity_logs WHERE action = 'register_learner'"
            ).fetchone()[0]
            self.assertEqual(logs, 1)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
