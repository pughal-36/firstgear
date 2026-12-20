import tempfile
import unittest
from pathlib import Path

import config
import db
import seed


EXPECTED_TABLES = {
    "users",
    "instructors",
    "instructor_categories",
    "courses",
    "learners",
    "vehicles",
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

        # D-30 / D-35 / D-65 / D-75: base seed has 4 courses, 10 named instructors, 18 vehicles, 0 learners/lessons/payments
        self.assertEqual(first_counts["courses"], 4)
        self.assertEqual(first_counts["cars"], 12)
        self.assertEqual(first_counts["scooters"], 6)
        self.assertEqual(first_counts["instructors"], 10)
        self.assertEqual(first_counts["roles"], 4)
        self.assertEqual(first_counts["learners"], 0)
        self.assertEqual(first_counts["lessons"], 0)
        self.assertEqual(first_counts["payments"], 0)

        # Re-running seed must rebuild cleanly without duplicating rows
        seed.seed_db(self.db_path)
        second_counts = self._read_counts()
        self.assertEqual(first_counts, second_counts)

    def test_req_set_02_seed_uses_fictional_indian_data_and_hashed_passwords(self):
        seed.seed_db(self.db_path)
        conn = db.get_db(self.db_path)
        try:
            owner = conn.execute("SELECT * FROM users WHERE role = 'owner'").fetchone()
            self.assertIsNotNone(owner)
            self.assertNotEqual(owner["password_hash"], config.DEMO_PASSWORD)
            self.assertEqual(owner["phone"], "9000000001")
            staff = conn.execute("SELECT * FROM users WHERE role = 'office_staff'").fetchone()
            self.assertEqual(staff["phone"], "9000000002")
            parent = conn.execute("SELECT * FROM users WHERE role = 'parent'").fetchone()
            self.assertEqual(parent["phone"], "9300000001")

            all_users = conn.execute("SELECT name, phone, role, gender FROM users").fetchall()
            for u in all_users:
                self.assertNotIn("OPEN", u["name"])
                self.assertNotIn("Instructor 01", u["name"])
                self.assertNotIn("OPEN", u["phone"])

            insts = conn.execute(
                """
                SELECT u.id, u.name, u.gender, i.licence_no, i.hourly_rate_paise, i.status
                FROM instructors i
                JOIN users u ON u.id = i.user_id
                """
            ).fetchall()
            self.assertEqual(len(insts), 10)
            car_only = 0
            two_w_only = 0
            all_three = 0
            women_car = 0
            women_tw = 0
            women_total = 0
            for inst in insts:
                self.assertEqual(inst["status"], "active")
                self.assertIsInstance(inst["hourly_rate_paise"], int)
                self.assertGreater(inst["hourly_rate_paise"], 0)
                self.assertNotIn("OPEN", inst["licence_no"])
                cats = {
                    r["vehicle_type"]
                    for r in conn.execute(
                        "SELECT vehicle_type FROM instructor_categories WHERE instructor_id = ?",
                        (inst["id"],),
                    ).fetchall()
                }
                if cats == {"car"}:
                    car_only += 1
                elif cats == {"scooter_gearless", "bike_geared"}:
                    two_w_only += 1
                elif cats == {"car", "scooter_gearless", "bike_geared"}:
                    all_three += 1
                if inst["gender"] == "female":
                    women_total += 1
                    if "car" in cats:
                        women_car += 1
                    if "scooter_gearless" in cats or "bike_geared" in cats:
                        women_tw += 1
            self.assertEqual(car_only, 6)
            self.assertEqual(two_w_only, 2)
            self.assertEqual(all_three, 2)
            self.assertGreaterEqual(women_total, 3)
            self.assertGreaterEqual(women_car, 1)
            self.assertGreaterEqual(women_tw, 1)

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
            self.assertEqual(courses["Refresher"]["fee_paise"], 70000)
            self.assertEqual(courses["Refresher"]["lesson_minutes"], 60)
            self.assertIsNone(courses["Refresher"]["total_lessons"])
            self.assertIsNone(courses["Refresher"]["vehicle_type"])
            self.assertEqual(courses["Car + Licence"]["lesson_minutes"], 45)
            self.assertEqual(courses["Car + Licence"]["extra_lesson_rate_paise"], 45000)
            self.assertEqual(courses["Refresher"]["fee_paise"], 70000)
        finally:
            conn.close()

    def test_req_veh_02_vehicle_types_and_fleet_composition(self):
        import sqlite3

        seed.seed_db(self.db_path)
        conn = db.get_db(self.db_path)
        try:
            vehicles = conn.execute("SELECT * FROM vehicles ORDER BY id").fetchall()
            self.assertEqual(len(vehicles), 18)

            counts = {"car": 0, "scooter_gearless": 0, "bike_geared": 0}
            plates = set()
            expected_plates = {f"MH12 FG {i:04d}" for i in range(1, 19)}
            for v in vehicles:
                counts[v["vehicle_type"]] += 1
                self.assertNotIn("OPEN", v["label"])
                self.assertNotIn("OPEN", v["reg_no"])
                plates.add(v["reg_no"])
                pols = conn.execute(
                    "SELECT * FROM insurance_policies WHERE vehicle_id = ?", (v["id"],)
                ).fetchall()
                self.assertGreaterEqual(len(pols), 1, f"Missing policy for {v['label']}")
                self.assertGreater(pols[0]["renewal_date"], pols[0]["start_date"])
                self.assertGreater(pols[0]["premium_paise"], 0)
                fuel_cnt = conn.execute(
                    "SELECT COUNT(*) FROM vehicle_fuel_log WHERE vehicle_id = ?", (v["id"],)
                ).fetchone()[0]
                exp_cnt = conn.execute(
                    "SELECT COUNT(*) FROM vehicle_expenses WHERE vehicle_id = ?", (v["id"],)
                ).fetchone()[0]
                self.assertGreaterEqual(fuel_cnt, 1, f"Missing fuel log for {v['label']}")
                self.assertGreaterEqual(exp_cnt, 1, f"Missing expense log for {v['label']}")

            self.assertEqual(counts, {"car": 12, "scooter_gearless": 2, "bike_geared": 4})
            self.assertEqual(plates, expected_plates)

            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO vehicles (label, vehicle_type, reg_no, status) VALUES ('Bad', 'truck', 'MH12 FG 9999', 'active')"
                )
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
            }
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
