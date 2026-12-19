# 05: Task list

Work top to bottom in turbo mode. Each task: failing tests first, code, all tests pass, commit, push, then next task.

## Completed
- **T10** (Done) Core invariants backend, login UI with demo access, offline check, and Round 2 walkthrough (prior T0–T9).

## Full Application Scope
- **T11** Foundation: `REQ-NAV-01`, `REQ-SET-03`, `REQ-BKP-01`, `REQ-STAFF-01`, `REQ-UI-02`
  Role menus for `owner`, `office_staff`, `instructor`, `learner`, `parent`. Time zone helper (`Asia/Kolkata`, fixed `+05:30`) in `rules.py`. Schema additions (`instructor_blocks`, `enquiries`, `guardians`, `learner_documents`, `learners.signature_path`). One-click backup route (`backups/`, git-ignored). Staff creation page for owner.
- **T12** Instructor calendar: `REQ-CAL-01`, `REQ-CAL-02`
  Day and week views, 15-minute grid, colour-coded blocks (Bootstrap utility classes only). Lunch block add and remove (60 min inside shift). Lunch blocks reject bookings.
- **T13** Booking screens: `REQ-BOOK-05`, `REQ-BOOK-06` (and screens for `REQ-BOOK-01..04`, `REQ-CNT-01..05`)
  Office booking page with free-slot finder (date, course, female-instructor filter). Learner booking, move, and cancel page (D-26).
- **T14** Enquiries and trials: `REQ-ENQ-01`, `REQ-ENQ-02`
  Enquiry list, add, status change (`new`, `trial booked`, `enrolled`, `lost`). Trial booking from an enquiry using `lesson_type='trial'` and the same overlap rules.
- **T15** Enrolment and documents: `REQ-ENR-01`, `REQ-DOC-01`, `REQ-DOC-02`, `REQ-GUA-01`
  Enrolment form creates a learner (course, female-instructor flag; converts enquiry/trial). Document uploads (`pdf`, `jpg`, `png` only, max 5 MB) to `uploads/<learner_id>/`. Plain JS signature canvas (`static/js/signature.js`) saved as PNG. Guardian link screen and server enforcement.
- **T16** Progress: `REQ-PROG-01`, `REQ-PROG-02`
  Instructor skill notes after each completed lesson. Learner, parent, and instructor progress views.
- **T17** Owner and money: `REQ-ROL-01`, `REQ-OWN-02`, `REQ-PAY-UI-01`, `REQ-BILL-01` (and screens for `REQ-PAY-02`, `REQ-PAY-06`, `REQ-PAY-07`)
  Owner dashboard with income per course, cost per car, first-attempt pass rate, and enquiry conversion (filterable by today, this week, this month). Printable reports. Cash receipt entry screen, instructor payout view, learner/parent payment history, and printable bill page.
- **T18** Reminders and fleet: `REQ-REM-01`, `REQ-VEH-01` (and screens for `REQ-FLT-01..03`, `REQ-RTO-01..04`)
  Reminders page and vehicle papers page using D-18 and the 14-day window. Fleet breakdown recovery, RTO stage management, and challan matching screens.
- **T19** Demo: `REQ-SEED-03`
  Rebuild seed with 7 AM rush on `DEMO_DATE` (at least 15 learners booked across instructors and cars), one instructor with a lunch block, linked parent, and Car 7 with lessons on `DEMO_DATE` ready for breakdown demo. Update `docs/demo-walkthrough.md` with exact click path per role. Tag `round2-demo`.

## Deferred
`REQ-PAY-ONLINE` (Razorpay behind `ONLINE_PAYMENTS_ENABLED = False`).
