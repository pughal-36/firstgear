import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


class TestRtoAndChallans(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_rto.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.today = date.today().isoformat()
        conn = db.get_db(self.db_path)
        try:
            self.staff_id = conn.execute(
                "SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'"
            ).fetchone()["id"]
            self.learner_id = conn.execute(
                "SELECT l.id FROM learners l JOIN courses c ON c.id = l.course_id WHERE c.name = 'Car Learner'"
            ).fetchone()["id"]
            self.inst_id = conn.execute(
                "SELECT instructor_id FROM instructor_shifts WHERE shift_date = ? AND shift = 'morning' LIMIT 1",
                (self.today,),
            ).fetchone()["instructor_id"]
            self.car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
        finally:
            conn.close()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_rto_01_stage_progression_and_skip_rejection(self):
        conn = db.get_db(self.db_path)
        try:
            # Cannot skip enrolled -> ll_issued
            bad = rules.advance_rto_stage(conn, self.staff_id, self.learner_id, "ll_issued")
            self.assertFalse(bad["ok"])
            self.assertEqual(bad["status"], 409)

            # Valid full progression including failed -> ready_for_test retest (D-14)
            self.assertTrue(rules.advance_rto_stage(conn, self.staff_id, self.learner_id, "docs_collected")["ok"])
            self.assertTrue(
                rules.advance_rto_stage(conn, self.staff_id, self.learner_id, "ll_issued", ll_issue_date="2026-01-15")["ok"]
            )
            self.assertTrue(rules.advance_rto_stage(conn, self.staff_id, self.learner_id, "ready_for_test")["ok"])
            self.assertTrue(rules.advance_rto_stage(conn, self.staff_id, self.learner_id, "failed")["ok"])
            self.assertTrue(rules.advance_rto_stage(conn, self.staff_id, self.learner_id, "ready_for_test")["ok"])
            self.assertTrue(rules.advance_rto_stage(conn, self.staff_id, self.learner_id, "passed")["ok"])

            # Cannot go back from passed
            after_pass = rules.advance_rto_stage(conn, self.staff_id, self.learner_id, "failed")
            self.assertEqual(after_pass["status"], 409)

            logs = conn.execute(
                "SELECT COUNT(*) FROM activity_logs WHERE action = 'rto_stage_change'"
            ).fetchone()[0]
            self.assertEqual(logs, 6)
        finally:
            conn.close()

    def test_req_rto_02_test_eligible_date_across_month_and_year(self):
        self.assertEqual(rules.ll_test_eligible_date("2026-01-15"), "2026-02-14")
        self.assertEqual(rules.ll_test_eligible_date("2026-12-15"), "2027-01-14")

    def test_req_rto_03_licence_expiry_and_14_day_warning_boundary(self):
        issue = date(2026, 1, 1)
        expiry_str = rules.ll_expiry_date(issue.isoformat())
        expiry = date.fromisoformat(expiry_str)
        self.assertEqual(expiry, issue + timedelta(days=180))

        # 15 days before expiry -> no warning
        s15 = rules.ll_expiry_status(issue.isoformat(), today=expiry - timedelta(days=15))
        self.assertFalse(s15["warning"])
        self.assertEqual(s15["days_remaining"], 15)

        # Exactly 14 days before expiry -> warning True
        s14 = rules.ll_expiry_status(issue.isoformat(), today=expiry - timedelta(days=14))
        self.assertTrue(s14["warning"])
        self.assertEqual(s14["days_remaining"], 14)

        # Past expiry -> warning True
        spast = rules.ll_expiry_status(issue.isoformat(), today=expiry + timedelta(days=1))
        self.assertTrue(spast["warning"])
        self.assertEqual(spast["days_remaining"], -1)

    def test_req_rto_04_challan_matching(self):
        conn = db.get_db(self.db_path)
        try:
            booked = rules.book_lesson(
                conn, self.staff_id, self.learner_id, self.inst_id, self.car1, self.today, "08:00"
            )
            lesson_id = booked["lesson"]["id"]

            # Exact start time matches (inclusive) — amount stored in integer paise (50000 = ₹500.00)
            hit = rules.match_and_record_challan(
                conn, self.staff_id, self.car1, self.today, "08:00", 50000
            )
            self.assertEqual(hit["match_status"], "matched")
            self.assertEqual(hit["matched_lesson_id"], lesson_id)
            self.assertEqual(hit["learner_id"], self.learner_id)
            self.assertEqual(hit["instructor_id"], self.inst_id)

            # Exact end time does NOT match (half-open [start, end))
            miss = rules.match_and_record_challan(
                conn, self.staff_id, self.car1, self.today, "08:45", 50000
            )
            ch_row = conn.execute("SELECT amount_paise FROM challans WHERE id = ?", (hit["challan_id"],)).fetchone()
            self.assertEqual(ch_row["amount_paise"], 50000)
            self.assertEqual(miss["match_status"], "no match")
            self.assertIsNone(miss["matched_lesson_id"])

            logs = conn.execute(
                "SELECT COUNT(*) FROM activity_logs WHERE action = 'record_challan'"
            ).fetchone()[0]
            self.assertEqual(logs, 2)
        finally:
            conn.close()

    def test_rto_stage_route_returns_409_on_skip(self):
        app = create_app(db_path=self.db_path, testing=True)
        client = app.test_client()
        client.post("/login", data={"phone": "OPEN-STAFF-1", "password": config.DEMO_PASSWORD})
        resp = client.post(
            f"/learners/{self.learner_id}/stage",
            json={"stage": "passed"},
        )
        self.assertEqual(resp.status_code, 409)


if __name__ == "__main__":
    unittest.main()
