import ast
import inspect
import re
import tempfile
import unittest
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


ROOT = Path(__file__).resolve().parent.parent


class TestGroup3RefresherAndNotes(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_group3.db"
        seed_demo.seed_multi_actor_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_book_07(self):
        """Refresher free-slot search filters strictly by vehicle_type='scooter_gearless', 'bike_geared', or 'car'."""
        conn = db.get_db(self.db_path)
        try:
            refresher = conn.execute("SELECT id FROM courses WHERE name = 'Refresher'").fetchone()
            today = rules.today_ist()

            scooter_slots = rules.find_free_slots(conn, today, refresher["id"], vehicle_type="scooter_gearless")
            self.assertGreater(len(scooter_slots), 0)
            veh_types_by_id = {
                r["id"]: r["vehicle_type"]
                for r in conn.execute("SELECT id, vehicle_type FROM vehicles").fetchall()
            }
            for s in scooter_slots:
                self.assertEqual(veh_types_by_id[s["vehicle_id"]], "scooter_gearless")

            bike_slots = rules.find_free_slots(conn, today, refresher["id"], vehicle_type="bike_geared")
            self.assertGreater(len(bike_slots), 0)
            for s in bike_slots:
                self.assertEqual(veh_types_by_id[s["vehicle_id"]], "bike_geared")

            car_slots = rules.find_free_slots(conn, today, refresher["id"], vehicle_type="car")
            self.assertGreater(len(car_slots), 0)
            for s in car_slots:
                self.assertEqual(veh_types_by_id[s["vehicle_id"]], "car")
        finally:
            conn.close()

    def test_req_book_07_ui(self):
        """my_lessons and bookings show category selector for Refresher and hide it for Car Learner."""
        conn = db.get_db(self.db_path)
        try:
            refresher_id = conn.execute("SELECT id FROM courses WHERE name = 'Refresher'").fetchone()["id"]
            car_course_id = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
        finally:
            conn.close()

        app = create_app(db_path=self.db_path, testing=True)

        # Learner screen: Refresher learner (OPEN-LEARNER-04) sees vehicle_type selector; Car Learner (OPEN-LEARNER-01) does not.
        c_ref = app.test_client()
        c_ref.post("/login", data={"phone": "OPEN-LEARNER-04", "password": config.DEMO_PASSWORD})
        ref_html = c_ref.get("/my/lessons?vehicle_type=scooter_gearless").get_data(as_text=True)
        self.assertTrue('name="vehicle_type"' in ref_html, "Refresher /my/lessons missing vehicle_type selector")
        ref_slots_section = ref_html.split("Book a Free Slot", 1)[1].split("Scheduled Lessons", 1)[0]
        self.assertIn("Scooter 01", ref_slots_section)
        self.assertNotIn("Car 01", ref_slots_section)

        c_car = app.test_client()
        c_car.post("/login", data={"phone": "OPEN-LEARNER-01", "password": config.DEMO_PASSWORD})
        car_html = c_car.get("/my/lessons").get_data(as_text=True)
        self.assertFalse('name="vehicle_type"' in car_html, "Car Learner /my/lessons unexpectedly showed vehicle_type selector")

        # Office bookings screen: Refresher course shows selector; Car Learner hides it.
        c_staff = app.test_client()
        c_staff.post("/login", data={"phone": "OPEN-STAFF-1", "password": config.DEMO_PASSWORD})
        staff_ref_html = c_staff.get(f"/bookings?course_id={refresher_id}&vehicle_type=scooter_gearless").get_data(as_text=True)
        self.assertTrue('name="vehicle_type"' in staff_ref_html, "Refresher /bookings missing vehicle_type selector")
        staff_slots_section = staff_ref_html.split("Free Slots on", 1)[1].split("Lessons from", 1)[0]
        self.assertIn("Scooter 01", staff_slots_section)
        self.assertNotIn("Car 01", staff_slots_section)

        staff_car_html = c_staff.get(f"/bookings?course_id={car_course_id}").get_data(as_text=True)
        self.assertFalse('name="vehicle_type"' in staff_car_html, "Car Learner /bookings unexpectedly showed vehicle_type selector")

    def test_req_doc_03(self):
        """lessons.skill_notes is canonical: no SQL or template uses 'notes' for the lesson field."""
        for fname in ("rules.py", "app.py"):
            src = (ROOT / fname).read_text(encoding="utf-8")
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    sql = node.value
                    if re.search(r"\b(SELECT|INSERT|UPDATE)\b", sql, re.I) and re.search(r"\blessons\b", sql, re.I):
                        self.assertIsNone(
                            re.search(r"\bnotes\b", sql, re.I),
                            f"{fname}:{node.lineno} uses 'notes' instead of 'skill_notes' in SQL: {sql}",
                        )

        schema_src = (ROOT / "schema.sql").read_text(encoding="utf-8")
        lessons_block = schema_src.split("CREATE TABLE IF NOT EXISTS lessons", 1)[1].split(");", 1)[0]
        self.assertIn("skill_notes", lessons_block)
        self.assertIsNone(re.search(r"^\s*notes\b", lessons_block, re.MULTILINE))

        for tmpl in sorted((ROOT / "templates").glob("*.html")):
            html = tmpl.read_text(encoding="utf-8")
            self.assertNotIn("les.notes", html, f"{tmpl.name} uses les.notes instead of les.skill_notes")
            self.assertNotIn("lesson.notes", html, f"{tmpl.name} uses lesson.notes instead of skill_notes")
            if tmpl.name != "vehicles.html":
                self.assertIsNone(
                    re.search(r'name=["\']notes["\']', html),
                    f"{tmpl.name} has form input named notes instead of skill_notes",
                )

    def test_gap_15_find_free_slots_vehicle_type(self):
        """find_free_slots() accepts optional vehicle_type and existing callers without it still work."""
        sig = inspect.signature(rules.find_free_slots)
        self.assertIn("vehicle_type", sig.parameters)
        self.assertIsNone(sig.parameters["vehicle_type"].default)
        conn = db.get_db(self.db_path)
        try:
            car_course = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()
            refresher = conn.execute("SELECT id FROM courses WHERE name = 'Refresher'").fetchone()
            today = rules.today_ist()

            car_slots = rules.find_free_slots(conn, today, car_course["id"])
            self.assertGreater(len(car_slots), 0)

            ref_slots_all = rules.find_free_slots(conn, today, refresher["id"])
            self.assertGreater(len(ref_slots_all), 0)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
