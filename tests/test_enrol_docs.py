import base64
import io
import re
import tempfile
import unittest
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app

# Minimal valid 1x1 PNG bytes
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


class TestEnrolmentDocumentsAndGuardians(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_enrol.db"
        self.uploads_dir = Path(self.tmpdir.name) / "uploads"
        seed_demo.seed_multi_actor_db(self.db_path)
        conn = db.get_db(self.db_path)
        try:
            self.staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            self.parent_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-PARENT-1'").fetchone()["id"]
            self.car_course_id = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
            self.learner1_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            self.learner2_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-02'"
            ).fetchone()["id"]
        finally:
            conn.close()
        self.app = create_app(db_path=self.db_path, testing=True, uploads_dir=self.uploads_dir)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _login(self, phone):
        return self.client.post("/login", data={"phone": phone, "password": config.DEMO_PASSWORD})

    def test_req_enr_01_enrol_and_convert_enquiry(self):
        self.assertEqual(self.client.get("/enrol").status_code, 401)
        self._login("OPEN-LEARNER-01")
        self.assertEqual(self.client.get("/enrol").status_code, 403)
        self.client.post("/logout")

        self._login("OPEN-STAFF-1")
        page = self.client.get("/enrol")
        self.assertEqual(page.status_code, 200)
        self.assertIsNone(re.search(r"https?://", page.get_data(as_text=True), re.IGNORECASE))

        conn = db.get_db(self.db_path)
        try:
            enq = rules.create_enquiry(conn, self.staff_id, "Convert Me (OPEN)", "OPEN-CONV-1", "call", "Car Learner")
            enq_id = enq["enquiry"]["id"]
        finally:
            conn.close()

        resp = self.client.post(
            "/enrol",
            data={
                "name": "Convert Me (OPEN)",
                "phone": "OPEN-CONV-1",
                "course_id": self.car_course_id,
                "prefer_female_instructor": "1",
                "enquiry_id": enq_id,
            },
            headers={"Accept": "application/json"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["learner"]["prefer_female_instructor"], 1)
        self.assertEqual(data["learner"]["remaining_lessons"], 20)

        conn = db.get_db(self.db_path)
        try:
            updated_enq = conn.execute("SELECT status, learner_id FROM enquiries WHERE id = ?", (enq_id,)).fetchone()
            self.assertEqual(updated_enq["status"], "enrolled")
            self.assertEqual(updated_enq["learner_id"], data["learner"]["id"])
        finally:
            conn.close()

    def test_req_doc_01_upload_serve_and_reject_invalid_files(self):
        # Logged out -> 401
        self.assertEqual(self.client.get(f"/learners/{self.learner1_id}/documents").status_code, 401)

        # Learner 02 cannot view Learner 01's docs -> 403
        self._login("OPEN-LEARNER-02")
        self.assertEqual(self.client.get(f"/learners/{self.learner1_id}/documents").status_code, 403)
        self.client.post("/logout")

        # Learner 01 uploads valid PNG -> 200
        self._login("OPEN-LEARNER-01")
        page = self.client.get(f"/learners/{self.learner1_id}/documents")
        self.assertEqual(page.status_code, 200)
        self.assertIsNone(re.search(r"https?://", page.get_data(as_text=True), re.IGNORECASE))

        bad_ext = self.client.post(
            f"/learners/{self.learner1_id}/documents",
            data={"doc_type": "ID Proof", "file": (io.BytesIO(b"hello"), "evil.exe")},
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(bad_ext.status_code, 409)

        ok = self.client.post(
            f"/learners/{self.learner1_id}/documents",
            data={"doc_type": "ID Proof", "file": (io.BytesIO(TINY_PNG), "id_proof.png")},
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(ok.status_code, 200)
        doc_id = ok.get_json()["document"]["id"]
        saved_rel = ok.get_json()["document"]["file_path"]
        self.assertIn(str(self.learner1_id), saved_rel)

        # Learner 01 can download own doc -> 200
        dl = self.client.get(f"/documents/{doc_id}/file")
        self.assertEqual(dl.status_code, 200)
        dl.close()

        # Learner 02 cannot download Learner 01's doc -> 403
        self.client.post("/logout")
        self._login("OPEN-LEARNER-02")
        self.assertEqual(self.client.get(f"/documents/{doc_id}/file").status_code, 403)
        self.client.post("/logout")

        # Office staff can download -> 200
        self._login("OPEN-STAFF-1")
        dl2 = self.client.get(f"/documents/{doc_id}/file")
        self.assertEqual(dl2.status_code, 200)
        dl2.close()

    def test_req_doc_02_signature_canvas_js_and_png_storage(self):
        self._login("OPEN-LEARNER-01")
        js = self.client.get("/static/js/signature.js")
        self.assertEqual(js.status_code, 200)
        js.close()

        data_url = "data:image/png;base64," + base64.b64encode(TINY_PNG).decode("ascii")
        resp = self.client.post(
            f"/learners/{self.learner1_id}/signature",
            data={"signature_data": data_url},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(resp.status_code, 200)
        sig_path = resp.get_json()["signature_path"]
        self.assertIn(str(self.learner1_id), sig_path)
        self.assertTrue(sig_path.endswith(".png"))

        conn = db.get_db(self.db_path)
        try:
            row = conn.execute("SELECT signature_path FROM learners WHERE id = ?", (self.learner1_id,)).fetchone()
            self.assertEqual(row["signature_path"], sig_path)
        finally:
            conn.close()

        sig_dl = self.client.get(f"/learners/{self.learner1_id}/signature/file")
        self.assertEqual(sig_dl.status_code, 200)
        sig_dl.close()

    def test_req_gua_01_parent_sees_only_linked_learner(self):
        # Link OPEN-PARENT-1 to Learner 01 only
        self._login("OPEN-STAFF-1")
        link_resp = self.client.post(
            "/guardians",
            data={"parent_user_id": self.parent_id, "learner_id": self.learner1_id},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(link_resp.status_code, 200)
        self.client.post("/logout")

        # Parent accesses Learner 01 -> 200; Learner 02 -> 403
        self._login("OPEN-PARENT-1")
        self.assertEqual(self.client.get(f"/learners/{self.learner1_id}/payments").status_code, 200)
        self.assertEqual(self.client.get(f"/learners/{self.learner2_id}/payments").status_code, 403)
        self.assertEqual(self.client.get(f"/learners/{self.learner1_id}/lessons").status_code, 200)
        self.assertEqual(self.client.get(f"/learners/{self.learner2_id}/lessons").status_code, 403)
        self.assertEqual(self.client.get(f"/learners/{self.learner1_id}/rto").status_code, 200)
        self.assertEqual(self.client.get(f"/learners/{self.learner2_id}/rto").status_code, 403)


if __name__ == "__main__":
    unittest.main()
