# 01: Requirements (Full Application)

Status values: `Draft`, `Approved`, `In progress`, `Partial`, `Done`, `Deferred`.
Each REQ maps to one or more `unittest` tests named after the REQ ID.

## Authentication, navigation, and staff

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-AUTH-01 | Users log in with phone and password. | Wrong password returns 401. Correct password sets `session['user_id']`. | Done |
| REQ-AUTH-02 | Role-restricted pages. | Instructor opening an owner page returns 403. Logged-out request returns 401. | Done |
| REQ-AUTH-03 | Login page offers one-click demo logins for each role when the demo flag is on. | Five buttons (owner, office, instructor, learner, parent). Flag off: no buttons, and `/demo-login/<role>` returns 404. | Done |
| REQ-NAV-01 | Each role sees only its own menu. A link to a page the role cannot open is not shown. Direct URL access still returns 403. | Navbar/dashboard show only role-permitted links; direct forbidden URL returns 403. | Done |
| REQ-STAFF-01 | Owner creates office staff and instructor accounts. Phone unique. Non-owner gets 403. Writes `activity_logs`. | Duplicate phone returns 409. Non-owner returns 403. Valid create writes user and `activity_logs`. | Done |

## Booking and calendar

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-BOOK-01 | Reject overlapping lessons for the same instructor or vehicle. | Overlap returns 409 and writes no row. A free slot creates one lesson row. | Done |
| REQ-BOOK-02 | Lessons only between 06:00 and 20:00, and within instructor shift. | Outside those hours returns 409. | Done |
| REQ-BOOK-03 | Optional female-instructor filter on booking. | With the flag set, only instructors with gender `female` are offered. | Done |
| REQ-BOOK-04 | Lesson length follows the course. | Car = 45 min, scooter = 30 min, Refresher = 60 min. | Done |
| REQ-BOOK-05 | Learner screen: learner books, moves and cancels own lessons with the same rules as office booking (D-26). | Learner gets 200 on own screen, cannot edit other learners (403), rules match office booking. | Done |
| REQ-BOOK-06 | Free-slot finder: pick date, course and optional female-instructor filter; the page lists free slots that pass every booking rule. | Lists only slots within shift, free of lesson overlap and lunch blocks, matching gender filter. | Done |
| REQ-BOOK-07 | Refresher bookings show a car or scooter selector. The free-slot finder filters by that choice. | Refresher booking for `scooter` returns only scooter slots; `car` returns only car slots; non-Refresher courses hide selector. | Done |
| REQ-CAL-01 | Instructor calendar: day and week views showing shift, booked lessons, lunch blocks and free 15-minute slots. | Day and week views render 15-min grid with Bootstrap utility classes; wrong role gets 403. | Done |
| REQ-CAL-02 | Lunch block: instructor or office staff marks and removes a 60-minute lunch block inside the instructor's shift. Lunch blocks stop bookings. | Block outside shift returns 409. Booking overlapping lunch block returns 409. Remove frees slots. | Done |

## Countdown and cancellation

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-CNT-01 | A booked driving or simulator lesson uses one remaining lesson. | `remaining_lessons` drops by 1 on booking. | Done |
| REQ-CNT-02 | Cancel 3 or more hours before start. | Status `cancelled`, slot free, `remaining_lessons` restored. | Done |
| REQ-CNT-03 | Cancel under 3 hours before start. | Status `cancelled_late`, slot kept, `remaining_lessons` stays decremented. | Done |
| REQ-CNT-04 | Booking with `remaining_lessons = 0` creates an extra lesson. | `is_extra = 1`, `lesson_type = 'extra'`, fee ₹450 recorded. | Done |
| REQ-CNT-05 | Simulator sessions are counted within the 20 lessons. | Simulator booking decrements the count like a driving lesson. | Done |

## Enquiries, trials, enrolment, documents, and guardians

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-ENQ-01 | Enquiry log: name, phone, source (call, walk-in, WhatsApp), interest, status (new, trial booked, enrolled, lost). Conversion rate on owner page. | List, add, and update status work for office/owner; others get 403. | Done |
| REQ-ENQ-02 | Trial lesson: book a trial from an enquiry, using the trial lesson type. | Creates a `trial` lesson using overlap, shift, and lunch block rules; sets enquiry status to `trial booked`. | Done |
| REQ-ENR-01 | Enrolment: convert an enquiry or trial into a learner with a course. | Creates user + learner with course lesson count and female-instructor flag; marks enquiry `enrolled`. | Done |
| REQ-DOC-01 | Documents: upload ID and address proof and photos to `uploads/<learner_id>/`. Stored with the file path in `learner_documents`. Served only to office, owner and the learner. | Allows pdf, jpg, png up to 5 MB; rejects others; unauthorized download returns 403. | Done |
| REQ-DOC-02 | Signature: drawn on a canvas in the browser and saved as PNG in `uploads/<learner_id>/` with the path stored on the learner. | Plain JS `static/js/signature.js` posts PNG data; file saved and `learners.signature_path` updated. | Done |
| REQ-DOC-03 | `lessons.skill_notes` is the single free-text notes field. | No template or route uses a lesson notes field/SQL column name other than `skill_notes`. | Done |
| REQ-DB-01 | The database rejects the rules listed in D-61 with `sqlite3.IntegrityError`. | `schema.sql` `CHECK` constraints reject negative `remaining_lessons`, `has_existing_ll=1` with missing LL fields, `end_time <= start_time`, invalid `gender`, and negative `payments` paise columns. | Done |
| REQ-DB-02 | The app returns 400 with a clear message before an invalid value reaches the database (gender, LL fields, time order, negative amounts). | Invalid `gender`, missing LL fields when `has_existing_ll=1`, `end_time <= start_time`, and negative amounts return HTTP 400 before SQL write; gender is lowercased on registration and staff creation. | Done |
| REQ-UX-01 | Every form returns 400 with the same page on validation failure, with every text, select, checkbox and radio value kept. | Failed form POSTs re-render the same template with HTTP 400 and sticky field values. | Draft |
| REQ-UX-02 | The error message is shown next to the field it refers to. | Inline field error renders beside the offending input on validation failure. | Draft |
| REQ-UX-03 | Signature and other canvas or hidden-data values are kept as hidden fields on re-render. | `signature_data` stays in the hidden input and `signature.js` redraws the canvas on load. | Draft |
| REQ-UX-04 | A failed submit never returns a 500 for a user input error. | Malformed numbers, missing fields, or invalid selections return 400 with an error message, never 500. | Draft |
| REQ-GUA-01 | Guardian link (D-23): parent sees only the linked learner's progress, lessons and payments. Other learners return 403. | Parent gets 200 for linked learner and 403 for unlinked learner across progress, lessons, payments, and RTO. | Done |

## Progress

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-PROG-01 | Instructor adds skill notes after a lesson (status completed). Learner and linked parent see notes for their own learner only. | Notes saved only on completed lessons (409 otherwise). Learner/parent see own notes only (403 for others). | Done |
| REQ-PROG-02 | Instructor progress view: each learner the instructor taught, with lessons completed and last note. | Instructor gets 200 showing taught learners, completed count, and latest note. | Done |

## Fleet, breakdown recovery, and reminders

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-FLT-01 | One action marks a vehicle `out_of_service`. | Vehicle status updated. | Done |
| REQ-FLT-02 | Same-day lessons on that vehicle move to free backup vehicles of the same type. | Each affected lesson gets a new vehicle, or the whole action is rolled back and returns 409. | Done |
| REQ-FLT-03 | Breakdown writes a `vehicle_incidents` row and an `activity_logs` row. | Both rows exist after success. Neither exists after rollback. | Done |
| REQ-REM-01 | Reminders page (D-18, D-28): lessons tomorrow, licence expiry within 14 days, insurance or service due within 14 days. | Items appear on reminders page for the 14-day window using Asia/Kolkata date. | Done |
| REQ-VEH-01 | Vehicle papers page: insurance and service dates, flagged within 14 days. | Overdue or due-soon vehicles are flagged on `/vehicles` screen. | Done |

## RTO stages and challans

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-RTO-01 | Stage order: `enrolled → docs_collected → ll_issued → ready_for_test → passed`, with `failed → ready_for_test` allowed after extra lessons. | Skipping a stage returns 409. | Done |
| REQ-RTO-02 | Driving test eligible on `ll_issue_date + 30 days`. | Correct date across month and year boundaries. | Done |
| REQ-RTO-03 | Licence expiry at `ll_issue_date + 180 days`. Warning shown when 14 days or fewer remain. | Warning flag correct on the boundary day. | Done |
| REQ-RTO-04 | Challan matches the lesson on that vehicle, date, and time. | Returns learner and instructor, or "no match". | Done |

## Payments, bills, and payouts

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-PAY-01 | School fee, GST, and government RTO fee stored in separate columns. | Three columns, never merged. | Done |
| REQ-PAY-02 | Office staff record a cash receipt against a learner. | `method = 'cash'`, `recorded_by` set, `receipt_no` created, `activity_logs` row written. | Done |
| REQ-PAY-03 | Receipt number format `FG-YYYYMMDD-NNNN`, unique, sequence per day. | Two entries on the same day get `0001` and `0002`. | Done |
| REQ-PAY-04 | Learner sees own payment history; method shown as "Cash" for cash entries. | Learner sees own rows only. Another learner's ID returns 403. | Done |
| REQ-PAY-05 | Balance due = total due minus total paid. | Partial payments show the correct balance. | Done |
| REQ-PAY-06 | Instructor payout = completed lesson hours × `hourly_rate`. | Only `completed` lessons counted. | Done |
| REQ-PAY-07 | Bill shows GST at 18% on the school fee, with government fees listed separately. | GST equals 18% of school fee to 2 decimals. `govt_rto_fee` has no GST. | Done |
| REQ-PAY-UI-01 | Learner and parent payment history, with method "Cash" for cash rows, and balance due. | Learner and linked parent get 200; unlinked parent gets 200 empty state (D-56); other learner gets 403. | Done |
| REQ-BILL-01 | Printable bill per payment: school fee, GST at 18% on school fee, government fee on separate lines, receipt number. | Authorized roles get 200; unauthorized role/learner gets 403. | Done |
| REQ-PAY-ONLINE | Razorpay online payment. | Deferred. `ONLINE_PAYMENTS_ENABLED = False`. No Razorpay code runs. | Deferred |

## Owner view and reports

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-OWN-01 | Owner sees income per course and cost per car for the month. | Totals match the `payments` and `lessons` rows. Owner role only. | Done |
| REQ-ROL-01 | Owner dashboard with income per course, cost per car, first-attempt pass rate and enquiry-to-learner conversion for the month, filterable by today, this week and this month. | Owner gets 200 with period filter; non-owner gets 403. | Done |
| REQ-OWN-02 | Owner reports page: printable table of the same figures. | Printable HTML report loads 200 for owner and 403 for non-owner. | Done |

## Setup, backup, clock, and UI

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-SET-01 | App runs offline. | Pages load with Wi-Fi off. Bootstrap loads from `static/`. | Done |
| REQ-SET-02 | Seed script creates courses, demo users, and vehicles. | Re-running it rebuilds the database. | Done |
| REQ-SET-03 | "Now" is Asia/Kolkata fixed +05:30 (D-20). Tested with a fixed clock. | Fixed clock test checks 3-hour cancellation rule in IST. | Done |
| REQ-BKP-01 | One-click backup to `backups/` with a timestamped filename. Git-ignored. | Backup opens as a valid SQLite DB; `backups/` in `.gitignore`; non-owner gets 403. | Done |
| REQ-SEED-03 | Demo seed: a 7 AM rush on `DEMO_DATE` with at least 15 learners booked across instructors and cars, one instructor with a lunch block, and Car 7 with lessons on `DEMO_DATE` ready for the breakdown demo. Placeholder data only (D-29). | Seed passes assertions for 15+ learners at 07:00, lunch block, Car 7 lessons, assigned instructors (D-50), IST dates (D-54), and placeholder labels. | Done |
| REQ-UI-01 | Minimalist login page with product caption, form, and a labelled demo section. | Page loads offline. No demo password appears in the HTML. | Done |
| REQ-UI-02 | Every page uses local Bootstrap, has no `http://` or `https://` reference, and returns 200 for allowed roles. | Automated check across all screens verifies 200, 403/401, and zero external URLs. | Done |
| REQ-REG-01 | Registration page on the login page. Creates a pending learner or parent. Duplicate phone returns 409. Pending users cannot log in (403 with a clear message). | Form creates `pending` user; duplicate phone -> 409; pending login -> 403. | Done |
| REQ-REG-02 | Office staff approve or reject pending registrations. Approval writes `activity_logs`. Non-office gets 403. | Office verifies docs (`docs_verified` required) & optional LL/instructor, approves/rejects pending queue; logs `activity_logs`; non-office -> 403. | Done |
| REQ-SESS-01 | Instructor dashboard shows the current session card and next lesson (D-33). Tested with a fixed clock. | Shows active lesson, next lesson, or "No lesson now." using fixed IST clock. | Done |
| REQ-OWN-03 | Owner panel contains no calendar link or calendar route. Test that `/owner-calendar` and any calendar link return 404 or are absent. | Owner nav/dashboard have no `/calendar` link; `/owner-calendar` returns 404; owner `/calendar` returns 403. | Done |
| REQ-MON-01 | All money columns are integer paise. Test that 3500.00 rupees is stored as 350000 and that totals never show floating-point drift (e.g. 3499.9999). | `*_paise` INTEGER columns; GST `(fee * 18 + 50) // 100`; `rupees(paise)` helper. | Done |
| REQ-SEED-04 | `seed.py` loads only the base data. `seed_demo.py` adds demo scenarios. Running `seed.py` twice produces identical counts and no duplicates. | Base seed has 4 courses, 4 demo logins, 18 vehicles, 0 learners, 0 lessons/payments; uses `rules.today_ist()` (D-54); idempotent. | Done |
| REQ-DEM-01 | Demo clock set and reset, owner and office only, 404 when demo off. | Sets/resets fixed IST datetime used by app "now"; 404 when flag off; 403 for non-owner/office. | Done |
| REQ-REG-03 | Registration shows the plan table with fees from `courses`. | Renders all 4 courses (`Two-Wheeler` renamed per D-52) with brief `fee_paise` (D-48) formatted via `rupees()`. | Done |
| REQ-REG-04 | Registration requires documents, signature, and consent per D-49. Missing items block submission with a clear message. | Car Learner/Car+Licence require ID+address+photo+signature+consent; Two-Wheeler requires signature+consent (docs optional); Refresher needs ID+consent. | Done |
| REQ-LES-01 | Lesson timeline per course, with the learner's current lesson marked. | Learner and instructor see ordered `lesson_plans` rows with current lesson highlighted. | Done |
| REQ-LES-02 | Learner requests an assessment for a lesson. Office sees and closes requests. Each action writes `activity_logs`. | Create & close requests persist rows and write `activity_logs`; wrong role gets 403. | Done |
| REQ-PROG-03 | Instructor skill ratings (1 to 5) saved with free-text notes per lesson. | Saves ratings in `lesson_ratings` (CHECK 1–5) for the 5 skills alongside notes. | Done |
| REQ-SEED-05 | Demo seed contains no learner logins. Parent demo login has no linked learner until staff link one. | `learner` absent from `DEMO_ACCOUNTS`, `/demo-login/learner` returns 404, base parent has 0 links. | Done |
| REQ-CLK-01 | Every mutating `rules.py` function accepts `clock=None` and uses it for all timestamps. | With a demo clock set to `2026-12-21 06:00`, a cancellation and a payment record show that date in `activity_logs`. | Done |
| REQ-CLK-02 | `app.py` passes the demo clock to every mutating call. | Calling booking (`POST /lessons` / `POST /bookings`) with the demo clock active writes `activity_logs.created_at` using the demo date (D-53). | Done |
