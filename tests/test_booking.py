import tempfile
import unittest
from datetime import date
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


class TestBookingRules(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_booking.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.today = date.today().isoformat()
        conn = db.get_db(self.db_path)
        try:
            self.staff_id = conn.execute(
                "SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'"
            ).fetchone()["id"]
            self.car_learner = conn.execute(
                "SELECT l.id FROM learners l JOIN courses c ON c.id = l.course_id WHERE c.name = 'Car Learner'"
            ).fetchone()["id"]
            self.scooter_learner = conn.execute(
                "SELECT l.id FROM learners l JOIN courses c ON c.id = l.course_id WHERE c.name = 'Two-Wheeler'"
            ).fetchone()["id"]
            self.refresher_learner = conn.execute(
                "SELECT l.id FROM learners l JOIN courses c ON c.id = l.course_id WHERE c.name = 'Refresher'"
            ).fetchone()["id"]
            # Pick a morning-shift female instructor and a morning-shift male instructor
            self.female_inst = conn.execute(
                """
                SELECT u.id FROM users u
                JOIN instructor_shifts s ON s.instructor_id = u.id
                WHERE u.role = 'instructor' AND u.gender = 'female'
                  AND s.shift_date = ? AND s.shift = 'morning'
                LIMIT 1
                """,
                (self.today,),
            ).fetchone()["id"]
            self.other_morning_inst = conn.execute(
                """
                SELECT u.id FROM users u
                JOIN instructor_shifts s ON s.instructor_id = u.id
                WHERE u.role = 'instructor' AND u.id != ?
                  AND s.shift_date = ? AND s.shift = 'morning'
                LIMIT 1
                """,
                (self.female_inst, self.today),
            ).fetchone()["id"]
            self.car1 = conn.execute(
                "SELECT id FROM vehicles WHERE label = 'Car 01'"
            ).fetchone()["id"]
            self.car2 = conn.execute(
                "SELECT id FROM vehicles WHERE label = 'Car 02'"
            ).fetchone()["id"]
            self.scooter1 = conn.execute(
                "SELECT id FROM vehicles WHERE label = 'Scooter 01'"
            ).fetchone()["id"]
        finally:
            conn.close()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _book(self, learner_id, instructor_id, vehicle_id, start_time, lesson_type="driving"):
        conn = db.get_db(self.db_path)
        try:
            res = rules.book_lesson(
                conn,
                actor_id=self.staff_id,
                learner_id=learner_id,
                instructor_id=instructor_id,
                vehicle_id=vehicle_id,
                lesson_date=self.today,
                start_time=start_time,
                lesson_type=lesson_type,
            )
            return res
        finally:
            conn.close()

    def test_req_book_01_free_slot_creates_lesson_and_activity_log(self):
        res = self._book(self.car_learner, self.female_inst, self.car1, "08:00")
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], 200)
        conn = db.get_db(self.db_path)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM lessons").fetchone()[0], 1)
            self.assertGreaterEqual(
                conn.execute("SELECT COUNT(*) FROM activity_logs WHERE action = 'book_lesson'").fetchone()[0],
                1,
            )
        finally:
            conn.close()

    def test_req_book_01_overlap_instructor_returns_409(self):
        self.assertTrue(self._book(self.car_learner, self.female_inst, self.car1, "08:00")["ok"])
        res = self._book(self.car_learner, self.female_inst, self.car2, "08:30")
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], 409)
        conn = db.get_db(self.db_path)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM lessons").fetchone()[0], 1)
        finally:
            conn.close()

    def test_req_book_01_overlap_vehicle_returns_409(self):
        self.assertTrue(self._book(self.car_learner, self.female_inst, self.car1, "08:00")["ok"])
        res = self._book(self.car_learner, self.other_morning_inst, self.car1, "08:30")
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], 409)

    def test_req_book_01_adjacent_slots_allowed(self):
        self.assertTrue(self._book(self.car_learner, self.female_inst, self.car1, "08:00")["ok"])
        res = self._book(self.car_learner, self.female_inst, self.car1, "08:45")
        self.assertTrue(res["ok"])

    def test_req_book_02_outside_operating_hours_returns_409(self):
        early = self._book(self.car_learner, self.female_inst, self.car1, "06:45")
        late = self._book(self.car_learner, self.female_inst, self.car1, "16:00")
        self.assertEqual(early["status"], 409)
        self.assertEqual(late["status"], 409)

    def test_req_book_02_fixed_lunch_returns_409_and_afternoon_allowed(self):
        # 11:30-12:15 overlaps fixed 12:00-13:00 lunch -> 409
        lunch_overlap = self._book(self.car_learner, self.female_inst, self.car1, "11:30")
        self.assertFalse(lunch_overlap["ok"])
        self.assertEqual(lunch_overlap["status"], 409)
        # Afternoon within 07:00-16:30 works for every instructor without shifts
        res = self._book(self.car_learner, self.female_inst, self.car1, "14:00")
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], 200)

    def test_req_book_03_female_instructor_filter(self):
        conn = db.get_db(self.db_path)
        try:
            female_list = rules.list_available_instructors(conn, female_only=True)
            all_list = rules.list_available_instructors(conn, female_only=False)
        finally:
            conn.close()
        self.assertTrue(len(female_list) > 0)
        self.assertTrue(len(all_list) > len(female_list))
        for inst in female_list:
            self.assertEqual(inst["gender"], "female")

    def test_req_book_04_lesson_length_follows_course(self):
        car_res = self._book(self.car_learner, self.female_inst, self.car1, "08:00")
        scooter_res = self._book(self.scooter_learner, self.other_morning_inst, self.scooter1, "09:00")
        refresher_res = self._book(
            self.refresher_learner, self.female_inst, self.car2, "10:00", lesson_type="refresher"
        )
        self.assertEqual(car_res["lesson"]["end_time"], "08:45")
        self.assertEqual(scooter_res["lesson"]["end_time"], "09:30")
        self.assertEqual(refresher_res["lesson"]["end_time"], "11:00")

    def test_booking_route_returns_409_on_overlap(self):
        app = create_app(db_path=self.db_path, testing=True)
        client = app.test_client()
        client.post("/login", data={"phone": "OPEN-STAFF-1", "password": config.DEMO_PASSWORD})
        payload = {
            "learner_id": self.car_learner,
            "instructor_id": self.female_inst,
            "vehicle_id": self.car1,
            "lesson_date": self.today,
            "start_time": "08:00",
            "lesson_type": "driving",
        }
        r1 = client.post("/lessons", json=payload)
        r2 = client.post("/lessons", json=payload)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 409)


if __name__ == "__main__":
    unittest.main()
