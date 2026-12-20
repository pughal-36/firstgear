import tempfile
import unittest
from datetime import date
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


class TestBreakdownRecovery(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_flt.db"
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
            self.morning_insts = [
                row["id"]
                for row in conn.execute(
                    "SELECT u.id FROM users u JOIN instructors i ON i.user_id = u.id WHERE u.role = 'instructor' AND i.status = 'active' ORDER BY u.id LIMIT 5"
                ).fetchall()
            ]
            self.car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
            self.car2 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 02'").fetchone()["id"]
        finally:
            conn.close()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_flt_01_02_03_breakdown_moves_lessons_and_logs(self):
        conn = db.get_db(self.db_path)
        try:
            l1 = rules.book_lesson(
                conn, self.staff_id, self.car_learner, self.morning_insts[0], self.car1, self.today, "08:00"
            )["lesson"]["id"]
            l2 = rules.book_lesson(
                conn, self.staff_id, self.car_learner, self.morning_insts[0], self.car1, self.today, "09:00"
            )["lesson"]["id"]

            res = rules.report_vehicle_breakdown(
                conn,
                actor_id=self.staff_id,
                vehicle_id=self.car1,
                incident_date=self.today,
                incident_time="07:30",
                notes="Clutch cable issue",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["status"], 200)

            v = conn.execute("SELECT status, maintenance_reason FROM vehicles WHERE id = ?", (self.car1,)).fetchone()
            self.assertEqual(v["status"], "maintenance")
            self.assertEqual(v["maintenance_reason"], "breakdown")

            for lid in (l1, l2):
                lesson = conn.execute("SELECT vehicle_id, status FROM lessons WHERE id = ?", (lid,)).fetchone()
                self.assertNotEqual(lesson["vehicle_id"], self.car1)
                self.assertEqual(lesson["status"], "booked")
                vtype = conn.execute(
                    "SELECT vehicle_type FROM vehicles WHERE id = ?", (lesson["vehicle_id"],)
                ).fetchone()["vehicle_type"]
                self.assertEqual(vtype, "car")

            self.assertEqual(conn.execute("SELECT COUNT(*) FROM vehicle_incidents").fetchone()[0], 1)
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM activity_logs WHERE action = 'vehicle_breakdown'"
                ).fetchone()[0],
                1,
            )
        finally:
            conn.close()

    def test_req_flt_02_03_rollback_when_no_backup_vehicle_available(self):
        conn = db.get_db(self.db_path)
        try:
            l1 = rules.book_lesson(
                conn, self.staff_id, self.car_learner, self.morning_insts[0], self.car1, self.today, "08:00"
            )["lesson"]["id"]
            # Put every other car in maintenance so no backup car exists
            conn.execute(
                "UPDATE vehicles SET status = 'maintenance', maintenance_reason = 'scheduled_service' WHERE vehicle_type = 'car' AND id != ?",
                (self.car1,),
            )
            conn.commit()

            res = rules.report_vehicle_breakdown(
                conn,
                actor_id=self.staff_id,
                vehicle_id=self.car1,
                incident_date=self.today,
                incident_time="07:30",
                notes="Tyre burst",
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], 409)
            self.assertEqual(len(res["unmatched_lessons"]), 1)

            # Everything rolled back: car1 still active, lesson still on car1, no incident or log
            v = conn.execute("SELECT status FROM vehicles WHERE id = ?", (self.car1,)).fetchone()
            self.assertEqual(v["status"], "active")
            lesson = conn.execute("SELECT vehicle_id, status FROM lessons WHERE id = ?", (l1,)).fetchone()
            self.assertEqual(lesson["vehicle_id"], self.car1)
            self.assertEqual(lesson["status"], "booked")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM vehicle_incidents").fetchone()[0], 0)
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM activity_logs WHERE action = 'vehicle_breakdown'"
                ).fetchone()[0],
                0,
            )
        finally:
            conn.close()

    def test_breakdown_route_requires_owner_or_staff(self):
        app = create_app(db_path=self.db_path, testing=True)
        client = app.test_client()
        client.post("/login", data={"phone": "OPEN-LEARNER-01", "password": config.DEMO_PASSWORD})
        resp = client.post(
            f"/vehicles/{self.car1}/breakdown",
            json={"incident_date": self.today, "incident_time": "07:30"},
        )
        self.assertEqual(resp.status_code, 403)


if __name__ == "__main__":
    unittest.main()
