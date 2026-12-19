import sqlite3
import tempfile
import unittest
from pathlib import Path

import config
import db
import seed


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


if __name__ == "__main__":
    unittest.main()
