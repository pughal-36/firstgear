import tempfile
import unittest
from datetime import date
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


class TestOwnerSummary(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_owner.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.today = date.today().isoformat()
        self.month = self.today[:7]
        conn = db.get_db(self.db_path)
        try:
            self.staff_id = conn.execute(
                "SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'"
            ).fetchone()["id"]
            self.car_learner = conn.execute(
                "SELECT l.id FROM learners l JOIN courses c ON c.id = l.course_id WHERE c.name = 'Car Learner'"
            ).fetchone()["id"]
            self.scooter_learner = conn.execute(
                "SELECT l.id FROM learners l JOIN courses c ON c.id = l.course_id WHERE c.name = 'Scooter Learner'"
            ).fetchone()["id"]
            self.inst_id = conn.execute(
                "SELECT instructor_id FROM instructor_shifts WHERE shift_date = ? AND shift = 'morning' LIMIT 1",
                (self.today,),
            ).fetchone()["instructor_id"]
            conn.execute("UPDATE users SET hourly_rate = 400 WHERE id = ?", (self.inst_id,))
            self.car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
            conn.commit()
        finally:
            conn.close()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_own_01_income_per_course_and_cost_per_car(self):
        conn = db.get_db(self.db_path)
        try:
            rules.record_payment(
                conn, self.staff_id, self.car_learner, 100000, 20000, 138000, "cash", self.today
            )
            rules.record_payment(
                conn, self.staff_id, self.scooter_learner, 50000, 10000, 69000, "cash", self.today
            )
            # Payment from another month must not be included
            rules.record_payment(
                conn, self.staff_id, self.car_learner, 99900, 0, 99900, "cash", "2020-01-01"
            )

            l1 = rules.book_lesson(
                conn, self.staff_id, self.car_learner, self.inst_id, self.car1, self.today, "08:00"
            )["lesson"]["id"]
            conn.execute("UPDATE lessons SET status = 'completed' WHERE id = ?", (l1,))
            conn.commit()

            summary = rules.get_owner_monthly_summary(conn, self.month)
        finally:
            conn.close()

        income_by_course = {row["course_name"]: row["total_paid_paise"] for row in summary["income_per_course"]}
        self.assertEqual(income_by_course["Car Learner"], 138000)
        self.assertEqual(income_by_course["Scooter Learner"], 69000)

        car_costs = {row["label"]: row for row in summary["cost_per_car"]}
        self.assertAlmostEqual(car_costs["Car 01"]["hours"], 0.75)
        self.assertAlmostEqual(car_costs["Car 01"]["cost"], 300.0)

    def test_req_own_01_owner_route_role_protection_and_200(self):
        app = create_app(db_path=self.db_path, testing=True)
        client = app.test_client()

        client.post("/login", data={"phone": "OPEN-INST-01", "password": config.DEMO_PASSWORD})
        self.assertEqual(client.get(f"/owner?month={self.month}").status_code, 403)

        client.post("/logout")
        client.post("/login", data={"phone": "OPEN-OWNER-1", "password": config.DEMO_PASSWORD})
        resp = client.get(f"/owner?month={self.month}")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(self.month, resp.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
