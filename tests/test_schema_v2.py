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


class TestSchemaV2Contract(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_v2.db"
        db.init_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_3b9_contract_tables_columns_fks_and_checks(self):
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
            ):
                self.assertIn(expected, tables, f"Missing table {expected}")
            self.assertNotIn("instructor_shifts", tables)

            user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
            self.assertNotIn("hourly_rate", user_cols)

            learner_info = {r["name"]: r for r in conn.execute("PRAGMA table_info(learners)").fetchall()}
            self.assertNotIn("preferred_time_window", learner_info)
            self.assertEqual(learner_info["access_code"]["notnull"], 1)

            # Instructor FKs reference instructors(user_id)
            for tbl, col in (
                ("learners", "assigned_instructor_id"),
                ("lessons", "instructor_id"),
                ("instructor_blocks", "instructor_id"),
                ("instructor_leaves", "instructor_id"),
            ):
                fks = [
                    dict(r)
                    for r in conn.execute(f"PRAGMA foreign_key_list({tbl})").fetchall()
                    if r["from"] == col
                ]
                self.assertEqual(len(fks), 1, f"{tbl}.{col} missing FK")
                self.assertEqual(fks[0]["table"], "instructors")
                self.assertEqual(fks[0]["to"], "user_id")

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

    def test_3b9_instructors_categories_and_contracted_checks(self):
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

            # Contracted vehicle_type CHECK accepts only 3 values and rejects legacy 'scooter'
            for idx, vtype in enumerate(("car", "scooter_gearless", "bike_geared"), start=1):
                conn.execute(
                    "INSERT INTO vehicles (label, vehicle_type, reg_no, status) VALUES (?, ?, ?, 'active')",
                    (f"Veh {idx}", vtype, f"DEMO-PLT-{idx:02d}"),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO vehicles (label, vehicle_type, reg_no, status) VALUES ('Old', 'scooter', 'DEMO-OLD-01', 'active')"
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO instructor_categories (instructor_id, vehicle_type) VALUES (?, 'scooter')",
                    (uid,),
                )

            # Lessons accept 'needs_reschedule'; learners.access_code required (NOT NULL) & 6 digits
            conn.execute(
                "INSERT INTO courses (name, fee_paise, total_lessons, lesson_minutes, vehicle_type) VALUES ('Car Course', 750000, 20, 45, 'car')"
            )
            cid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute(
                "INSERT INTO users (name, phone, password_hash, role) VALUES ('Lrn', '9000020001', 'h', 'learner')"
            )
            l_uid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO learners (user_id, learner_code, application_no, course_id) VALUES (?, '1233', 'APP-2026-0000', ?)",
                    (l_uid, cid),
                )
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
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE learners SET access_code = '123' WHERE id = ?", (lid,))
            conn.commit()
        finally:
            conn.close()

    def test_3b9_stage1_float_money_and_stale_column_source_checks(self):
        root = Path(__file__).resolve().parent.parent
        schema_txt = (root / "schema.sql").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\bREAL\b", schema_txt))
        self.assertNotIn("instructor_shifts", schema_txt)
        self.assertNotIn("preferred_time_window", schema_txt)
        self.assertNotIn("out_of_service", schema_txt)
        self.assertIsNone(re.search(r"['\"]scooter['\"]", schema_txt))
        self.assertIsNone(re.search(r"\bhourly_rate\b(?!_paise)", schema_txt))

        prod_files = [
            root / "app.py",
            root / "db.py",
            root / "rules.py",
            root / "seed.py",
            root / "seed_demo.py",
            root / "utils.py",
        ]
        prod_files.extend(sorted((root / "routes").glob("*.py")))
        prod_files.extend(sorted((root / "templates").glob("*.html")))

        for path in prod_files:
            txt = path.read_text(encoding="utf-8")
            self.assertNotIn("float(", txt, f"{path.name} calls float()")
            self.assertNotIn("instructor_shifts", txt, f"{path.name} references instructor_shifts")
            self.assertNotIn("preferred_time_window", txt, f"{path.name} references preferred_time_window")
            self.assertNotIn("out_of_service", txt, f"{path.name} references out_of_service")
            self.assertIsNone(re.search(r"['\"]scooter['\"]", txt), f"{path.name} uses legacy 'scooter'")
            self.assertIsNone(
                re.search(r"(users|u)\.hourly_rate\b", txt),
                f"{path.name} reads stale users.hourly_rate",
            )

    def test_3b1_access_code_generated_with_secrets_on_enrol(self):
        code = utils.generate_access_code()
        self.assertRegex(code, r"^[0-9]{6}$")

        seed.seed_db(self.db_path)
        conn = db.get_db(self.db_path)
        try:
            staff_id = conn.execute("SELECT id FROM users WHERE phone = ?", (config.DEMO_ACCOUNTS["office_staff"],)).fetchone()["id"]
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

            # 13:00-13:45 and 15:45-16:30 succeed for every instructor without shifts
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


class TestInstructorsAndPayouts(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_emp.db"
        seed_demo.seed_multi_actor_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_emp_01_owner_edit_instructor_and_status_gate(self):
        from app import create_app

        conn = db.get_db(self.db_path)
        try:
            owner_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-OWNER-1'").fetchone()["id"]
            # Base/demo seeded instructor has instructors row + categories
            inst1 = conn.execute(
                "SELECT u.id, i.licence_no, i.status FROM users u JOIN instructors i ON i.user_id = u.id WHERE u.phone = 'OPEN-INST-01'"
            ).fetchone()
            self.assertIsNotNone(inst1)
            self.assertEqual(inst1["status"], "active")

            # create_staff_account creates users + instructors + categories
            created = rules.create_staff_account(
                conn,
                actor_id=owner_id,
                name="New Instructor (OPEN)",
                phone="OPEN-NEW-INST-1",
                password="pw1",
                role="instructor",
                gender="female",
                hourly_rate_paise=45000,
                licence_no="OPEN-LIC-NEW1",
                joined_on="2026-12-01",
                categories=["car", "scooter_gearless"],
            )
            self.assertTrue(created["ok"])
            new_uid = created["user"]["id"]
            inst_row = conn.execute("SELECT * FROM instructors WHERE user_id = ?", (new_uid,)).fetchone()
            self.assertIsNotNone(inst_row)
            self.assertEqual(inst_row["hourly_rate_paise"], 45000)
            self.assertEqual(inst_row["licence_no"], "OPEN-LIC-NEW1")
            cats = [
                r["vehicle_type"]
                for r in conn.execute(
                    "SELECT vehicle_type FROM instructor_categories WHERE instructor_id = ? ORDER BY vehicle_type",
                    (new_uid,),
                ).fetchall()
            ]
            self.assertEqual(cats, ["car", "scooter_gearless"])

            # Duplicate licence_no rejected with 409
            dup_lic = rules.create_staff_account(
                conn,
                actor_id=owner_id,
                name="Other",
                phone="OPEN-NEW-INST-2",
                password="pw1",
                role="instructor",
                licence_no="OPEN-LIC-NEW1",
                categories=["car"],
            )
            self.assertFalse(dup_lic["ok"])
            self.assertEqual(dup_lic["status"], 409)

            # Duplicate phone on edit returns 409; duplicate licence on edit returns 409
            dup_phone_edit = rules.update_instructor_profile(
                conn, owner_id, new_uid, phone="OPEN-INST-01"
            )
            self.assertEqual(dup_phone_edit["status"], 409)

            dup_lic_edit = rules.update_instructor_profile(
                conn, owner_id, new_uid, licence_no=inst1["licence_no"]
            )
            self.assertEqual(dup_lic_edit["status"], 409)

            # Valid edit updates name, phone, rate, licence_no, status, categories and logs activity
            upd = rules.update_instructor_profile(
                conn,
                owner_id,
                new_uid,
                name="Updated Instructor (OPEN)",
                phone="OPEN-UPD-INST-1",
                hourly_rate_paise=50000,
                licence_no="OPEN-LIC-UPD1",
                status="inactive",
                categories=["car"],
            )
            self.assertTrue(upd["ok"])
            chk = conn.execute(
                "SELECT u.name, u.phone, i.hourly_rate_paise, i.licence_no, i.status FROM users u JOIN instructors i ON i.user_id = u.id WHERE u.id = ?",
                (new_uid,),
            ).fetchone()
            self.assertEqual(chk["name"], "Updated Instructor (OPEN)")
            self.assertEqual(chk["phone"], "OPEN-UPD-INST-1")
            self.assertEqual(chk["hourly_rate_paise"], 50000)
            self.assertEqual(chk["licence_no"], "OPEN-LIC-UPD1")
            self.assertEqual(chk["status"], "inactive")
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM activity_logs WHERE action = 'update_instructor'"
                ).fetchone()[0],
                1,
            )

            # Inactive instructor excluded from list_available_instructors
            avail_ids = [r["id"] for r in rules.list_available_instructors(conn)]
            self.assertNotIn(new_uid, avail_ids)
        finally:
            conn.close()

        # Inactive instructor blocked by role_required with 403
        app = create_app(db_path=self.db_path, testing=True)
        client = app.test_client()
        client.post("/login", data={"phone": "OPEN-UPD-INST-1", "password": "pw1"})
        resp = client.get("/calendar")
        self.assertEqual(resp.status_code, 403)
        client.post("/logout")

        # Non-owner cannot POST edit instructor route
        client.post("/login", data={"phone": "OPEN-STAFF-1", "password": config.DEMO_PASSWORD})
        self.assertEqual(
            client.post(f"/staff/{new_uid}/edit", data={"name": "Hack"}).status_code,
            403,
        )

    def test_req_pay_06_integer_paise_payout_and_owner_cost(self):
        conn = db.get_db(self.db_path)
        try:
            owner_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-OWNER-1'").fetchone()["id"]
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            learner_id = conn.execute(
                "SELECT l.id FROM learners l JOIN courses c ON c.id = l.course_id WHERE c.name = 'Car Learner'"
            ).fetchone()["id"]
            car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]

            # Rate 40001 paise/hr with one 45-min completed lesson -> (45 * 40001 + 30) // 60 = 30001 paise
            rules.update_instructor_profile(conn, owner_id, inst_id, hourly_rate_paise=40001)
            l1 = rules.book_lesson(conn, staff_id, learner_id, inst_id, car1, "2026-12-28", "08:00")["lesson"]["id"]
            conn.execute("UPDATE lessons SET status = 'completed' WHERE id = ?", (l1,))
            conn.commit()

            payout = rules.calculate_instructor_payout(conn, inst_id, "2026-12")
            self.assertTrue(payout["ok"])
            self.assertIsInstance(payout["payout_paise"], int)
            self.assertEqual(payout["hourly_rate_paise"], 40001)
            self.assertEqual(payout["payout_paise"], (45 * 40001 + 30) // 60)

            summary = rules.get_owner_dashboard_metrics(conn, period="month", ref_date="2026-12-28", year_month="2026-12")
            self.assertIsInstance(summary["total_cost_paise"], int)
            self.assertEqual(summary["total_cost_paise"], 30001)
        finally:
            conn.close()


class TestVehicleCategoriesD68(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_cats.db"
        seed_demo.seed_multi_actor_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_book_07_and_categories_enforced(self):
        conn = db.get_db(self.db_path)
        try:
            owner_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-OWNER-1'").fetchone()["id"]
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            inst1_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            inst2_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-02'").fetchone()["id"]

            # Seed has 0 'scooter' vehicles, 12 'car', 2 'scooter_gearless', 4 'bike_geared'
            counts = {
                r["vehicle_type"]: r["cnt"]
                for r in conn.execute("SELECT vehicle_type, COUNT(*) AS cnt FROM vehicles GROUP BY vehicle_type").fetchall()
            }
            self.assertNotIn("scooter", counts)
            self.assertEqual(counts.get("car"), 12)
            self.assertEqual(counts.get("scooter_gearless"), 2)
            self.assertEqual(counts.get("bike_geared"), 4)

            # Two-Wheeler courses.vehicle_type is NULL
            tw = conn.execute("SELECT id, vehicle_type FROM courses WHERE name = 'Two-Wheeler'").fetchone()
            self.assertIsNone(tw["vehicle_type"])

            # Restrict inst1_id to car only, inst2_id to bike_geared only
            rules.update_instructor_profile(conn, owner_id, inst1_id, categories=["car"])
            rules.update_instructor_profile(conn, owner_id, inst2_id, categories=["bike_geared"])

            # Register Two-Wheeler learner choosing scooter_gearless vs car (rejected)
            from app import create_app

            app = create_app(db_path=self.db_path, testing=True)
            client = app.test_client()
            bad_tw = client.post(
                "/register",
                data={
                    "name": "TW Car Bad",
                    "phone": "OPEN-TW-CAR",
                    "password": "pw1",
                    "role": "learner",
                    "course_id": tw["id"],
                    "preferred_vehicle_type": "car",
                    "signature_data": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
                    "consent_accepted": "1",
                },
                headers={"Accept": "application/json"},
            )
            self.assertEqual(bad_tw.status_code, 400)

            # Two-Wheeler learner (OPEN-LEARNER-03, scooter_gearless) cannot book a bike_geared or car
            tw_lid = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-03'"
            ).fetchone()["id"]
            gearless_v = conn.execute("SELECT id FROM vehicles WHERE vehicle_type = 'scooter_gearless' LIMIT 1").fetchone()["id"]
            geared_v = conn.execute("SELECT id FROM vehicles WHERE vehicle_type = 'bike_geared' LIMIT 1").fetchone()["id"]
            car_v = conn.execute("SELECT id FROM vehicles WHERE vehicle_type = 'car' LIMIT 1").fetchone()["id"]
            inst3_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-03'").fetchone()["id"]

            bad_bike = rules.book_lesson(conn, staff_id, tw_lid, inst3_id, geared_v, "2026-12-28", "08:00")
            self.assertEqual(bad_bike["status"], 409)
            bad_car = rules.book_lesson(conn, staff_id, tw_lid, inst1_id, car_v, "2026-12-28", "08:00")
            self.assertEqual(bad_car["status"], 409)

            # Booking scooter_gearless with inst1 (teaches car only) fails 409; with inst3 succeeds
            bad_cat = rules.book_lesson(conn, staff_id, tw_lid, inst1_id, gearless_v, "2026-12-28", "08:00")
            self.assertEqual(bad_cat["status"], 409)
            ok_tw = rules.book_lesson(conn, staff_id, tw_lid, inst3_id, gearless_v, "2026-12-28", "08:00")
            self.assertTrue(ok_tw["ok"])

            # Assigning inst2 (bike_geared only) to Car Learner fails 409
            car_lid = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            bad_asg = rules.assign_learner_instructor(conn, staff_id, car_lid, inst2_id)
            self.assertEqual(bad_asg["status"], 409)

            # Refresher find_free_slots supports bike_geared and excludes inst1 (car only)
            ref_cid = conn.execute("SELECT id FROM courses WHERE name = 'Refresher'").fetchone()["id"]
            bike_slots = rules.find_free_slots(conn, "2026-12-29", ref_cid, vehicle_type="bike_geared", limit=100)
            self.assertGreater(len(bike_slots), 0)
            for s in bike_slots:
                self.assertEqual(s["vehicle_type"], "bike_geared")
                self.assertNotEqual(s["instructor_id"], inst1_id)
        finally:
            conn.close()


class TestGstInclusiveD63D77(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_gst.db"
        seed_demo.seed_multi_actor_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_gst_02_inclusive_extraction(self):
        b = rules.compute_bill(350000, 0)
        self.assertEqual(b["school_fee_paise"], 296610)
        self.assertEqual(b["gst_amount_paise"], 53390)
        self.assertEqual(b["govt_rto_fee_paise"], 0)
        self.assertEqual(b["total_due_paise"], 350000)

        for fee in (0, 1, 59, 100, 118, 45000, 70000, 350000, 750000, 1050000):
            res = rules.compute_bill(fee, 50000)
            self.assertEqual(res["school_fee_paise"] + res["gst_amount_paise"], fee)
            self.assertEqual(res["total_due_paise"], fee + 50000)

    def test_req_pay_05_and_07_balance_due_refresher_extra_and_overpayment_cap(self):
        conn = db.get_db(self.db_path)
        try:
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
            car_lid = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            ref_lid = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-04'"
            ).fetchone()["id"]

            # Unpaid fixed-count learner shows course fee due immediately (D-77)
            h0 = rules.get_learner_payment_history(conn, car_lid)
            self.assertEqual(h0["total_due_paise"], 750000)
            self.assertEqual(h0["total_paid_paise"], 0)
            self.assertEqual(h0["balance_due_paise"], 750000)

            # Extra lesson adds GST-inclusive extra_lesson_rate_paise (45000)
            ex = rules.book_lesson(conn, staff_id, car_lid, inst_id, car1, "2026-12-28", "08:00", "extra")
            self.assertTrue(ex["ok"])
            h1 = rules.get_learner_payment_history(conn, car_lid)
            self.assertEqual(h1["total_due_paise"], 795000)

            # Partial payment: 350000 inclusive school + 50000 govt = 400000 paid
            p1 = rules.record_payment(conn, staff_id, car_lid, 350000, 50000, 400000, "cash", "2026-12-28")
            self.assertTrue(p1["ok"])
            self.assertEqual(p1["payment"]["school_fee_paise"], 296610)
            self.assertEqual(p1["payment"]["gst_amount_paise"], 53390)
            self.assertEqual(p1["payment"]["govt_rto_fee_paise"], 50000)

            h2 = rules.get_learner_payment_history(conn, car_lid)
            self.assertEqual(h2["total_due_paise"], 845000)
            self.assertEqual(h2["total_paid_paise"], 400000)
            self.assertEqual(h2["balance_due_paise"], 445000)

            # Mismatch amount_paid != school + govt returns 400
            mismatch = rules.record_payment(conn, staff_id, car_lid, 100000, 0, 118000, "cash", "2026-12-28")
            self.assertEqual(mismatch["status"], 400)

            # Overpayment above remaining balance due returns 400
            over = rules.record_payment(conn, staff_id, car_lid, 445001, 0, 445001, "cash", "2026-12-28")
            self.assertEqual(over["status"], 400)

            # Exact remaining balance succeeds -> balance_due_paise == 0
            exact = rules.record_payment(conn, staff_id, car_lid, 445000, 0, 445000, "cash", "2026-12-28")
            self.assertTrue(exact["ok"])
            self.assertEqual(rules.get_learner_payment_history(conn, car_lid)["balance_due_paise"], 0)

            # Refresher: billed for booked, completed, cancelled_late, reassigned; excluded only 'cancelled'
            self.assertEqual(rules.get_learner_payment_history(conn, ref_lid)["total_due_paise"], 0)
            for idx, st in enumerate(("booked", "completed", "cancelled_late", "reassigned", "cancelled")):
                start_hr = 7 + idx
                if start_hr >= 12:
                    start_hr += 1
                b = rules.book_lesson(conn, staff_id, ref_lid, inst_id, car1, "2026-12-29", f"{start_hr:02d}:00", "refresher")
                self.assertTrue(b["ok"], b)
                if st != "booked":
                    conn.execute("UPDATE lessons SET status = ? WHERE id = ?", (st, b["lesson"]["id"]))
            conn.commit()
            ref_hist = rules.get_learner_payment_history(conn, ref_lid)
            self.assertEqual(ref_hist["total_due_paise"], 4 * 70000)

            # Schema CHECK rejects 0 amount_paid and equality mismatch
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO payments (
                        learner_id, receipt_no, school_fee_paise, gst_amount_paise,
                        govt_rto_fee_paise, amount_paid_paise, method, recorded_by, paid_at
                    )
                    VALUES (?, 'FG-20261229-9001', 0, 0, 0, 0, 'cash', ?, '2026-12-29')
                    """,
                    (car_lid, staff_id),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO payments (
                        learner_id, receipt_no, school_fee_paise, gst_amount_paise,
                        govt_rto_fee_paise, amount_paid_paise, method, recorded_by, paid_at
                    )
                    VALUES (?, 'FG-20261229-9002', 100000, 18000, 0, 100000, 'cash', ?, '2026-12-29')
                    """,
                    (car_lid, staff_id),
                )
        finally:
            conn.close()


class TestBalancedAssignmentD70(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_asg.db"
        seed_demo.seed_multi_actor_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_asg_01_balanced_assignment_at_approval(self):
        import random

        sig = (
            "data:image/png;base64,"
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        )
        conn = db.get_db(self.db_path)
        try:
            owner_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-OWNER-1'").fetchone()["id"]
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            car_cid = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
            tw_cid = conn.execute("SELECT id FROM courses WHERE name = 'Two-Wheeler'").fetchone()["id"]

            # Make only OPEN-INST-02 and OPEN-INST-03 (both female) teach bike_geared, others car-only
            all_insts = conn.execute("SELECT id, phone FROM users WHERE role = 'instructor' ORDER BY id").fetchall()
            inst_by_phone = {r["phone"]: r["id"] for r in all_insts}
            for phone, iid in inst_by_phone.items():
                if phone in ("OPEN-INST-02", "OPEN-INST-03"):
                    rules.update_instructor_profile(conn, owner_id, iid, categories=["car", "bike_geared"])
                else:
                    rules.update_instructor_profile(conn, owner_id, iid, categories=["car"])

            # Clear assigned_instructor_id on existing learners so load starts deterministic
            conn.execute("UPDATE learners SET assigned_instructor_id = NULL")
            # Put OPEN-INST-02 on a higher load by assigning existing OPEN-LEARNER-01 to her
            l1 = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            conn.execute("UPDATE learners SET assigned_instructor_id = ? WHERE id = ?", (inst_by_phone["OPEN-INST-02"], l1))
            conn.commit()

            # Register a Two-Wheeler (bike_geared) learner with female preference
            reg1 = rules.register_applicant(
                conn,
                name="Bike Female Pref",
                phone="OPEN-ASG-01",
                password="pw1",
                role="learner",
                gender="female",
                course_id=tw_cid,
                preferred_vehicle_type="bike_geared",
                prefer_female_instructor=True,
                signature_data=sig,
                consent_accepted=True,
            )
            self.assertTrue(reg1["ok"], reg1)

            # Approve without manual instructor -> picks OPEN-INST-03 (lowest load between 02 and 03)
            rev1 = rules.review_registration(conn, staff_id, reg1["user"]["id"], "approved", docs_verified=True)
            self.assertTrue(rev1["ok"], rev1)
            self.assertEqual(rev1["assigned_instructor_id"], inst_by_phone["OPEN-INST-03"])

            # Put OPEN-INST-02 on approved leave today and OPEN-INST-03 inactive -> nobody qualifies -> 409
            today_str = rules.today_ist()
            conn.execute(
                "INSERT INTO instructor_leaves (instructor_id, start_date, end_date, reason, status, created_at) VALUES (?, ?, ?, 'Medical', 'approved', ?)",
                (inst_by_phone["OPEN-INST-02"], today_str, today_str, today_str),
            )
            rules.update_instructor_profile(conn, owner_id, inst_by_phone["OPEN-INST-03"], status="inactive")
            conn.commit()

            reg2 = rules.register_applicant(
                conn,
                name="No Qualified",
                phone="OPEN-ASG-02",
                password="pw1",
                role="learner",
                gender="female",
                course_id=tw_cid,
                preferred_vehicle_type="bike_geared",
                prefer_female_instructor=True,
                signature_data=sig,
                consent_accepted=True,
            )
            self.assertTrue(reg2["ok"])
            rev2 = rules.review_registration(conn, staff_id, reg2["user"]["id"], "approved", docs_verified=True)
            self.assertFalse(rev2["ok"])
            self.assertEqual(rev2["status"], 409)

            # Restore OPEN-INST-03 active and verify deterministic tie-break with random.Random(seed)
            rules.update_instructor_profile(conn, owner_id, inst_by_phone["OPEN-INST-03"], status="active")
            conn.execute("UPDATE instructors SET status = 'inactive' WHERE user_id != ?", (inst_by_phone["OPEN-INST-03"],))
            conn.execute("UPDATE instructors SET status = 'active' WHERE user_id IN (?, ?)", (inst_by_phone["OPEN-INST-03"], inst_by_phone["OPEN-INST-04"]))
            rules.update_instructor_profile(conn, owner_id, inst_by_phone["OPEN-INST-04"], categories=["car", "bike_geared"])
            conn.execute("UPDATE learners SET assigned_instructor_id = NULL")
            conn.commit()

            # Both 03 and 04 are female, active, teach bike_geared, load 0, not on leave
            tied_ids = sorted([inst_by_phone["OPEN-INST-03"], inst_by_phone["OPEN-INST-04"]])
            expected_id = random.Random(7).choice(tied_ids)
            reg3 = rules.register_applicant(
                conn,
                name="Tie Break",
                phone="OPEN-ASG-03",
                password="pw1",
                role="learner",
                gender="female",
                course_id=tw_cid,
                preferred_vehicle_type="bike_geared",
                prefer_female_instructor=True,
                signature_data=sig,
                consent_accepted=True,
            )
            rev3 = rules.review_registration(conn, staff_id, reg3["user"]["id"], "approved", docs_verified=True, seed=7)
            self.assertTrue(rev3["ok"], rev3)
            self.assertEqual(rev3["assigned_instructor_id"], expected_id)
        finally:
            conn.close()


class TestInstructorLeaveD67(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_leave.db"
        seed_demo.seed_multi_actor_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_lev_01_leave_approval_and_rollback(self):
        from unittest.mock import patch

        conn = db.get_db(self.db_path)
        try:
            owner_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-OWNER-1'").fetchone()["id"]
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            inst1_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            inst2_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-02'").fetchone()["id"]
            l1 = conn.execute(
                "SELECT l.id FROM learners l JOIN users u ON u.id = l.user_id WHERE u.phone = 'OPEN-LEARNER-01'"
            ).fetchone()["id"]
            car_cid = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
            l2 = rules.enrol_learner(conn, staff_id, "Leave Car Learner 2", "OPEN-LEV-L2", car_cid, password="pw1")["learner"]["id"]
            rules.assign_learner_instructor(conn, staff_id, l2, inst1_id)
            l3 = rules.enrol_learner(conn, staff_id, "Leave Car Learner 3", "OPEN-LEV-L3", car_cid, password="pw1")["learner"]["id"]
            rules.assign_learner_instructor(conn, staff_id, l3, inst1_id)
            car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
            car2 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 02'").fetchone()["id"]
            car3 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 03'").fetchone()["id"]

            # Make only inst1_id and inst2_id active so fallback behavior is controlled
            conn.execute(
                "UPDATE instructors SET status = 'inactive' WHERE user_id NOT IN (?, ?)",
                (inst1_id, inst2_id),
            )
            conn.commit()

            # Lesson A on 2026-12-28 08:00 (inside multi-day leave 2026-12-28..2026-12-29) -> moves to 2026-12-30 (skips 2026-12-29!)
            b_a = rules.book_lesson(conn, staff_id, l1, inst1_id, car1, "2026-12-28", "08:00")["lesson"]["id"]

            # Lesson B on 2026-12-29 09:00; block inst1_id on 2026-12-30 09:00 -> falls back to inst2_id on 2026-12-29 09:00
            b_b = rules.book_lesson(conn, staff_id, l2, inst1_id, car2, "2026-12-29", "09:00")["lesson"]["id"]
            rules.add_instructor_block(conn, staff_id, inst1_id, "2026-12-30", "09:00", "unavailable", duration_minutes=60)

            # Lesson C on 2026-12-29 10:00; block inst1_id on 2026-12-30 10:00 AND block inst2_id on 2026-12-29 10:00 -> needs_reschedule
            b_c = rules.book_lesson(conn, staff_id, l3, inst1_id, car3, "2026-12-29", "10:00")["lesson"]["id"]
            rules.add_instructor_block(conn, staff_id, inst1_id, "2026-12-30", "10:00", "unavailable", duration_minutes=60)
            rules.add_instructor_block(conn, staff_id, inst2_id, "2026-12-29", "10:00", "unavailable", duration_minutes=60)

            # Apply leave for inst1_id across 2026-12-28..2026-12-29
            applied = rules.apply_instructor_leave(conn, inst1_id, inst1_id, "2026-12-28", "2026-12-29", "Family event")
            self.assertTrue(applied["ok"], applied)
            leave_id = applied["leave"]["id"]
            self.assertEqual(applied["leave"]["status"], "pending")

            # Rollback test: crash during log_activity inside review_instructor_leave -> nothing committed!
            with patch("rules.log_activity", side_effect=RuntimeError("boom")):
                with self.assertRaises(RuntimeError):
                    rules.review_instructor_leave(conn, owner_id, leave_id, "approved")

            self.assertEqual(
                conn.execute("SELECT status FROM instructor_leaves WHERE id = ?", (leave_id,)).fetchone()["status"],
                "pending",
            )
            self.assertEqual(
                conn.execute("SELECT lesson_date, instructor_id, status FROM lessons WHERE id = ?", (b_a,)).fetchone()["lesson_date"],
                "2026-12-28",
            )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM activity_logs WHERE action = 'approve_leave'").fetchone()[0],
                0,
            )

            # Now approve leave cleanly
            approved = rules.review_instructor_leave(conn, owner_id, leave_id, "approved")
            self.assertTrue(approved["ok"], approved)
            self.assertEqual(approved["leave"]["status"], "approved")

            row_a = conn.execute("SELECT * FROM lessons WHERE id = ?", (b_a,)).fetchone()
            self.assertEqual(row_a["lesson_date"], "2026-12-30")
            self.assertEqual(row_a["start_time"], "08:00")
            self.assertEqual(row_a["instructor_id"], inst1_id)
            self.assertEqual(row_a["status"], "booked")

            row_b = conn.execute("SELECT * FROM lessons WHERE id = ?", (b_b,)).fetchone()
            self.assertEqual(row_b["lesson_date"], "2026-12-29")
            self.assertEqual(row_b["instructor_id"], inst2_id)
            self.assertEqual(row_b["status"], "booked")

            row_c = conn.execute("SELECT * FROM lessons WHERE id = ?", (b_c,)).fetchone()
            self.assertEqual(row_c["status"], "needs_reschedule")

            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM activity_logs WHERE action = 'approve_leave'").fetchone()[0],
                1,
            )

            # Booking on approved leave date rejected with 409, and find_free_slots skips inst1_id on 2026-12-28
            blocked_book = rules.book_lesson(conn, staff_id, l1, inst1_id, car1, "2026-12-28", "14:00")
            self.assertEqual(blocked_book["status"], 409)
            car_cid = conn.execute("SELECT id FROM courses WHERE name = 'Car Learner'").fetchone()["id"]
            slots = rules.find_free_slots(conn, "2026-12-28", car_cid, limit=100)
            self.assertTrue(all(s["instructor_id"] != inst1_id for s in slots))

            # Reject workflow on a second leave keeps lessons untouched
            applied2 = rules.apply_instructor_leave(conn, inst1_id, inst1_id, "2027-01-05", "2027-01-05", "Personal")
            self.assertTrue(applied2["ok"])
            rej = rules.review_instructor_leave(conn, owner_id, applied2["leave"]["id"], "rejected")
            self.assertTrue(rej["ok"])
            self.assertEqual(rej["leave"]["status"], "rejected")
        finally:
            conn.close()


class TestParentLookupD66(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_parent_lookup.db"
        seed_demo.seed_multi_actor_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_par_01_parent_lookup_and_lockout(self):
        from datetime import datetime, timedelta
        from app import create_app

        conn = db.get_db(self.db_path)
        try:
            staff_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-STAFF-1'").fetchone()["id"]
            inst_id = conn.execute("SELECT id FROM users WHERE phone = 'OPEN-INST-01'").fetchone()["id"]
            car1 = conn.execute("SELECT id FROM vehicles WHERE label = 'Car 01'").fetchone()["id"]
            row = conn.execute(
                """
                SELECT l.id, l.learner_code, l.access_code, l.user_id
                FROM learners l JOIN users u ON u.id = l.user_id
                WHERE u.phone = 'OPEN-LEARNER-01'
                """
            ).fetchone()
            conn.execute(
                "UPDATE users SET name = 'Aarav Sharma' WHERE id = ?",
                (row["user_id"],),
            )
            conn.execute(
                "UPDATE learners SET pickup_address = '99 Secret Colony' WHERE id = ?",
                (row["id"],),
            )
            conn.commit()
            les = rules.book_lesson(conn, staff_id, row["id"], inst_id, car1, "2026-12-28", "08:00")["lesson"]["id"]
            rules.complete_lesson(conn, inst_id, les)
            rules.save_skill_notes(conn, inst_id, les, "Smooth clutch control", ratings={"steering": 5, "clutch": 4})
            rules.record_payment(conn, staff_id, row["id"], 118000, 0, 118000, "cash", "2026-12-28")
        finally:
            conn.close()

        app = create_app(db_path=self.db_path, testing=True)
        client = app.test_client()

        # Login page has parent lookup form with learner_code and access_code; /track is removed (404)
        login_html = client.get("/login").get_data(as_text=True)
        self.assertIn('name="learner_code"', login_html)
        self.assertIn('name="access_code"', login_html)
        self.assertEqual(client.get("/track").status_code, 404)

        # Valid lookup returns 200 with first name, course, timeline, notes, ratings, and NO PII/payments
        ok_resp = client.post(
            "/parent-lookup",
            data={"learner_code": row["learner_code"], "access_code": row["access_code"]},
        )
        self.assertEqual(ok_resp.status_code, 200)
        ok_html = ok_resp.get_data(as_text=True)
        self.assertIn("Aarav", ok_html)
        self.assertNotIn("Aarav Sharma", ok_html)
        self.assertIn("Car Learner", ok_html)
        self.assertIn("Smooth clutch control", ok_html)
        self.assertIn("steering: 5/5", ok_html)
        self.assertNotIn("OPEN-LEARNER-01", ok_html)
        self.assertNotIn("99 Secret Colony", ok_html)
        self.assertNotIn("1180.00", ok_html)

        # Wrong access code, unknown learner code, and locked code return exact same generic error
        bad_code = client.post("/parent-lookup", data={"learner_code": "0000", "access_code": "123456"})
        self.assertEqual(bad_code.status_code, 400)
        err_unknown = bad_code.get_data(as_text=True)

        # 5 wrong attempts at 10:00 lock the learner_code for 15 minutes using the clock helper
        base_dt = datetime(2026, 12, 28, 10, 0, 0, tzinfo=rules.IST)
        app.config["CLOCK"] = lambda: base_dt
        errors = []
        for _ in range(5):
            r = client.post(
                "/parent-lookup",
                data={"learner_code": row["learner_code"], "access_code": "000000"},
            )
            self.assertEqual(r.status_code, 400)
            errors.append(r.get_data(as_text=True))

        # Generic error wording matches between unknown code and wrong access code
        self.assertIn(rules.PARENT_LOOKUP_GENERIC_ERROR, err_unknown)
        for h in errors:
            self.assertIn(rules.PARENT_LOOKUP_GENERIC_ERROR, h)

        # At 10:14 (14 min later), even the CORRECT access_code is rejected with the same generic error
        app.config["CLOCK"] = lambda: base_dt + timedelta(minutes=14)
        locked_resp = client.post(
            "/parent-lookup",
            data={"learner_code": row["learner_code"], "access_code": row["access_code"]},
        )
        self.assertEqual(locked_resp.status_code, 400)
        self.assertIn(rules.PARENT_LOOKUP_GENERIC_ERROR, locked_resp.get_data(as_text=True))

        # At 10:15 (15 min later), lock expires and correct access_code succeeds
        app.config["CLOCK"] = lambda: base_dt + timedelta(minutes=15)
        unlocked_resp = client.post(
            "/parent-lookup",
            data={"learner_code": row["learner_code"], "access_code": row["access_code"]},
        )
        self.assertEqual(unlocked_resp.status_code, 200)
        self.assertIn("Aarav", unlocked_resp.get_data(as_text=True))
