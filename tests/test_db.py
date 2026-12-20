import tempfile
import unittest
from pathlib import Path

import config
import db
import seed


EXPECTED_TABLES = {
    "users",
    "courses",
    "learners",
    "vehicles",
    "instructor_shifts",
    "lessons",
    "payments",
    "vehicle_incidents",
    "challans",
    "activity_logs",
}


class TestSetupAndSeed(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_firstgear.db"

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_config_flags(self):
        self.assertFalse(config.ONLINE_PAYMENTS_ENABLED)
        self.assertEqual(config.GST_RATE, 0.18)
        self.assertTrue(bool(config.SECRET_KEY))
        self.assertTrue(bool(config.DEMO_PASSWORD))

    def test_req_set_02_schema_creates_all_tables_with_foreign_keys(self):
        db.init_db(self.db_path)
        conn = db.get_db(self.db_path)
        try:
            fk_on = conn.execute("PRAGMA foreign_keys").fetchone()[0]
            self.assertEqual(fk_on, 1)
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
            tables = {row["name"] for row in rows}
            self.assertTrue(EXPECTED_TABLES.issubset(tables))
        finally:
            conn.close()

    def test_req_set_02_seed_populates_and_rebuilds_database(self):
        seed.seed_db(self.db_path)
        first_counts = self._read_counts()

        # D-30 / D-35 / REQ-SEED-04: base seed has 4 courses, 4 demo logins, 18 vehicles, 0 learners/lessons/payments
        self.assertEqual(first_counts["courses"], 4)
        self.assertEqual(first_counts["cars"], 12)
        self.assertEqual(first_counts["scooters"], 6)
        self.assertEqual(first_counts["instructors"], 1)
        self.assertEqual(first_counts["roles"], 4)
        self.assertEqual(first_counts["learners"], 0)
        self.assertEqual(first_counts["lessons"], 0)
        self.assertEqual(first_counts["payments"], 0)
        self.assertEqual(first_counts["shifts"], 1)

        # Re-running seed must rebuild cleanly without duplicating rows
        seed.seed_db(self.db_path)
        second_counts = self._read_counts()
        self.assertEqual(first_counts, second_counts)

    def test_req_set_02_seed_uses_open_placeholders_and_hashed_passwords(self):
        seed.seed_db(self.db_path)
        conn = db.get_db(self.db_path)
        try:
            user = conn.execute("SELECT * FROM users WHERE role = 'owner'").fetchone()
            self.assertIsNotNone(user)
            self.assertNotEqual(user["password_hash"], config.DEMO_PASSWORD)
            self.assertIn("OPEN", user["name"])

            courses = {
                row["name"]: row for row in conn.execute("SELECT * FROM courses").fetchall()
            }
            self.assertEqual(courses["Car Learner"]["lesson_minutes"], 45)
            self.assertEqual(courses["Car Learner"]["total_lessons"], 20)
            self.assertEqual(courses["Two-Wheeler"]["lesson_minutes"], 30)
            self.assertEqual(courses["Two-Wheeler"]["total_lessons"], 10)
            self.assertEqual(courses["Two-Wheeler"]["fee_paise"], 350000)
            self.assertEqual(courses["Car Learner"]["fee_paise"], 750000)
            self.assertEqual(courses["Car + Licence"]["fee_paise"], 1050000)
            self.assertEqual(courses["Refresher"]["lesson_minutes"], 60)
            self.assertIsNone(courses["Refresher"]["total_lessons"])
            self.assertIsNone(courses["Refresher"]["vehicle_type"])
            self.assertEqual(courses["Car + Licence"]["lesson_minutes"], 45)
            self.assertEqual(courses["Car + Licence"]["extra_lesson_rate_paise"], 45000)
            self.assertEqual(courses["Refresher"]["fee_paise"], 70000)
        finally:
            conn.close()

    def _read_counts(self):
        conn = db.get_db(self.db_path)
        try:
            return {
                "courses": conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0],
                "cars": conn.execute(
                    "SELECT COUNT(*) FROM vehicles WHERE vehicle_type = 'car'"
                ).fetchone()[0],
                "scooters": conn.execute(
                    "SELECT COUNT(*) FROM vehicles WHERE vehicle_type IN ('scooter_gearless', 'bike_geared')"
                ).fetchone()[0],
                "instructors": conn.execute(
                    "SELECT COUNT(*) FROM users WHERE role = 'instructor'"
                ).fetchone()[0],
                "roles": conn.execute(
                    "SELECT COUNT(DISTINCT role) FROM users"
                ).fetchone()[0],
                "learners": conn.execute("SELECT COUNT(*) FROM learners").fetchone()[0],
                "lessons": conn.execute("SELECT COUNT(*) FROM lessons").fetchone()[0],
                "payments": conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0],
                "shifts": conn.execute(
                    "SELECT COUNT(*) FROM instructor_shifts"
                ).fetchone()[0],
            }
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
