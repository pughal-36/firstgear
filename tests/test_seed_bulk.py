"""Tests for seed_bulk.py covering all Reviewer 6 data realism invariants (REQ-SEED-06, D-75)."""
import importlib.util
import sqlite3
import tempfile
import unittest
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import config
import db
import rules
import seed


def _load_seed_bulk():
    import seed_bulk

    return seed_bulk


def _to_min(hhmm):
    h, m = (int(x) for x in hhmm.split(":"))
    return h * 60 + m


def _overlaps(s1, e1, s2, e2):
    return s1 < e2 and s2 < e1


class TestSeedBulkInvariants(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_bulk_200.db"
        seed.seed_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_req_seed_06_bulk_200_invariants(self):
        seed_bulk = _load_seed_bulk()
        seed_bulk.seed_bulk_db(self.db_path, count=200)

        conn = db.get_db(self.db_path)
        try:
            # 1. Exact learner count + idempotency
            learners = conn.execute(
                """
                SELECT l.*, u.name, u.phone, u.gender,
                       c.name AS course_name, c.total_lessons AS course_total,
                       c.lesson_minutes, c.vehicle_type AS course_vehicle_type,
                       c.fee_paise, c.extra_lesson_rate_paise
                FROM learners l
                JOIN users u ON u.id = l.user_id
                JOIN courses c ON c.id = l.course_id
                ORDER BY l.id
                """
            ).fetchall()
            self.assertEqual(len(learners), 200)

            # Re-run seed_bulk -> idempotent (no duplicates, exact same counts)
            seed_bulk.seed_bulk_db(self.db_path, count=200)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM learners").fetchone()[0], 200)
            les_cnt_after = conn.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
            pay_cnt_after = conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0]
            self.assertGreater(les_cnt_after, 400)
            self.assertGreater(pay_cnt_after, 100)

            # 2. Reserved phones avoid owner/staff/parent/instructor phones; codes unique; no "OPEN"
            reserved_staff_phones = {
                r["phone"]
                for r in conn.execute("SELECT phone FROM users WHERE role != 'learner'").fetchall()
            }
            learner_phones = set()
            learner_codes = set()
            access_codes = set()
            for l in learners:
                self.assertNotIn("OPEN", l["name"])
                self.assertNotIn(l["phone"], reserved_staff_phones)
                self.assertNotIn(l["phone"], ("9000000001", "9000000002", "9300000001"))
                learner_phones.add(l["phone"])
                self.assertRegex(l["learner_code"], r"^[0-9]{4}$")
                self.assertRegex(l["access_code"], r"^[0-9]{6}$")
                learner_codes.add(l["learner_code"])
                access_codes.add(l["access_code"])
                self.assertIsNotNone(l["assigned_instructor_id"])
            self.assertEqual(len(learner_phones), 200)
            self.assertEqual(len(learner_codes), 200)
            self.assertEqual(len(access_codes), 200)

            # 3. Instructor categories & gender map + load balancing (no instructor > 1.5x average)
            inst_rows = conn.execute(
                """
                SELECT u.id, u.name, u.gender
                FROM instructors i
                JOIN users u ON u.id = i.user_id
                WHERE i.status = 'active'
                """
            ).fetchall()
            self.assertEqual(len(inst_rows), 10)
            inst_gender = {r["id"]: r["gender"] for r in inst_rows}
            inst_cats = {}
            for r in inst_rows:
                inst_cats[r["id"]] = {
                    c["vehicle_type"]
                    for c in conn.execute(
                        "SELECT vehicle_type FROM instructor_categories WHERE instructor_id = ?",
                        (r["id"],),
                    ).fetchall()
                }
            load_counter = Counter(l["assigned_instructor_id"] for l in learners)
            avg_load = len(learners) / len(inst_rows)
            for iid, cnt in load_counter.items():
                self.assertLessEqual(
                    cnt,
                    1.5 * avg_load,
                    f"Instructor {iid} overloaded: {cnt} > {1.5 * avg_load}",
                )

            # 4. LL / test date consistency (test_date >= ll_issue_date + 30 days)
            for l in learners:
                if l["test_date"]:
                    self.assertIsNotNone(l["ll_issue_date"], f"Learner {l['id']} has test_date without ll_issue_date")
                    ll_dt = date.fromisoformat(l["ll_issue_date"])
                    t_dt = date.fromisoformat(l["test_date"])
                    self.assertGreaterEqual((t_dt - ll_dt).days, 30)
                if l["prefer_female_instructor"]:
                    self.assertEqual(inst_gender[l["assigned_instructor_id"]], "female")
                if l["preferred_vehicle_type"]:
                    self.assertIn(l["preferred_vehicle_type"], inst_cats[l["assigned_instructor_id"]])

            # 5. Lessons: working hours, no lunch overlap, durations match course,
            #    no overlaps (instructor, vehicle, learner), DEMO_DATE 07:00-09:00 free,
            #    categories & female preference respected, approved leaves & blocks respected
            lessons = conn.execute(
                """
                SELECT les.*, v.vehicle_type, c.lesson_minutes, c.name AS course_name,
                       l.prefer_female_instructor
                FROM lessons les
                JOIN vehicles v ON v.id = les.vehicle_id
                JOIN learners l ON l.id = les.learner_id
                JOIN courses c ON c.id = l.course_id
                ORDER BY les.lesson_date, les.start_time, les.id
                """
            ).fetchall()
            op_start = _to_min(config.OPERATING_START)
            op_end = _to_min(config.OPERATING_END)
            lunch_start = _to_min(config.LUNCH_START)
            lunch_end = _to_min(config.LUNCH_END)
            demo_date = config.DEMO_DATE

            inst_slots = defaultdict(list)
            veh_slots = defaultdict(list)
            learner_slots = defaultdict(list)
            consumed_by_learner = Counter()
            sim_by_learner = Counter()
            lesson_status_by_id = {}

            approved_leaves = conn.execute(
                "SELECT instructor_id, start_date, end_date FROM instructor_leaves WHERE status = 'approved'"
            ).fetchall()
            blocks = conn.execute(
                "SELECT instructor_id, block_date, start_time, end_time FROM instructor_blocks"
            ).fetchall()

            for les in lessons:
                lesson_status_by_id[les["id"]] = les["status"]
                s = _to_min(les["start_time"])
                e = _to_min(les["end_time"])
                self.assertGreaterEqual(s, op_start)
                self.assertLessEqual(e, op_end)
                self.assertFalse(_overlaps(s, e, lunch_start, lunch_end), f"Lunch overlap in lesson {les['id']}")
                self.assertEqual(e - s, les["lesson_minutes"], f"Duration mismatch in lesson {les['id']}")
                self.assertIn(les["vehicle_type"], inst_cats[les["instructor_id"]])
                if les["prefer_female_instructor"]:
                    self.assertEqual(inst_gender[les["instructor_id"]], "female")

                if les["lesson_date"] == demo_date and les["status"] in ("booked", "completed", "cancelled_late", "reassigned"):
                    self.assertFalse(_overlaps(s, e, _to_min("07:00"), _to_min("09:00")), "DEMO_DATE 07:00-09:00 must be free")

                for lv in approved_leaves:
                    if lv["instructor_id"] == les["instructor_id"] and lv["start_date"] <= les["lesson_date"] <= lv["end_date"]:
                        self.fail(f"Lesson {les['id']} inside approved leave")
                for blk in blocks:
                    if blk["instructor_id"] == les["instructor_id"] and blk["block_date"] == les["lesson_date"]:
                        self.assertFalse(_overlaps(s, e, _to_min(blk["start_time"]), _to_min(blk["end_time"])))

                if les["status"] in ("booked", "completed", "cancelled_late", "reassigned"):
                    for other_s, other_e in inst_slots[(les["instructor_id"], les["lesson_date"])]:
                        self.assertFalse(_overlaps(s, e, other_s, other_e), f"Instructor overlap on lesson {les['id']}")
                    inst_slots[(les["instructor_id"], les["lesson_date"])].append((s, e))

                    for other_s, other_e in veh_slots[(les["vehicle_id"], les["lesson_date"])]:
                        self.assertFalse(_overlaps(s, e, other_s, other_e), f"Vehicle overlap on lesson {les['id']}")
                    veh_slots[(les["vehicle_id"], les["lesson_date"])].append((s, e))

                    for other_s, other_e in learner_slots[(les["learner_id"], les["lesson_date"])]:
                        self.assertFalse(_overlaps(s, e, other_s, other_e), f"Learner overlap on lesson {les['id']}")
                    learner_slots[(les["learner_id"], les["lesson_date"])].append((s, e))

                    if not les["is_extra"]:
                        consumed_by_learner[les["learner_id"]] += 1
                    if les["lesson_type"] == "simulator":
                        sim_by_learner[les["learner_id"]] += 1

            # 6. Remaining lessons = total - consumed; Refresher NULL; simulators <= 4
            for l in learners:
                if l["course_name"] == "Refresher":
                    self.assertIsNone(l["total_lessons"])
                    self.assertIsNone(l["remaining_lessons"])
                else:
                    self.assertEqual(l["remaining_lessons"], l["total_lessons"] - consumed_by_learner[l["id"]])
                    self.assertGreaterEqual(l["remaining_lessons"], 0)
                self.assertLessEqual(sim_by_learner[l["id"]], 4)

            # 7. Ratings only on completed lessons
            for r in conn.execute("SELECT lesson_id, rating FROM lesson_ratings").fetchall():
                self.assertEqual(lesson_status_by_id[r["lesson_id"]], "completed")
                self.assertTrue(1 <= r["rating"] <= 5)

            # 8. Payments within caps & exact D-63/D-77 math
            for l in learners:
                totals = rules._compute_learner_due_and_paid(conn, l["id"])
                self.assertLessEqual(totals["total_paid_paise"], totals["total_due_paise"])
            for p in conn.execute("SELECT * FROM payments").fetchall():
                self.assertGreater(p["amount_paid_paise"], 0)
                self.assertEqual(
                    p["amount_paid_paise"],
                    p["school_fee_paise"] + p["gst_amount_paise"] + p["govt_rto_fee_paise"],
                )
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
