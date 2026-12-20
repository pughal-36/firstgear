import tempfile
import unittest
from datetime import date
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


class TestPaymentsAndPayouts(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_pay.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.today = date.today().isoformat()
        conn = db.get_db(self.db_path)
        try:
            self.staff_id = conn.execute(
                "SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'"
            ).fetchone()["id"]
            self.owner_id = conn.execute(
                "SELECT id FROM users WHERE phone = 'OPEN-OWNER-1'"
            ).fetchone()["id"]
            self.learner1_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            self.learner2_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-02'"
            ).fetchone()["id"]
            self.inst_id = conn.execute(
                "SELECT u.id FROM users u JOIN instructors i ON i.user_id = u.id WHERE u.role = 'instructor' AND i.status = 'active' ORDER BY u.id LIMIT 1"
            ).fetchone()["id"]
            self.car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
        finally:
            conn.close()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_pay_07_gst_18_percent_inclusive_on_school_fee_only(self):
        bill = rules.compute_bill(school_fee_paise=118000, govt_rto_fee_paise=50000)
        self.assertEqual(bill["school_fee_paise"], 100000)
        self.assertEqual(bill["gst_amount_paise"], 18000)
        self.assertEqual(bill["govt_rto_fee_paise"], 50000)
        self.assertEqual(bill["total_due_paise"], 168000)

        # Inclusive integer extraction: (350000 * 100 + 59) // 118 = 296610, gst = 53390
        bill2 = rules.compute_bill(school_fee_paise=350000, govt_rto_fee_paise=25000)
        self.assertEqual(bill2["school_fee_paise"], 296610)
        self.assertEqual(bill2["gst_amount_paise"], 53390)
        self.assertEqual(bill2["total_due_paise"], 375000)

    def test_req_mon_01_paise_storage_gst_3500_and_zero_drift(self):
        self.assertEqual(config.GST_PERCENT, 18)
        self.assertEqual(rules.to_paise("3500.00"), 350000)
        self.assertEqual(rules.to_paise(3500), 350000)
        bill = rules.compute_bill(rules.to_paise(3500), 0)
        self.assertEqual(bill["school_fee_paise"], 296610)
        self.assertEqual(bill["gst_amount_paise"], 53390)
        self.assertEqual(rules.rupees(bill["gst_amount_paise"]), "₹533.90")
        self.assertEqual(rules.rupees(350000), "₹3500.00")

        # Repeated 0.10 + 0.20 sums never drift in integer paise
        conn = db.get_db(self.db_path)
        try:
            rules.record_payment(conn, self.staff_id, self.learner1_id, 10, 0, 10, "cash", "2026-12-19")
            rules.record_payment(conn, self.staff_id, self.learner1_id, 20, 0, 20, "cash", "2026-12-19")
            hist = rules.get_learner_payment_history(conn, self.learner1_id)
            self.assertIsInstance(hist["total_paid_paise"], int)
            self.assertEqual(hist["total_paid_paise"], 30)
            self.assertEqual(rules.rupees(hist["total_paid_paise"]), "₹0.30")

            # Verify 3500.00 rupees saved through form becomes 296610 base + 53390 GST integer paise
            r = rules.record_payment(
                conn, self.staff_id, self.learner1_id, 350000, 0, 350000, "cash", "2026-12-19"
            )
            self.assertIsInstance(r["payment"]["school_fee_paise"], int)
            self.assertEqual(r["payment"]["school_fee_paise"], 296610)
            self.assertEqual(r["payment"]["gst_amount_paise"], 53390)
        finally:
            conn.close()

    def test_req_pay_01_02_03_cash_receipt_columns_and_sequence(self):
        conn = db.get_db(self.db_path)
        try:
            r1 = rules.record_payment(
                conn,
                actor_id=self.staff_id,
                learner_id=self.learner1_id,
                school_fee_paise=118000,
                govt_rto_fee_paise=50000,
                amount_paid_paise=168000,
                method="cash",
                paid_date="2026-12-19",
            )
            r2 = rules.record_payment(
                conn,
                actor_id=self.staff_id,
                learner_id=self.learner1_id,
                school_fee_paise=100000,
                govt_rto_fee_paise=0,
                amount_paid_paise=100000,
                method="cash",
                paid_date="2026-12-19",
            )
            self.assertTrue(r1["ok"])
            self.assertTrue(r2["ok"])
            p1 = r1["payment"]
            p2 = r2["payment"]
            self.assertEqual(p1["receipt_no"], "FG-20261219-0001")
            self.assertEqual(p2["receipt_no"], "FG-20261219-0002")
            self.assertEqual(p1["school_fee_paise"], 100000)
            self.assertEqual(p1["gst_amount_paise"], 18000)
            self.assertEqual(p1["govt_rto_fee_paise"], 50000)
            self.assertEqual(p1["method"], "cash")
            self.assertEqual(p1["recorded_by"], self.staff_id)

            logs = conn.execute(
                "SELECT COUNT(*) FROM activity_logs WHERE action = 'record_payment'"
            ).fetchone()[0]
            self.assertEqual(logs, 2)
        finally:
            conn.close()

    def test_req_pay_05_balance_due_after_partial_payment(self):
        conn = db.get_db(self.db_path)
        try:
            rules.record_payment(
                conn, self.staff_id, self.learner1_id, 118000, 50000, 168000, "cash", "2026-12-19"
            )
            history = rules.get_learner_payment_history(conn, self.learner1_id)
            # Car Learner fee 750000 + 50000 govt RTO = 800000 due; 168000 paid -> 632000 balance
            self.assertEqual(history["total_due_paise"], 800000)
            self.assertEqual(history["total_paid_paise"], 168000)
            self.assertEqual(history["balance_due_paise"], 632000)
            self.assertEqual(history["payments"][0]["method_label"], "Cash")
        finally:
            conn.close()

    def test_req_pay_04_learner_sees_own_payments_only_and_403_for_other(self):
        conn = db.get_db(self.db_path)
        try:
            rules.record_payment(
                conn, self.staff_id, self.learner1_id, 118000, 0, 118000, "cash", "2026-12-19"
            )
        finally:
            conn.close()

        app = create_app(db_path=self.db_path, testing=True)
        client = app.test_client()
        client.post("/login", data={"phone": "OPEN-LEARNER-01", "password": config.DEMO_PASSWORD})

        own = client.get(f"/learners/{self.learner1_id}/payments")
        self.assertEqual(own.status_code, 200)
        self.assertIn("Cash", own.get_data(as_text=True))

        other = client.get(f"/learners/{self.learner2_id}/payments")
        self.assertEqual(other.status_code, 403)

    def test_req_pay_06_instructor_payout_only_completed_and_requires_rate(self):
        conn = db.get_db(self.db_path)
        try:
            # Book two 45-min car lessons (1.5h total), mark only one completed (0.75h)
            l1 = rules.book_lesson(
                conn, self.staff_id, self.learner1_id, self.inst_id, self.car1, self.today, "08:00"
            )["lesson"]["id"]
            rules.book_lesson(
                conn, self.staff_id, self.learner1_id, self.inst_id, self.car1, self.today, "09:00"
            )
            conn.execute("UPDATE lessons SET status = 'completed' WHERE id = ?", (l1,))
            conn.commit()

            # Missing hourly_rate returns an error (not 0)
            missing_rate = rules.calculate_instructor_payout(
                conn, self.inst_id, self.today[:7]
            )
            self.assertFalse(missing_rate["ok"])
            self.assertEqual(missing_rate["status"], 409)

            # With rate set, payout = (45 * 40000 + 30) // 60 = 30000 paise (Rs 300.00)
            conn.execute("UPDATE instructors SET hourly_rate_paise = 40000 WHERE user_id = ?", (self.inst_id,))
            conn.commit()
            payout = rules.calculate_instructor_payout(conn, self.inst_id, self.today[:7])
            self.assertTrue(payout["ok"])
            self.assertEqual(payout["total_minutes"], 45)
            self.assertEqual(payout["payout_paise"], 30000)
        finally:
            conn.close()

    def test_razorpay_blocked_while_flag_false(self):
        conn = db.get_db(self.db_path)
        try:
            res = rules.record_payment(
                conn, self.staff_id, self.learner1_id, 1000.0, 0.0, 1180.0, "razorpay", "2026-12-19"
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], 409)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
