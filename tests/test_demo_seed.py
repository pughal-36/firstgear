import tempfile
import unittest
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


class TestDemoSeed(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_demo_seed.db"

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_seed_03_demo_rush_lunch_block_parent_link_and_car7_breakdown(self):
        seed_demo.seed_demo_db(self.db_path)
        conn = db.get_db(self.db_path)
        try:
            demo_date = config.DEMO_DATE

            # At least 15 distinct learners booked in the 7 AM rush on DEMO_DATE
            rush_learners = conn.execute(
                """
                SELECT COUNT(DISTINCT learner_id) FROM lessons
                WHERE lesson_date = ? AND start_time >= '07:00' AND start_time < '08:00'
                """,
                (demo_date,),
            ).fetchone()[0]
            self.assertGreaterEqual(rush_learners, 15)

            # At least one instructor has a 60-min lunch block on DEMO_DATE
            lunch = conn.execute(
                "SELECT * FROM instructor_blocks WHERE block_date = ? AND block_type = 'lunch'",
                (demo_date,),
            ).fetchall()
            self.assertGreaterEqual(len(lunch), 1)
            self.assertEqual(lunch[0]["start_time"], "11:00")
            self.assertEqual(lunch[0]["end_time"], "12:00")

            # D-35 / REQ-SEED-05: parent demo login has NO linked learner until staff link one
            guardians = conn.execute("SELECT COUNT(*) FROM guardians").fetchone()[0]
            self.assertEqual(guardians, 0)

            # Car 07 has booked lessons on DEMO_DATE ready for breakdown demo
            car7 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 07'").fetchone()["id"]
            car7_lessons = conn.execute(
                "SELECT COUNT(*) FROM lessons WHERE vehicle_id = ? AND lesson_date = ? AND status = 'booked'",
                (car7, demo_date),
            ).fetchone()[0]
            self.assertGreaterEqual(car7_lessons, 1)

            # Placeholder data only (all user phones and vehicle reg_nos start with OPEN-)
            bad_phones = conn.execute("SELECT COUNT(*) FROM users WHERE phone NOT LIKE 'OPEN-%'").fetchone()[0]
            bad_regs = conn.execute("SELECT COUNT(*) FROM vehicles WHERE reg_no NOT LIKE 'OPEN-%'").fetchone()[0]
            self.assertEqual(bad_phones, 0)
            self.assertEqual(bad_regs, 0)

            # Reporting breakdown on Car 07 succeeds atomically (backups available)
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            bd = rules.report_vehicle_breakdown(conn, staff_id, car7, demo_date, "07:00", "Demo breakdown")
            self.assertTrue(bd["ok"])
            self.assertGreaterEqual(len(bd["reassignments"]), 1)
        finally:
            conn.close()

    def test_req_seed_03_rebuilding_demo_seed_is_idempotent(self):
        seed_demo.seed_demo_db(self.db_path)
        conn = db.get_db(self.db_path)
        try:
            c1 = conn.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
        finally:
            conn.close()
        seed_demo.seed_demo_db(self.db_path)
        conn = db.get_db(self.db_path)
        try:
            c2 = conn.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(c1, c2)

    def test_demo_app_parent_and_owner_screens_load_with_seeded_data(self):
        seed_demo.seed_demo_db(self.db_path)
        app = create_app(db_path=self.db_path, testing=True)
        client = app.test_client()

        client.post("/login", data={"phone": "OPEN-PARENT-1", "password": config.DEMO_PASSWORD})
        self.assertEqual(client.get("/my/lessons").status_code, 200)
        self.assertEqual(client.get("/progress").status_code, 200)
        # Unlinked parent sees 200 empty state on /my/payments until staff link a learner (D-56)
        pay_resp = client.get("/my/payments")
        self.assertEqual(pay_resp.status_code, 200)
        self.assertIn("No learner linked yet.", pay_resp.get_data(as_text=True))
        self.assertEqual(client.get("/my/rto").status_code, 200)
        client.post("/logout")

        client.post("/login", data={"phone": "OPEN-OWNER-1", "password": config.DEMO_PASSWORD})
        self.assertEqual(client.get(f"/owner?month={config.DEMO_DATE[:7]}").status_code, 200)
        self.assertEqual(client.get(f"/reminders?today={config.DEMO_DATE}").status_code, 403)
        client.post("/logout")

        client.post("/login", data={"phone": "OPEN-STAFF-1", "password": config.DEMO_PASSWORD})
        self.assertEqual(client.get(f"/reminders?today={config.DEMO_DATE}").status_code, 200)


if __name__ == "__main__":
    unittest.main()
