import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


class TestCountdownAndCancellation(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_cnt.db"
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
            self.extra_learner = conn.execute(
                "SELECT l.id FROM learners l JOIN courses c ON c.id = l.course_id WHERE c.name = 'Car + Licence'"
            ).fetchone()["id"]
            self.refresher_learner = conn.execute(
                "SELECT l.id FROM learners l JOIN courses c ON c.id = l.course_id WHERE c.name = 'Refresher'"
            ).fetchone()["id"]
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
            self.car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
            self.car2 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 02'").fetchone()["id"]
        finally:
            conn.close()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _remaining(self, learner_id):
        conn = db.get_db(self.db_path)
        try:
            return conn.execute(
                "SELECT remaining_lessons FROM learners WHERE id = ?",
                (learner_id,),
            ).fetchone()["remaining_lessons"]
        finally:
            conn.close()

    def test_req_cnt_01_driving_lesson_decrements_remaining(self):
        before = self._remaining(self.car_learner)
        conn = db.get_db(self.db_path)
        try:
            res = rules.book_lesson(
                conn, self.staff_id, self.car_learner, self.female_inst, self.car1, self.today, "08:00", "driving"
            )
            self.assertTrue(res["ok"])
        finally:
            conn.close()
        self.assertEqual(self._remaining(self.car_learner), before - 1)

    def test_req_cnt_05_simulator_decrements_remaining(self):
        before = self._remaining(self.car_learner)
        conn = db.get_db(self.db_path)
        try:
            res = rules.book_lesson(
                conn, self.staff_id, self.car_learner, self.female_inst, self.car1, self.today, "09:00", "simulator"
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["lesson"]["lesson_type"], "simulator")
        finally:
            conn.close()
        self.assertEqual(self._remaining(self.car_learner), before - 1)

    def test_refresher_does_not_change_null_countdown(self):
        conn = db.get_db(self.db_path)
        try:
            res = rules.book_lesson(
                conn, self.staff_id, self.refresher_learner, self.female_inst, self.car1, self.today, "08:00", "refresher"
            )
            self.assertTrue(res["ok"])
        finally:
            conn.close()
        self.assertIsNone(self._remaining(self.refresher_learner))

    def test_req_cnt_02_cancel_3h_or_more_frees_slot_and_restores_count(self):
        conn = db.get_db(self.db_path)
        try:
            booked = rules.book_lesson(
                conn, self.staff_id, self.car_learner, self.female_inst, self.car1, self.today, "10:00", "driving"
            )
            lesson_id = booked["lesson"]["id"]
            self.assertEqual(self._remaining(self.car_learner), 19)

            start_dt = datetime.strptime(f"{self.today} 10:00", "%Y-%m-%d %H:%M")
            now = start_dt - timedelta(hours=3)
            cancelled = rules.cancel_lesson(conn, self.staff_id, lesson_id, now=now)
            self.assertTrue(cancelled["ok"])
            self.assertEqual(cancelled["lesson"]["status"], "cancelled")
            self.assertEqual(self._remaining(self.car_learner), 20)

            # Slot is free again
            rebooked = rules.book_lesson(
                conn, self.staff_id, self.car_learner, self.female_inst, self.car1, self.today, "10:00", "driving"
            )
            self.assertTrue(rebooked["ok"])
            log_count = conn.execute(
                "SELECT COUNT(*) FROM activity_logs WHERE action = 'cancel_lesson'"
            ).fetchone()[0]
            self.assertEqual(log_count, 1)
        finally:
            conn.close()

    def test_req_cnt_03_cancel_under_3h_keeps_slot_and_count_used(self):
        conn = db.get_db(self.db_path)
        try:
            booked = rules.book_lesson(
                conn, self.staff_id, self.car_learner, self.female_inst, self.car1, self.today, "10:00", "driving"
            )
            lesson_id = booked["lesson"]["id"]
            start_dt = datetime.strptime(f"{self.today} 10:00", "%Y-%m-%d %H:%M")
            now = start_dt - timedelta(hours=2, minutes=59)
            cancelled = rules.cancel_lesson(conn, self.staff_id, lesson_id, now=now)
            self.assertTrue(cancelled["ok"])
            self.assertEqual(cancelled["lesson"]["status"], "cancelled_late")
            self.assertEqual(self._remaining(self.car_learner), 19)

            # Slot stays blocked
            rebooked = rules.book_lesson(
                conn, self.staff_id, self.car_learner, self.female_inst, self.car1, self.today, "10:00", "driving"
            )
            self.assertFalse(rebooked["ok"])
            self.assertEqual(rebooked["status"], 409)

            # Re-cancelling returns 409
            again = rules.cancel_lesson(conn, self.staff_id, lesson_id, now=now)
            self.assertEqual(again["status"], 409)
        finally:
            conn.close()

    def test_req_cnt_04_zero_remaining_creates_extra_lesson(self):
        self.assertEqual(self._remaining(self.extra_learner), 0)
        conn = db.get_db(self.db_path)
        try:
            res = rules.book_lesson(
                conn, self.staff_id, self.extra_learner, self.female_inst, self.car2, self.today, "11:00", "driving"
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["lesson"]["is_extra"], 1)
            self.assertEqual(res["lesson"]["lesson_type"], "extra")
            self.assertEqual(res["extra_fee"], 450)
            self.assertEqual(self._remaining(self.extra_learner), 0)
            details = conn.execute(
                "SELECT details FROM activity_logs WHERE action = 'book_lesson' ORDER BY id DESC LIMIT 1"
            ).fetchone()["details"]
            self.assertIn("extra_fee=450", details)
        finally:
            conn.close()

    def test_cancel_route_requires_auth(self):
        app = create_app(db_path=self.db_path, testing=True)
        client = app.test_client()
        resp = client.post("/lessons/1/cancel")
        self.assertEqual(resp.status_code, 401)


if __name__ == "__main__":
    unittest.main()
