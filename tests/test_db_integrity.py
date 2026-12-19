import sqlite3
import tempfile
import unittest
from pathlib import Path

import config
import db
import rules
import seed
import seed_demo
from app import create_app


SIG_DATA_URL = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


class TestDbIntegrity(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_integrity.db"
        seed.seed_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def _base_ids(self, conn):
        course = conn.execute("SELECT id FROM courses WHERE name = 'Two-Wheeler'").fetchone()
        inst = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()
        staff = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()
        veh = conn.execute("SELECT id FROM vehicles WHERE vehicle_type = 'scooter' ORDER BY id LIMIT 1").fetchone()
        return course["id"], inst["id"], staff["id"], veh["id"]

    def _insert_user_and_learner(self, conn, phone="OPEN-INT-L1", has_ll=0, ll_no=None, ll_date=None, remaining=10):
        course_id, _, _, _ = self._base_ids(conn)
        u_cur = conn.execute(
            "INSERT INTO users (name, phone, password_hash, role, gender, approval_status) VALUES (?, ?, ?, 'learner', NULL, 'approved')",
            ("Integrity Learner (OPEN)", phone, "hash"),
        )
        l_cur = conn.execute(
            """
            INSERT INTO learners (
                user_id, course_id, total_lessons, remaining_lessons,
                has_existing_ll, ll_number, ll_issue_date
            )
            VALUES (?, ?, 10, ?, ?, ?, ?)
            """,
            (u_cur.lastrowid, course_id, remaining, has_ll, ll_no, ll_date),
        )
        return u_cur.lastrowid, l_cur.lastrowid

    def test_req_db_01_remaining_lessons_negative_raises(self):
        conn = db.get_db(self.db_path)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                self._insert_user_and_learner(conn, phone="OPEN-INT-NEG", remaining=-1)
        finally:
            conn.close()

    def test_req_db_01_existing_ll_check(self):
        conn = db.get_db(self.db_path)
        try:
            # has_existing_ll = 1 with ll_number NULL -> IntegrityError
            with self.assertRaises(sqlite3.IntegrityError):
                self._insert_user_and_learner(conn, phone="OPEN-INT-LL1", has_ll=1, ll_no=None, ll_date="2026-12-01")

            # has_existing_ll = 1 with ll_issue_date NULL -> IntegrityError
            with self.assertRaises(sqlite3.IntegrityError):
                self._insert_user_and_learner(conn, phone="OPEN-INT-LL2", has_ll=1, ll_no="OPEN-LL-1", ll_date=None)

            # has_existing_ll = 0 with ll_number NULL -> succeeds
            _, lid = self._insert_user_and_learner(conn, phone="OPEN-INT-LL0", has_ll=0, ll_no=None, ll_date=None)
            self.assertIsNotNone(lid)
        finally:
            conn.close()

    def test_req_db_01_lessons_and_blocks_time_order_check(self):
        conn = db.get_db(self.db_path)
        try:
            _, inst_id, _, veh_id = self._base_ids(conn)
            _, lid = self._insert_user_and_learner(conn, phone="OPEN-INT-TIME")

            for bad_end in ("08:00", "07:30"):
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(
                        """
                        INSERT INTO lessons (learner_id, instructor_id, vehicle_id, lesson_type, lesson_date, start_time, end_time)
                        VALUES (?, ?, ?, 'driving', '2026-12-20', '08:00', ?)
                        """,
                        (lid, inst_id, veh_id, bad_end),
                    )
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(
                        """
                        INSERT INTO instructor_blocks (instructor_id, block_date, start_time, end_time, block_type)
                        VALUES (?, '2026-12-20', '11:00', ?, 'lunch')
                        """,
                        (inst_id, "11:00" if bad_end == "08:00" else "10:30"),
                    )

            # Valid rows succeed
            conn.execute(
                """
                INSERT INTO lessons (learner_id, instructor_id, vehicle_id, lesson_type, lesson_date, start_time, end_time)
                VALUES (?, ?, ?, 'driving', '2026-12-20', '08:00', '08:30')
                """,
                (lid, inst_id, veh_id),
            )
            conn.execute(
                """
                INSERT INTO instructor_blocks (instructor_id, block_date, start_time, end_time, block_type)
                VALUES (?, '2026-12-20', '11:00', '12:00', 'lunch')
                """,
                (inst_id,),
            )
            conn.commit()
        finally:
            conn.close()

    def test_req_db_01_users_gender_check(self):
        conn = db.get_db(self.db_path)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO users (name, phone, password_hash, role, gender) VALUES ('Bad', 'OPEN-G-BAD', 'h', 'learner', 'Female')"
                )
            conn.execute(
                "INSERT INTO users (name, phone, password_hash, role, gender) VALUES ('OkF', 'OPEN-G-F', 'h', 'learner', 'female')"
            )
            conn.execute(
                "INSERT INTO users (name, phone, password_hash, role, gender) VALUES ('OkN', 'OPEN-G-N', 'h', 'learner', NULL)"
            )
            conn.commit()
        finally:
            conn.close()

    def test_req_db_01_payments_non_negative_checks(self):
        conn = db.get_db(self.db_path)
        try:
            _, _, staff_id, _ = self._base_ids(conn)
            _, lid = self._insert_user_and_learner(conn, phone="OPEN-INT-PAY")

            bad_cases = [
                (-1, 0, 0, 100, "R1"),
                (0, -1, 0, 100, "R2"),
                (0, 0, -1, 100, "R3"),
                (0, 0, 0, -1, "R4"),
            ]
            for sf, gst, govt, paid, rno in bad_cases:
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(
                        """
                        INSERT INTO payments (
                            learner_id, receipt_no, school_fee_paise, gst_amount_paise,
                            govt_rto_fee_paise, amount_paid_paise, method, recorded_by, paid_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, 'cash', ?, '2026-12-19')
                        """,
                        (lid, rno, sf, gst, govt, paid, staff_id),
                    )

            # Valid payment row succeeds
            conn.execute(
                """
                INSERT INTO payments (
                    learner_id, receipt_no, school_fee_paise, gst_amount_paise,
                    govt_rto_fee_paise, amount_paid_paise, method, recorded_by, paid_at
                )
                VALUES (?, 'FG-20261219-9999', 350000, 63000, 0, 350000, 'cash', ?, '2026-12-19')
                """,
                (lid, staff_id),
            )
            conn.commit()
        finally:
            conn.close()

    def test_req_db_02_app_normalises_gender_and_returns_400_for_invalid_inputs(self):
        conn = db.get_db(self.db_path)
        try:
            tw_id = conn.execute("SELECT id FROM courses WHERE name = 'Two-Wheeler'").fetchone()["id"]
            inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            veh_id = conn.execute("SELECT id FROM vehicles WHERE vehicle_type = 'scooter' ORDER BY id LIMIT 1").fetchone()["id"]
        finally:
            conn.close()

        app = create_app(db_path=self.db_path, testing=True)
        client = app.test_client()

        # Gender 'Female' from /register form is normalised to 'female' and succeeds
        ok_resp = client.post(
            "/register",
            data={
                "name": "Gender Mixed Case (OPEN)",
                "phone": "OPEN-REG-G1",
                "password": "pw123",
                "role": "learner",
                "gender": "Female",
                "course_id": tw_id,
                "has_existing_ll": "no",
                "signature_data": SIG_DATA_URL,
                "consent_accepted": "1",
            },
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(ok_resp.status_code, 200, ok_resp.get_data(as_text=True))

        conn = db.get_db(self.db_path)
        try:
            u = conn.execute("SELECT gender FROM users WHERE phone = 'OPEN-REG-G1'").fetchone()
            self.assertEqual(u["gender"], "female")
        finally:
            conn.close()

        # Invalid gender -> 400 (not 500)
        bad_gender = client.post(
            "/register",
            data={
                "name": "Bad Gender",
                "phone": "OPEN-REG-GBAD",
                "password": "pw123",
                "role": "learner",
                "gender": "robot",
                "course_id": tw_id,
                "has_existing_ll": "no",
                "signature_data": SIG_DATA_URL,
                "consent_accepted": "1",
            },
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(bad_gender.status_code, 400)

        # has_existing_ll=yes without ll_number -> 400 (not 500)
        bad_ll = client.post(
            "/register",
            data={
                "name": "LL Missing",
                "phone": "OPEN-REG-LLBAD",
                "password": "pw123",
                "role": "learner",
                "course_id": tw_id,
                "has_existing_ll": "yes",
                "signature_data": SIG_DATA_URL,
                "consent_accepted": "1",
            },
            content_type="multipart/form-data",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(bad_ll.status_code, 400)

        # Negative payment and bad time order -> 400
        client.post("/login", data={"phone": "OPEN-STAFF-1", "password": config.DEMO_PASSWORD})
        conn = db.get_db(self.db_path)
        try:
            lid = conn.execute("SELECT id FROM learners LIMIT 1").fetchone()["id"]
            conn.execute("UPDATE learners SET assigned_instructor_id = ? WHERE id = ?", (inst_id, lid))
            conn.commit()
        finally:
            conn.close()

        bad_pay = client.post(
            "/payments",
            json={
                "learner_id": lid,
                "school_fee_paise": -100,
                "govt_rto_fee_paise": 0,
                "amount_paid_paise": 100,
                "method": "cash",
            },
        )
        self.assertEqual(bad_pay.status_code, 400)

        bad_time = client.post(
            "/lessons",
            json={
                "learner_id": lid,
                "instructor_id": inst_id,
                "vehicle_id": veh_id,
                "lesson_date": "2026-12-20",
                "start_time": "23:45",
                "lesson_type": "driving",
            },
        )
        self.assertEqual(bad_time.status_code, 400)

    def test_req_db_01_seed_and_seed_demo_pass_integrity_checks(self):
        demo_db = Path(self.tmpdir.name) / "test_demo_integrity.db"
        seed_demo.seed_demo_db(demo_db)
        conn = db.get_db(demo_db)
        try:
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM users WHERE gender IS NOT NULL AND gender NOT IN ('male','female','other')"
                ).fetchone()[0],
                0,
            )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM learners WHERE remaining_lessons < 0").fetchone()[0],
                0,
            )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM lessons WHERE end_time <= start_time").fetchone()[0],
                0,
            )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM instructor_blocks WHERE end_time <= start_time").fetchone()[0],
                0,
            )
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM payments WHERE amount_paid_paise < 0 OR school_fee_paise < 0 OR gst_amount_paise < 0 OR govt_rto_fee_paise < 0"
                ).fetchone()[0],
                0,
            )
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
