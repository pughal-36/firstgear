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


class TestRegistrationPlansAndDocs(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_reg_docs.db"
        self.uploads_dir = Path(self.tmpdir.name) / "uploads"
        seed.seed_db(self.db_path)
        conn = db.get_db(self.db_path)
        try:
            self.course_ids = {
                r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM courses").fetchall()
            }
        finally:
            conn.close()
        self.app = create_app(db_path=self.db_path, testing=True, uploads_dir=self.uploads_dir)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_reg_03_plan_table_shows_all_courses_with_rupee_fees(self):
        resp = self.client.get("/register")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        for name in ("Car Learner", "Car + Licence", "Two-Wheeler", "Refresher"):
            self.assertIn(name, html)
        self.assertIn("₹3500.00", html)
        self.assertIn("₹7500.00", html)
        self.assertIn("₹10500.00", html)
        self.assertIn("₹700.00", html)
        self.assertIn("signature.js", html)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))

    def test_req_reg_04_car_learner_requires_docs_and_signature(self):
        # Missing docs & signature -> 409 and no user inserted
        miss = self.client.post(
            "/register",
            data={
                "name": "Car Applicant",
                "phone": "OPEN-CAR-REG-1",
                "password": "pw123",
                "role": "learner",
                "course_id": self.course_ids["Car Learner"],
            },
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(miss.status_code, 409)
        self.assertIn("ID proof", miss.get_json()["error"])

        # Complete submission -> 200, user pending, 3 docs + signature saved
        ok = self.client.post(
            "/register",
            data={
                "name": "Car Applicant",
                "phone": "OPEN-CAR-REG-1",
                "password": "pw123",
                "role": "learner",
                "course_id": self.course_ids["Car Learner"],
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
            docs_cnt = conn.execute(
                "SELECT COUNT(*) FROM learner_documents WHERE learner_id = ?", (learner_id,)
            ).fetchone()[0]
            sig = conn.execute("SELECT signature_path FROM learners WHERE id = ?", (learner_id,)).fetchone()["signature_path"]
            self.assertEqual(docs_cnt, 3)
            self.assertIsNotNone(sig)
        finally:
            conn.close()

    def test_req_reg_04_refresher_needs_id_only_and_scooter_optional(self):
        # Refresher missing ID -> 409
        miss_ref = self.client.post(
            "/register",
            data={
                "name": "Ref Applicant",
                "phone": "OPEN-REF-REG-1",
                "password": "pw123",
                "role": "learner",
                "course_id": self.course_ids["Refresher"],
            },
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(miss_ref.status_code, 409)

        # Refresher with ID and consent -> 200 (D-49)
        ok_ref = self.client.post(
            "/register",
            data={
                "name": "Ref Applicant",
                "phone": "OPEN-REF-REG-1",
                "password": "pw123",
                "role": "learner",
                "course_id": self.course_ids["Refresher"],
                "id_proof": (io.BytesIO(TINY_PNG), "id.png"),
                "consent_accepted": "1",
            },
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(ok_ref.status_code, 200)

        # Two-Wheeler without docs, with signature + consent -> 200 (D-49)
        ok_sc = self.client.post(
            "/register",
            data={
                "name": "Scooter Applicant",
                "phone": "OPEN-SC-REG-1",
                "password": "pw123",
                "role": "learner",
                "course_id": self.course_ids["Two-Wheeler"],
                "preferred_vehicle_type": "scooter_gearless",
                "signature_data": SIG_DATA_URL,
                "consent_accepted": "1",
            },
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(ok_sc.status_code, 200)


if __name__ == "__main__":
    unittest.main()
