import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

import config
import db
import rules
import seed_demo
from app import create_app


class TestOwnerAndMoneyUI(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_owner_money.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        self.today = date.today().isoformat()
        conn = db.get_db(self.db_path)
        try:
            self.staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            self.parent_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-PARENT-1'").fetchone()["id"]
            self.learner1_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            self.learner2_id = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-02'"
            ).fetchone()["id"]
            self.inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            conn.execute("UPDATE instructors SET hourly_rate_paise = 40000 WHERE user_id = ?", (self.inst_id,))
            conn.commit()
            rules.link_guardian(conn, self.staff_id, self.parent_id, self.learner1_id)
            e1 = rules.create_enquiry(conn, self.staff_id, "E1", "OPEN-M1", "call", "Car Learner")["enquiry"]["id"]
            rules.create_enquiry(conn, self.staff_id, "E2", "OPEN-M2", "WhatsApp", "Car Learner")
            rules.update_enquiry_status(conn, self.staff_id, e1, "enrolled")
            pay = rules.record_payment(
                conn, self.staff_id, self.learner1_id, 118000, 50000, 168000, "cash", self.today
            )
            self.payment_id = pay["payment"]["id"]
            self.receipt_no = pay["payment"]["receipt_no"]
        finally:
            conn.close()
        self.app = create_app(db_path=self.db_path, testing=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _login(self, phone):
        return self.client.post("/login", data={"phone": phone, "password": config.DEMO_PASSWORD})

    def test_req_rol_01_and_own_02_owner_dashboard_filters_and_printable_reports(self):
        self.assertEqual(self.client.get("/owner/reports").status_code, 401)
        self._login("OPEN-STAFF-1")
        self.assertEqual(self.client.get("/owner/reports").status_code, 403)
        self.client.post("/logout")

        self._login("OPEN-OWNER-1")
        for period in ("today", "week", "month"):
            resp = self.client.get(f"/owner?period={period}")
            self.assertEqual(resp.status_code, 200)
            html = resp.get_data(as_text=True)
            self.assertIn("50.0", html)  # 1 of 2 enquiries enrolled = 50%
            self.assertIn("First-Attempt Pass Rate", html)
            self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))

        rep = self.client.get("/owner/reports?period=month")
        self.assertEqual(rep.status_code, 200)
        rep_html = rep.get_data(as_text=True)
        self.assertIn("Printable Report", rep_html)
        self.assertIsNone(re.search(r"https?://", rep_html, re.IGNORECASE))

    def test_req_pay_02_cash_receipt_entry_page(self):
        self.assertEqual(self.client.get("/payments").status_code, 401)
        self._login("OPEN-LEARNER-01")
        self.assertEqual(self.client.get("/payments").status_code, 403)
        self.client.post("/logout")

        self._login("OPEN-STAFF-1")
        page = self.client.get("/payments")
        self.assertEqual(page.status_code, 200)
        self.assertIn(self.receipt_no, page.get_data(as_text=True))
        self.assertIsNone(re.search(r"https?://", page.get_data(as_text=True), re.IGNORECASE))

    def test_req_bill_01_and_pay_ui_01_printable_bill_and_parent_history(self):
        # Logged out -> 401
        self.assertEqual(self.client.get(f"/payments/{self.payment_id}/bill").status_code, 401)
        self.assertEqual(self.client.get("/my/payments").status_code, 401)

        # Learner 02 cannot view Learner 01's bill -> 403
        self._login("OPEN-LEARNER-02")
        self.assertEqual(self.client.get(f"/payments/{self.payment_id}/bill").status_code, 403)
        self.client.post("/logout")

        # Linked parent views payment history and bill -> 200
        self._login("OPEN-PARENT-1")
        hist = self.client.get("/my/payments", follow_redirects=True)
        self.assertEqual(hist.status_code, 200)
        self.assertIn("Cash", hist.get_data(as_text=True))
        self.assertIn("₹6320.00", hist.get_data(as_text=True))  # (750000 + 50000) - 168000 = 632000 balance due

        bill = self.client.get(f"/payments/{self.payment_id}/bill")
        self.assertEqual(bill.status_code, 200)
        bill_html = bill.get_data(as_text=True)
        self.assertIn(self.receipt_no, bill_html)
        self.assertIn("₹1000.00", bill_html)
        self.assertIn("₹180.00", bill_html)
        self.assertIn("₹500.00", bill_html)
        self.assertIsNone(re.search(r"https?://", bill_html, re.IGNORECASE))


if __name__ == "__main__":
    unittest.main()
