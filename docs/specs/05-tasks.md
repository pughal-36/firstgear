# 05: Task list

Work top to bottom in turbo mode. Each task: failing tests first, code, all tests pass, commit, push, then next task.

## Full Application (D-30 to D-34 applied)
- **T11** Foundation: `REQ-NAV-01`, `REQ-SET-03`, `REQ-BKP-01`, `REQ-STAFF-01`, `REQ-UI-02` (existing, verified with new schema/money).
- **T12** Registration: `REQ-REG-01`, `REQ-REG-02`
  Registration form on the login page (`pending` learner or parent, duplicate phone -> 409, pending login -> 403). Office approval/rejection queue writes `activity_logs` (non-office -> 403).
- **T13** Instructor session card: `REQ-SESS-01`
  Current lesson and next lesson (or "No lesson now.") on instructor dashboard (D-33), tested with fixed IST clock.
- **T14** Owner panel cleanup: `REQ-OWN-03`
  Remove calendar links and routes from owner role. `/owner-calendar` returns 404.
- **T15** Instructor calendar (instructor role only): `REQ-CAL-01`, `REQ-CAL-02`
  Day and week views, 15-min grid, lunch block add and remove. Lunch blocks reject bookings.
- **T16** Booking screens: `REQ-BOOK-05`, `REQ-BOOK-06`
  Office booking with free-slot finder. Learner book, move, and cancel page.
- **T17** Enquiries, trials, enrolment, documents, signature: `REQ-ENQ-01`, `REQ-ENQ-02`, `REQ-ENR-01`, `REQ-DOC-01`, `REQ-DOC-02`, `REQ-GUA-01`
  Upload types pdf, jpg, png, max 5 MB. Signature in `static/js/signature.js`.
- **T18** Progress, money views, reminders, fleet: `REQ-PROG-01`, `REQ-PROG-02`, `REQ-ROL-01`, `REQ-OWN-02`, `REQ-PAY-UI-01`, `REQ-BILL-01`, `REQ-REM-01`, `REQ-VEH-01`
- **T19** Demo: `REQ-SEED-04` (base `seed.py`), `REQ-SEED-03` (`seed_demo.py` with 7 AM rush on `DEMO_DATE`, lunch block, linked parent, Car 7 breakdown). Update `docs/demo-walkthrough.md`.

## Deferred
`REQ-PAY-ONLINE` (Razorpay behind `ONLINE_PAYMENTS_ENABLED = False`).
