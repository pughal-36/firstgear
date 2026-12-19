import re
import tempfile
import unittest
from pathlib import Path

import db
import seed
from app import create_app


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


if __name__ == "__main__":
    unittest.main()
