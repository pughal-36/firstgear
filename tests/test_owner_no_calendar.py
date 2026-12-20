import tempfile
import unittest
from pathlib import Path

import config
import seed
from app import create_app


class TestOwnerNoCalendar(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_owner_nocal.db"
        seed.seed_db(self.db_path)
        self.app = create_app(db_path=self.db_path, testing=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_own_03_owner_has_no_calendar_link_or_route(self):
        self.client.post("/login", data={"phone": config.DEMO_ACCOUNTS["owner"], "password": config.DEMO_PASSWORD})
        for path in ("/dashboard", "/owner", "/owner/reports", "/staff", "/vehicles", "/backups"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, path)
            self.assertNotIn('href="/calendar"', resp.get_data(as_text=True), path)
            self.assertNotIn("/owner-calendar", resp.get_data(as_text=True), path)

        self.assertEqual(self.client.get("/owner-calendar").status_code, 404)
        self.assertEqual(self.client.get("/calendar").status_code, 403)
        self.assertEqual(self.client.post("/calendar/blocks", data={}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
