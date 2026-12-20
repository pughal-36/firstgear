import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

import db
import rules
import seed
import seed_demo
import utils


class TestSchemaV2Expand(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_v2.db"
        db.init_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_3b1_new_tables_and_indexes_exist(self):
        conn = db.get_db(self.db_path)
        try:
            tables = {
                r["name"]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
            }
            for expected in (
                "instructors",
                "instructor_categories",
                "instructor_leaves",
                "parent_lookup_attempts",
                "vehicle_fuel_log",
                "vehicle_expenses",
                "insurance_policies",
                # Legacy tables preserved during Expand phase
                "instructor_shifts",
            ):
                self.assertIn(expected, tables, f"Missing table {expected}")

            indexes = {
                r["name"]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'").fetchall()
            }
            for expected_idx in (
                "idx_learners_learner_code",
                "idx_learners_application_no",
                "idx_learners_assigned_instructor",
                "idx_learners_stage",
                "idx_users_name",
                "idx_users_phone",
                "idx_lessons_date_instructor",
                "idx_lessons_date_vehicle",
                "idx_lessons_learner_status",
                "idx_lessons_status_date",
                "idx_payments_learner_paid_at",
                "idx_payments_paid_at",
                "idx_instructor_blocks_inst_date",
                "idx_instructor_leaves_inst_dates",
                "idx_learner_documents_learner",
                "idx_assessment_requests_status",
                "idx_enquiries_status",
                "idx_challans_vehicle_date",
            ):
                self.assertIn(expected_idx, indexes, f"Missing index {expected_idx}")
        finally:
            conn.close()

    def test_3b1_instructors_categories_and_expanded_checks(self):
        conn = db.get_db(self.db_path)
        try:
            conn.execute(
                "INSERT INTO users (name, phone, password_hash, role, gender) VALUES ('Inst Test', '9000010001', 'h', 'instructor', 'female')"
            )
            uid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute(
                "INSERT INTO instructors (user_id, licence_no, joined_on, status, hourly_rate_paise) VALUES (?, 'DEMO-LIC-01', '2026-01-01', 'active', 45000)",
                (uid,),
            )
            conn.execute(
                "INSERT INTO instructor_categories (instructor_id, vehicle_type) VALUES (?, 'car'), (?, 'scooter_gearless'), (?, 'bike_geared')",
                (uid, uid, uid),
            )
            # Duplicate licence_no rejected
            conn.execute(
                "INSERT INTO users (name, phone, password_hash, role) VALUES ('Inst Two', '9000010002', 'h', 'instructor')"
            )
            uid2 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO instructors (user_id, licence_no, joined_on, status, hourly_rate_paise) VALUES (?, 'DEMO-LIC-01', '2026-01-01', 'active', 45000)",
                    (uid2,),
                )
            # Negative hourly_rate_paise rejected
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO instructors (user_id, licence_no, joined_on, status, hourly_rate_paise) VALUES (?, 'DEMO-LIC-02', '2026-01-01', 'active', -1)",
                    (uid2,),
                )

            # Expanded vehicle_type CHECK accepts all 4 values during Expand
            for idx, vtype in enumerate(("car", "scooter", "scooter_gearless", "bike_geared"), start=1):
                conn.execute(
                    "INSERT INTO vehicles (label, vehicle_type, reg_no, status) VALUES (?, ?, ?, 'active')",
                    (f"Veh {idx}", vtype, f"DEMO-PLT-{idx:02d}"),
                )

            # Lessons accept 'needs_reschedule'
            conn.execute(
                "INSERT INTO courses (name, fee_paise, total_lessons, lesson_minutes, vehicle_type) VALUES ('Car Course', 750000, 20, 45, 'car')"
            )
            cid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute(
                "INSERT INTO users (name, phone, password_hash, role) VALUES ('Lrn', '9000020001', 'h', 'learner')"
            )
            l_uid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute(
                "INSERT INTO learners (user_id, learner_code, access_code, application_no, course_id) VALUES (?, '1234', '654321', 'APP-2026-0001', ?)",
                (l_uid, cid),
            )
            lid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            vid = conn.execute("SELECT id FROM vehicles LIMIT 1").fetchone()[0]
            conn.execute(
                "INSERT INTO lessons (learner_id, instructor_id, vehicle_id, lesson_type, lesson_date, start_time, end_time, status) VALUES (?, ?, ?, 'driving', '2026-12-22', '08:00', '08:45', 'needs_reschedule')",
                (lid, uid, vid),
            )
            # Invalid access_code rejected by CHECK
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE learners SET access_code = '123' WHERE id = ?", (lid,))
            conn.commit()
        finally:
            conn.close()

    def test_3b1_access_code_generated_with_secrets_on_enrol(self):
        code = utils.generate_access_code()
        self.assertRegex(code, r"^[0-9]{6}$")

        seed.seed_db(self.db_path)
        conn = db.get_db(self.db_path)
        try:
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            cid = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
            res = rules.enrol_learner(conn, staff_id, "Access Test", "9000030001", cid, password="pw1")
            self.assertTrue(res["ok"])
            self.assertRegex(res["learner"]["access_code"], r"^[0-9]{6}$")
        finally:
            conn.close()
