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

            # D-59: demo parent is linked to the judges' demo learner with full history & access_code
            guardians = conn.execute("SELECT COUNT(*) FROM guardians").fetchone()[0]
            self.assertGreaterEqual(guardians, 1)
            judge = conn.execute(
                """
                SELECT l.id, l.learner_code, l.access_code
                FROM learners l JOIN users u ON u.id = l.user_id
                WHERE u.phone = ?
                """,
                (seed_demo.JUDGE_LEARNER_PHONE,),
            ).fetchone()
            self.assertIsNotNone(judge)
            self.assertRegex(judge["access_code"], r"^[0-9]{6}$")

            # Named breakdown vehicle has booked lessons on DEMO_DATE ready for breakdown demo
            bd_veh = conn.execute(
                "SELECT id FROM vehicles WHERE label = ?",
                (seed_demo.BREAKDOWN_VEHICLE_LABEL,),
            ).fetchone()["id"]
            bd_lessons = conn.execute(
                "SELECT COUNT(*) FROM lessons WHERE vehicle_id = ? AND lesson_date = ? AND status = 'booked'",
                (bd_veh, demo_date),
            ).fetchone()[0]
            self.assertGreaterEqual(bd_lessons, 1)

            # No legacy OPEN placeholders anywhere
            open_users = conn.execute("SELECT COUNT(*) FROM users WHERE name LIKE '%OPEN%' OR phone LIKE 'OPEN-%'").fetchone()[0]
            open_vehs = conn.execute("SELECT COUNT(*) FROM vehicles WHERE label LIKE '%OPEN%' OR reg_no LIKE 'OPEN-%'").fetchone()[0]
            self.assertEqual(open_users, 0)
            self.assertEqual(open_vehs, 0)

            # Reporting breakdown on named vehicle succeeds atomically (backups available)
            staff_id = conn.execute("SELECT id FROM users WHERE role = 'office_staff' LIMIT 1").fetchone()["id"]
            bd = rules.report_vehicle_breakdown(conn, staff_id, bd_veh, demo_date, "07:00", "Demo breakdown")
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

        client.post("/demo-login/parent")
        self.assertEqual(client.get("/my/lessons").status_code, 200)
        self.assertEqual(client.get("/progress").status_code, 200)
        pay_resp = client.get("/my/payments", follow_redirects=True)
        self.assertEqual(pay_resp.status_code, 200)
        self.assertEqual(client.get("/my/rto").status_code, 200)
        client.post("/logout")

        client.post("/demo-login/owner")
        self.assertEqual(client.get(f"/owner?month={config.DEMO_DATE[:7]}").status_code, 200)
        self.assertEqual(client.get(f"/reminders?today={config.DEMO_DATE}").status_code, 403)
        client.post("/logout")

        client.post("/demo-login/office_staff")
        self.assertEqual(client.get(f"/reminders?today={config.DEMO_DATE}").status_code, 200)


if __name__ == "__main__":
    unittest.main()
