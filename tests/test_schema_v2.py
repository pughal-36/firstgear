import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

import config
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


class TestFixedHoursD64(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_hrs.db"
        seed_demo.seed_multi_actor_db(self.db_path)
        conn = db.get_db(self.db_path)
        try:
            self.staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            self.inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            self.learner_id = conn.execute(
                "SELECT l.id FROM learners l JOIN courses c ON c.id = l.course_id WHERE c.name = 'Car Learner'"
            ).fetchone()["id"]
            self.car_course_id = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
            self.car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
        finally:
            conn.close()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_hrs_01_fixed_hours_and_lunch(self):
        from app import create_app

        self.assertEqual(config.OPERATING_START, "07:00")
        self.assertEqual(config.OPERATING_END, "16:30")
        self.assertEqual(config.LUNCH_START, "12:00")
        self.assertEqual(config.LUNCH_END, "13:00")
        self.assertFalse(hasattr(config, "SHIFT_WINDOWS"))

        conn = db.get_db(self.db_path)
        try:
            # 06:45 (before 07:00) and 16:00 (ends 16:45 > 16:30) rejected with config hours
            early = rules.book_lesson(conn, self.staff_id, self.learner_id, self.inst_id, self.car1, "2026-12-28", "06:45")
            self.assertEqual(early["status"], 409)
            self.assertIn("07:00 to 16:30", early["error"])

            late = rules.book_lesson(conn, self.staff_id, self.learner_id, self.inst_id, self.car1, "2026-12-28", "16:00")
            self.assertEqual(late["status"], 409)
            self.assertIn("07:00 to 16:30", late["error"])

            # Lunch overlap (11:30-12:15 and 12:15-13:00) rejected
            lunch1 = rules.book_lesson(conn, self.staff_id, self.learner_id, self.inst_id, self.car1, "2026-12-28", "11:30")
            self.assertEqual(lunch1["status"], 409)
            lunch2 = rules.book_lesson(conn, self.staff_id, self.learner_id, self.inst_id, self.car1, "2026-12-28", "12:15")
            self.assertEqual(lunch2["status"], 409)

            # 13:00-13:45 and 15:45-16:30 succeed WITHOUT any instructor_shifts row
            conn.execute("DELETE FROM instructor_shifts")
            conn.commit()
            ok1 = rules.book_lesson(conn, self.staff_id, self.learner_id, self.inst_id, self.car1, "2026-12-28", "13:00")
            self.assertTrue(ok1["ok"])
            ok2 = rules.book_lesson(conn, self.staff_id, self.learner_id, self.inst_id, self.car1, "2026-12-28", "15:45")
            self.assertTrue(ok2["ok"])

            # Moving onto lunch rejected; moving to 07:00 succeeds
            mv_lunch = rules.move_lesson(conn, self.staff_id, ok1["lesson"]["id"], "2026-12-28", "11:45")
            self.assertEqual(mv_lunch["status"], 409)

            # needs_reschedule lesson does NOT block its slot
            conn.execute("UPDATE lessons SET status = 'needs_reschedule' WHERE id = ?", (ok2["lesson"]["id"],))
            conn.commit()
            rebook = rules.book_lesson(conn, self.staff_id, self.learner_id, self.inst_id, self.car1, "2026-12-28", "15:45")
            self.assertTrue(rebook["ok"])

            # Free-slot finder excludes 12:00-13:00 lunch and works without instructor_shifts
            slots = rules.find_free_slots(conn, "2026-12-29", self.car_course_id, limit=200)
            self.assertTrue(len(slots) > 0)
            for s in slots:
                self.assertGreaterEqual(s["start_time"], "07:00")
                self.assertLessEqual(s["end_time"], "16:30")
                self.assertFalse(rules.slots_overlap(s["start_time"], s["end_time"], "12:00", "13:00"))
        finally:
            conn.close()

        # /shifts route is removed (404)
        app = create_app(db_path=self.db_path, testing=True)
        client = app.test_client()
        client.post("/login", data={"phone": "OPEN-OWNER-1", "password": config.DEMO_PASSWORD})
        self.assertEqual(client.get("/shifts").status_code, 404)
        self.assertNotIn("/shifts", client.get("/owner").get_data(as_text=True))
