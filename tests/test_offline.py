import re
import tempfile
import unittest
from pathlib import Path

import config
import db
import seed_demo
from app import create_app

LINK_OR_SCRIPT_TAG = re.compile(r"<(?:link|script)\b[^>]*>", re.IGNORECASE)
EXTERNAL_URL = re.compile(r"https?://", re.IGNORECASE)


class TestOfflineReadiness(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_offline.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        conn = db.get_db(self.db_path)
        try:
            self.learner_id = conn.execute(
                "SELECT id FROM learners LIMIT 1"
            ).fetchone()["id"]
        finally:
            conn.close()
        self.app = create_app(db_path=self.db_path, testing=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_set_01_all_pages_and_bootstrap_assets_return_200_offline(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        with self.client.get("/static/css/bootstrap.min.css") as resp:
            self.assertEqual(resp.status_code, 200)
        with self.client.get("/static/js/bootstrap.bundle.min.js") as resp:
            self.assertEqual(resp.status_code, 200)

        public_pages = ["/login"]
        for path in public_pages:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"{path} failed")
            self._assert_no_external_assets(path, resp.get_data(as_text=True))

        self.client.post("/login", data={"phone": "OPEN-OWNER-1", "password": config.DEMO_PASSWORD})
        auth_pages = [
            "/dashboard",
            "/owner",
            f"/learners/{self.learner_id}/payments",
        ]
        for path in auth_pages:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"{path} failed")
            self._assert_no_external_assets(path, resp.get_data(as_text=True))

    def _assert_no_external_assets(self, path, html):
        for match in LINK_OR_SCRIPT_TAG.finditer(html):
            tag = match.group(0)
            self.assertIsNone(
                EXTERNAL_URL.search(tag),
                f"External URL found in {path}: {tag}",
            )


if __name__ == "__main__":
    unittest.main()
