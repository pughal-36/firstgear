# 05: Task list

Work top to bottom in turbo mode. Each task: failing tests first, code, all tests pass, commit, push, then next task.

## Full Application (D-35 to D-41)
- **T11** Foundation: `REQ-DEM-01`, `REQ-SET-03`, `REQ-BKP-01`, `REQ-UI-02`, `REQ-NAV-01`, `REQ-SEED-05`
  Remove learner demo logins and learner dashboard (`D-35`, `D-36`). Demo clock page and time helper (`D-37`). Backup route. Role menus.
- **T12** Registration: `REQ-REG-03`, `REQ-REG-04`, `REQ-REG-01`, `REQ-REG-02`
  Plan table on registration page. Document upload + signature canvas per `D-38`. Pending login gate (`403`). Office approval queue.
- **T13** Session card and progress notes: `REQ-SESS-01`, `REQ-PROG-03`
  Instructor current/next lesson card. Skill ratings 1–5 (`steering`, `reverse parking`, `hill start`, `clutch`, `brake`) + free-text notes (`D-41`).
- **T14** Lesson timeline and assessment requests: `REQ-LES-01`, `REQ-LES-02`
  Course timeline with current lesson marked (`D-39`). Assessment request create and office close queue (`D-40`).
- **T15** Owner panel cleanup: `REQ-OWN-03` (Done)
- **T16** Instructor calendar: `REQ-CAL-01`, `REQ-CAL-02` (Done)
- **T17** Booking: `REQ-BOOK-05`, `REQ-BOOK-06` (Done)
- **T18** Enquiries, enrolment, documents, guardian: `REQ-ENQ-01`, `REQ-ENQ-02`, `REQ-ENR-01`, `REQ-DOC-01`, `REQ-DOC-02`, `REQ-GUA-01` (Done)
- **T19** Money, reports, reminders, fleet: `REQ-MON-01`, `REQ-ROL-01`, `REQ-OWN-02`, `REQ-PAY-UI-01`, `REQ-BILL-01`, `REQ-REM-01`, `REQ-VEH-01`, `REQ-OWN-01` (Done)
- **T20** Demo seed and walkthrough: `REQ-SEED-03`, `REQ-SEED-04`
  Base `seed.py` (no learners, idempotent) and `seed_demo.py` (7 AM rush on `DEMO_DATE`, lunch block, Car 7 breakdown, placeholder data only). Update `docs/demo-walkthrough.md`.

## Deferred
`REQ-PAY-ONLINE` (Razorpay behind `ONLINE_PAYMENTS_ENABLED = False`).
