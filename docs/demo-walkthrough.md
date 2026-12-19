# FirstGear Round 2 Demo Walkthrough

## 1. Offline Preparation (Before Jury Demo)

1. Turn **Wi-Fi off** (or unplug Ethernet).
2. Activate the virtual environment and rebuild the demo database:
   ```powershell
   .\.venv\Scripts\Activate.ps1
   $env:FIRSTGEAR_DEMO_PASSWORD = "demo-open-change-me"
   python seed.py
   ```
3. Run the automated verification suite:
   ```powershell
   python -m unittest discover -s tests -v
   ```
4. Start the local Flask server:
   ```powershell
   python app.py
   ```
5. Open `http://127.0.0.1:5000/login` in the browser and verify in DevTools → Network that `bootstrap.min.css` and `bootstrap.bundle.min.js` load from `/static/` with status `200` and zero external requests.

## 2. Demo Login Accounts (OPEN Placeholders)

All accounts use the password from `FIRSTGEAR_DEMO_PASSWORD` (default placeholder: `demo-open-change-me`):
- Owner: `OPEN-OWNER-1`
- Office Staff: `OPEN-STAFF-1`
- Instructor (female): `OPEN-INST-01`
- Learner (Car Learner, 20 remaining): `OPEN-LEARNER-01`
- Learner (Car + Licence, 0 remaining): `OPEN-LEARNER-02`
- Learner (Scooter Learner, 20 remaining): `OPEN-LEARNER-03`
- Learner (Refresher, NULL countdown): `OPEN-LEARNER-04`

## 3. Five Invariants Walkthrough

1. **Zero double-booking (`REQ-BOOK-01..04`)**
   - Book `Car Learner` with `OPEN-INST-01` and `Car 01` at `08:00` (`POST /lessons`) → returns `200`, `end_time = 08:45`.
   - Attempt an overlapping slot at `08:30` for the same instructor or vehicle → returns `409`, no row added.
   - Attempt `05:30` or off-shift `14:00` → returns `409`.
   - Query `GET /instructors?female_only=1` → returns only female instructors.

2. **Lesson countdown & late cancel (`REQ-CNT-01..05`)**
   - Booking a `driving` or `simulator` lesson decrements `remaining_lessons` by 1.
   - Cancelling `>= 3h` before start sets `cancelled`, frees the slot, and restores the count.
   - Cancelling `< 3h` before start sets `cancelled_late`, keeps the slot blocked, and keeps the count used.
   - Booking for `OPEN-LEARNER-02` (`remaining_lessons = 0`) creates `lesson_type = 'extra'`, `is_extra = 1`, `extra_fee = 450`.

3. **Breakdown recovery (`REQ-FLT-01..03`)**
   - `POST /vehicles/<id>/breakdown` marks the vehicle `out_of_service`, reassigns same-day `booked` lessons to free backup vehicles of the same type (`status` stays `booked` per D-3), and logs both `vehicle_incidents` and `activity_logs` in one transaction.
   - When no backup exists, the entire transaction rolls back and returns `409`.

4. **RTO stages & challan tracing (`REQ-RTO-01..04`)**
   - `POST /learners/<id>/stage` enforces `enrolled → docs_collected → ll_issued → ready_for_test → passed` (plus `ready_for_test → failed → ready_for_test` per D-14). Skipping returns `409`.
   - `GET /learners/<id>/rto` shows `test_eligible_date = ll_issue_date + 30 days`, `expiry_date = ll_issue_date + 180 days`, and `warning = true` when `<= 14` days remain.
   - `POST /challans` matches the lesson covering `[start_time, end_time)` on that vehicle and date.

5. **Split-fee billing, GST & payouts (`REQ-PAY-01..07`, `REQ-OWN-01`)**
   - `POST /payments` stores `school_fee`, `gst_amount` (`ROUND(school_fee * 0.18, 2)` — never on `govt_rto_fee`), and `govt_rto_fee` separately with daily receipt numbers `FG-YYYYMMDD-NNNN`.
   - Learners open `/learners/<id>/payments` to see only their own rows (method labelled `Cash`) and balance due; requesting another learner returns `403`.
   - Owner opens `/owner` for monthly income per course and completed-lesson cost per car (`403` for non-owners).
   - `GET /instructors/<id>/payout?month=YYYY-MM` returns completed hours × `hourly_rate` (`409` if rate is missing).
   - `ONLINE_PAYMENTS_ENABLED = False`; Razorpay requests return `409`.

## 4. Still OPEN (Confirm With Owner Before Production)

- Course fees (currently `0` placeholders for Car Learner, Car + Licence, Scooter Learner; `700` for Refresher per D-11).
- Whether course fees are GST-inclusive or GST-exclusive (`D-15`).
- Real instructor names, phones, and hourly rates (`NULL` in seed).
- Real vehicle registration numbers, insurance expiry, and next service dates (`NULL` in seed).
- Refresher package size (`D-11`) and Car + Licence lesson count (`D-12`).
