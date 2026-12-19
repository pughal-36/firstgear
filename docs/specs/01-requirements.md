# 01: Requirements (Round 2)

Status values: `Draft`, `Approved`, `In progress`, `Done`, `Deferred`.
Each REQ maps to one or more `unittest` tests named after the REQ ID.

## Authentication and roles

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-AUTH-01 | Users log in with phone and password. | Wrong password returns 401. Correct password sets `session['user_id']`. | Draft |
| REQ-AUTH-02 | Role-restricted pages. | Instructor opening an owner page returns 403. Logged-out request returns 401. | Draft |

## Booking

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-BOOK-01 | Reject overlapping lessons for the same instructor or vehicle. | Overlap returns 409 and writes no row. A free slot creates one lesson row. | Draft |
| REQ-BOOK-02 | Lessons only between 06:00 and 20:00, and within instructor shift. | Outside those hours returns 409. | Draft |
| REQ-BOOK-03 | Optional female-instructor filter on booking. | With the flag set, only instructors with gender `female` are offered. | Draft |
| REQ-BOOK-04 | Lesson length follows the course. | Car = 45 min, scooter = 30 min, Refresher = 60 min. | Draft |

## Countdown and cancellation

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-CNT-01 | A booked driving or simulator lesson uses one remaining lesson. | `remaining_lessons` drops by 1 on booking. | Draft |
| REQ-CNT-02 | Cancel 3 or more hours before start. | Status `cancelled`, slot free, `remaining_lessons` restored. | Draft |
| REQ-CNT-03 | Cancel under 3 hours before start. | Status `cancelled_late`, slot kept, `remaining_lessons` stays decremented. | Draft |
| REQ-CNT-04 | Booking with `remaining_lessons = 0` creates an extra lesson. | `is_extra = 1`, `lesson_type = 'extra'`, fee ₹450 recorded. | Draft |
| REQ-CNT-05 | Simulator sessions are counted within the 20 lessons. | Simulator booking decrements the count like a driving lesson. | Draft |

## Breakdown recovery

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-FLT-01 | One action marks a vehicle `out_of_service`. | Vehicle status updated. | Draft |
| REQ-FLT-02 | Same-day lessons on that vehicle move to free backup vehicles of the same type. | Each affected lesson gets a new vehicle, or the whole action is rolled back and returns 409. | Draft |
| REQ-FLT-03 | Breakdown writes a `vehicle_incidents` row and an `activity_logs` row. | Both rows exist after success. Neither exists after rollback. | Draft |

## RTO stages and challans

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-RTO-01 | Stage order: `enrolled → docs_collected → ll_issued → ready_for_test → passed`, with `failed → ready_for_test` allowed after extra lessons. | Skipping a stage returns 409. | Draft |
| REQ-RTO-02 | Driving test eligible on `ll_issue_date + 30 days`. | Correct date across month and year boundaries. | Draft |
| REQ-RTO-03 | Licence expiry at `ll_issue_date + 180 days`. Warning shown when 14 days or fewer remain. | Warning flag correct on the boundary day. | Draft |
| REQ-RTO-04 | Challan matches the lesson on that vehicle, date, and time. | Returns learner and instructor, or "no match". | Draft |

## Payments and payouts

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-PAY-01 | School fee, GST, and government RTO fee stored in separate columns. | Three columns, never merged. | Draft |
| REQ-PAY-02 | Office staff record a cash receipt against a learner. | `method = 'cash'`, `recorded_by` set, `receipt_no` created, `activity_logs` row written. | Draft |
| REQ-PAY-03 | Receipt number format `FG-YYYYMMDD-NNNN`, unique, sequence per day. | Two entries on the same day get `0001` and `0002`. | Draft |
| REQ-PAY-04 | Learner sees own payment history; method shown as "Cash" for cash entries. | Learner sees own rows only. Another learner's ID returns 403. | Draft |
| REQ-PAY-05 | Balance due = total due minus total paid. | Partial payments show the correct balance. | Draft |
| REQ-PAY-06 | Instructor payout = completed lesson hours × `hourly_rate`. | Only `completed` lessons counted. | Draft |
| REQ-PAY-07 | Bill shows GST at 18% on the school fee, with government fees listed separately. | GST equals 18% of school fee to 2 decimals. govt_rto_fee has no GST. | Draft |
| REQ-PAY-ONLINE | Razorpay online payment. | Deferred. `ONLINE_PAYMENTS_ENABLED = False`. No Razorpay code runs. | Deferred |

## Owner view

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-OWN-01 | Owner sees income per course and cost per car for the month. | Totals match the `payments` and `lessons` rows. Owner role only. | Draft |

## Setup (not a user requirement, tracked for the demo)

| ID | Requirement | Acceptance criteria | Status |
|---|---|---|---|
| REQ-SET-01 | App runs offline. | Pages load with Wi-Fi off. Bootstrap loads from `static/`. | Draft |
| REQ-SET-02 | Seed script creates courses, demo users, and vehicles. | Re-running it rebuilds the database. | Draft |