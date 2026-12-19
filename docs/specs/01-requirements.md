# 01: Requirements (Round 2)

Status values: `Draft`, `Approved`, `In progress`, `Done`, `Deferred`.
Each REQ maps to one or more `unittest` tests named after the REQ ID.

## Authentication and roles

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-AUTH-01 | Users log in with phone and password. | Wrong password returns 401. Correct password sets `session['user_id']`. | Done |
| REQ-AUTH-02 | Role-restricted pages. | Instructor opening an owner page returns 403. Logged-out request returns 401. | Done |

## Booking

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-BOOK-01 | Reject overlapping lessons for the same instructor or vehicle. | Overlap returns 409 and writes no row. A free slot creates one lesson row. | Done |
| REQ-BOOK-02 | Lessons only between 06:00 and 20:00, and within instructor shift. | Outside those hours returns 409. | Done |
| REQ-BOOK-03 | Optional female-instructor filter on booking. | With the flag set, only instructors with gender `female` are offered. | Done |
| REQ-BOOK-04 | Lesson length follows the course. | Car = 45 min, scooter = 30 min, Refresher = 60 min. | Done |

## Countdown and cancellation

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-CNT-01 | A booked driving or simulator lesson uses one remaining lesson. | `remaining_lessons` drops by 1 on booking. | Done |
| REQ-CNT-02 | Cancel 3 or more hours before start. | Status `cancelled`, slot free, `remaining_lessons` restored. | Done |
| REQ-CNT-03 | Cancel under 3 hours before start. | Status `cancelled_late`, slot kept, `remaining_lessons` stays decremented. | Done |
| REQ-CNT-04 | Booking with `remaining_lessons = 0` creates an extra lesson. | `is_extra = 1`, `lesson_type = 'extra'`, fee ₹450 recorded. | Done |
| REQ-CNT-05 | Simulator sessions are counted within the 20 lessons. | Simulator booking decrements the count like a driving lesson. | Done |

## Breakdown recovery

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-FLT-01 | One action marks a vehicle `out_of_service`. | Vehicle status updated. | Done |
| REQ-FLT-02 | Same-day lessons on that vehicle move to free backup vehicles of the same type. | Each affected lesson gets a new vehicle, or the whole action is rolled back and returns 409. | Done |
| REQ-FLT-03 | Breakdown writes a `vehicle_incidents` row and an `activity_logs` row. | Both rows exist after success. Neither exists after rollback. | Done |

## RTO stages and challans

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-RTO-01 | Stage order: `enrolled → docs_collected → ll_issued → ready_for_test → passed`, with `failed → ready_for_test` allowed after extra lessons. | Skipping a stage returns 409. | Done |
| REQ-RTO-02 | Driving test eligible on `ll_issue_date + 30 days`. | Correct date across month and year boundaries. | Done |
| REQ-RTO-03 | Licence expiry at `ll_issue_date + 180 days`. Warning shown when 14 days or fewer remain. | Warning flag correct on the boundary day. | Done |
| REQ-RTO-04 | Challan matches the lesson on that vehicle, date, and time. | Returns learner and instructor, or "no match". | Done |

## Payments and payouts

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-PAY-01 | School fee, GST, and government RTO fee stored in separate columns. | Three columns, never merged. | Done |
| REQ-PAY-02 | Office staff record a cash receipt against a learner. | `method = 'cash'`, `recorded_by` set, `receipt_no` created, `activity_logs` row written. | Done |
| REQ-PAY-03 | Receipt number format `FG-YYYYMMDD-NNNN`, unique, sequence per day. | Two entries on the same day get `0001` and `0002`. | Done |
| REQ-PAY-04 | Learner sees own payment history; method shown as "Cash" for cash entries. | Learner sees own rows only. Another learner's ID returns 403. | Done |
| REQ-PAY-05 | Balance due = total due minus total paid. | Partial payments show the correct balance. | Done |
| REQ-PAY-06 | Instructor payout = completed lesson hours × `hourly_rate`. | Only `completed` lessons counted. | Done |
| REQ-PAY-07 | Bill shows GST at 18% on the school fee, with government fees listed separately. | GST equals 18% of school fee to 2 decimals. govt_rto_fee has no GST. | Done |
| REQ-PAY-ONLINE | Razorpay online payment. | Deferred. `ONLINE_PAYMENTS_ENABLED = False`. No Razorpay code runs. | Deferred |

## Owner view

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-OWN-01 | Owner sees income per course and cost per car for the month. | Totals match the `payments` and `lessons` rows. Owner role only. | Done |

## Setup (not a user requirement, tracked for the demo)

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-SET-01 | App runs offline. | Pages load with Wi-Fi off. Bootstrap loads from `static/`. | Done |
| REQ-SET-02 | Seed script creates courses, demo users, and vehicles. | Re-running it rebuilds the database. | Done |


REQ-AUTH-03	Login page offers one-click demo logins for each role when the demo flag is on.	Five buttons (owner, office, instructor, learner, parent). Clicking one logs in as that seeded user. Flag off: no buttons, and /demo-login/<role> returns 404.	Done
REQ-UI-01	Minimalist login page with product caption, form, and a labelled demo section.	Page loads offline. No demo password appears in the HTML.	Done
REQ-SET-03	"Now" for cancellation and challan matching uses Asia/Kolkata (UTC+05:30, fixed offset).	A test sets a fixed time and checks the 3-hour cancellation rule.	Draft
REQ-BKP-01	One-click database backup to backups/ with a timestamped filename.	Backup file opens as a valid SQLite database. backups/ is git-ignored.	Draft
REQ-STAFF-01	Owner creates office staff and instructor accounts.	Phone must be unique. Non-owner gets 403. Each creation writes an activity_logs row.	Draft
REQ-BILL-01	Printable bill page for each payment, with GST and government fees on separate lines.	Bill shows school fee, GST (18% of school fee), and RTO fee separately.	Draft
REQ-REM-01	In-app reminders list: lessons tomorrow, licence expiry within 14 days, insurance or service due within 14 days.	Items appear on the reminders page for the correct window.	Draft
REQ-VEH-01	Vehicle papers list showing insurance and service due dates, flagged when within 14 days.	Overdue or due-soon vehicles are flagged.	Draft
REQ-PROG-01	Instructor adds skill notes after a lesson. Learner and parent see progress.	Notes saved on the lesson. Learner sees own notes only.	Draft
REQ-BOOK-05	Learner books and moves their own lessons on a screen.	Uses the same overlap, shift, and countdown rules as office booking.	Draft
REQ-SEED-03	Demo seed includes a 7 AM rush on a fixed demo date and Car 7 with lessons ready for the breakdown demo.	Seed is marked placeholder data. No real names or numbers.	Draft