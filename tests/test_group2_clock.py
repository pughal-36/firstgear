import ast
import re
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import config
import db
import rules
import seed
import seed_demo
from app import create_app


ROOT = Path(__file__).resolve().parent.parent


class TestGroup2ClockAndCleanups(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_group2.db"
        seed_demo.seed_multi_actor_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_clk_01(self):
        """Mutating rules.py functions accept clock= and write that timestamp to activity_logs and paid_at."""
        fixed_dt = datetime(2026, 12, 21, 6, 0, 0, tzinfo=rules.IST)
        fixed_clock = lambda: fixed_dt

        conn = db.get_db(self.db_path)
        try:
            staff = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()
            inst = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()
            car = conn.execute("SELECT id FROM vehicles WHERE vehicle_type = 'car' ORDER BY id LIMIT 1").fetchone()
            learner = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()
            conn.execute(
                "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, '2026-12-21', 'morning')",
                (inst["id"],),
            )
            conn.commit()

            booked = rules.book_lesson(
                conn,
                actor_id=staff["id"],
                learner_id=learner["id"],
                instructor_id=inst["id"],
                vehicle_id=car["id"],
                lesson_date="2026-12-21",
                start_time="10:00",
                clock=fixed_clock,
            )
            self.assertTrue(booked["ok"], booked)

            cancelled = rules.cancel_lesson(
                conn,
                actor_id=staff["id"],
                lesson_id=booked["lesson"]["id"],
                clock=fixed_clock,
            )
            self.assertTrue(cancelled["ok"], cancelled)

            paid = rules.record_payment(
                conn,
                actor_id=staff["id"],
                learner_id=learner["id"],
                school_fee_paise=350000,
                govt_rto_fee_paise=0,
                amount_paid_paise=350000,
                method="cash",
                clock=fixed_clock,
            )
            self.assertTrue(paid["ok"], paid)
            self.assertEqual(paid["payment"]["paid_at"], "2026-12-21")

            logs = conn.execute(
                "SELECT action, created_at FROM activity_logs WHERE action IN ('book_lesson', 'cancel_lesson', 'record_payment') ORDER BY id"
            ).fetchall()
            self.assertEqual(len(logs), 3)
            for row in logs:
                self.assertEqual(row["created_at"], "2026-12-21T06:00:00+05:30")
        finally:
            conn.close()

    def test_req_clk_02(self):
        """HTTP /lessons booking with demo clock active writes activity_logs.created_at using the demo clock date."""
        conn = db.get_db(self.db_path)
        try:
            inst = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()
            car = conn.execute("SELECT id FROM vehicles WHERE vehicle_type = 'car' ORDER BY id LIMIT 1").fetchone()
            learner = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()
            conn.execute(
                "INSERT OR IGNORE INTO instructor_shifts (instructor_id, shift_date, shift) VALUES (?, '2026-12-21', 'morning')",
                (inst["id"],),
            )
            conn.commit()
        finally:
            conn.close()

        app = create_app(db_path=self.db_path, testing=True, demo_logins_enabled=True)
        client = app.test_client()
        client.post("/login", data={"phone": "OPEN-STAFF-1", "password": config.DEMO_PASSWORD})

        set_resp = client.post(
            "/demo-clock",
            data={"date": "2026-12-21", "time": "06:00"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(set_resp.status_code, 200)

        book_resp = client.post(
            "/lessons",
            json={
                "learner_id": learner["id"],
                "instructor_id": inst["id"],
                "vehicle_id": car["id"],
                "lesson_date": "2026-12-21",
                "start_time": "07:00",
                "lesson_type": "driving",
            },
        )
        self.assertEqual(book_resp.status_code, 200)

        conn = db.get_db(self.db_path)
        try:
            log = conn.execute(
                "SELECT created_at FROM activity_logs WHERE action = 'book_lesson' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            self.assertIsNotNone(log)
            self.assertEqual(log["created_at"], "2026-12-21T06:00:00+05:30")
        finally:
            conn.close()

        # Verify demo_clock_reset passes _get_clock(app) (e.g. fallback CLOCK override).
        fallback_dt = datetime(2026, 12, 22, 9, 30, 0, tzinfo=rules.IST)
        app.config["CLOCK"] = lambda: fallback_dt
        reset_resp = client.post("/demo-clock/reset", headers={"Accept": "application/json"})
        self.assertEqual(reset_resp.status_code, 200)
        conn = db.get_db(self.db_path)
        try:
            reset_log = conn.execute(
                "SELECT created_at FROM activity_logs WHERE action = 'reset_demo_clock' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            self.assertIsNotNone(reset_log)
            self.assertEqual(reset_log["created_at"], "2026-12-22T09:30:00+05:30")
        finally:
            conn.close()

    def test_gap_07_seeds_use_ist(self):
        """seed.py and seed_demo.py contain no date.today() and no datetime.now()."""
        for fname in ("seed.py", "seed_demo.py"):
            src = (ROOT / fname).read_text(encoding="utf-8")
            self.assertFalse("date.today()" in src, f"{fname} uses date.today()")
            self.assertFalse("datetime.now(" in src, f"{fname} uses datetime.now(")

    def test_gap_09_no_fstring_sql(self):
        """rules.py and app.py contain no SQL built with f-strings or .format()."""
        sql_pattern = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE)\b.*\b(FROM|INTO|SET|WHERE)\b", re.IGNORECASE | re.DOTALL)
        for fname in ("rules.py", "app.py"):
            src = (ROOT / fname).read_text(encoding="utf-8")
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.JoinedStr):
                    seg = ast.get_source_segment(src, node) or ""
                    self.assertIsNone(
                        sql_pattern.search(seg),
                        f"{fname}:{node.lineno} builds SQL with f-string: {seg}",
                    )
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
                    if isinstance(node.func.value, ast.Constant) and isinstance(node.func.value.value, str):
                        self.assertIsNone(
                            sql_pattern.search(node.func.value.value),
                            f"{fname}:{node.lineno} builds SQL with .format(): {node.func.value.value}",
                        )

    def test_gap_05_unlinked_parent_payments_200(self):
        """An unlinked parent gets HTTP 200 on /my/payments with the empty-state text."""
        base_db = Path(self.tmpdir.name) / "base_parent.db"
        seed.seed_db(base_db)
        app = create_app(db_path=base_db, testing=True)
        client = app.test_client()
        client.post("/login", data={"phone": "OPEN-PARENT-1", "password": config.DEMO_PASSWORD})

        resp = client.get("/my/payments")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("No learner linked yet.", html)
        self.assertIsNone(re.search(r"https?://", html, re.IGNORECASE))


if __name__ == "__main__":
    unittest.main()
