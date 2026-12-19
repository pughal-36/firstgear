# FirstGear Demo Walkthrough (All Roles)

## 1. Offline Preparation (Before Jury Demo)

1. Turn **Wi-Fi off**.
2. Activate the virtual environment and rebuild the demo database (`DEMO_DATE = 2026-12-19`):
   ```powershell
   .\.venv\Scripts\Activate.ps1
   $env:FIRSTGEAR_DEMO_PASSWORD = "demo-open-change-me"
   python seed.py
   ```
3. Verify tests pass:
   ```powershell
   python -m unittest discover -s tests -v
   ```
4. Start the local server:
   ```powershell
   python app.py
   ```
5. Open `http://127.0.0.1:5000/login` — verify zero external URLs in DevTools → Network (only `/static/css/bootstrap.min.css` and `/static/js/bootstrap.bundle.min.js`).

> All seeded names, phone numbers (`OPEN-*`), and registration numbers (`OPEN-CAR-*`, `OPEN-SCOOTER-*`) are placeholder values (`D-29`).

---

## 2. Role-by-Role Click Path

### Owner (`Sign in as Owner`)
1. **Owner Dashboard** (`/owner`): toggle `Today`, `This Week`, `This Month` to inspect income per course, cost per car, first-attempt pass rate, enquiry conversion rate, and instructor payouts.
2. **Printable Report** (`/owner/reports`): click `Print` for a clean print view.
3. **Staff Accounts** (`/staff`): create a new `office_staff` or `instructor` account; submitting a duplicate phone returns HTTP 409.
4. **Backups** (`/backups`): click `Create Backup Now` to write a timestamped SQLite snapshot to `backups/` (git-ignored).
5. Also has access to Office screens below.

### Office Staff (`Sign in as Office Staff`)
1. **Bookings & Free-Slot Finder** (`/bookings`): set Date to `2026-12-19`, pick `Car Learner`, toggle `Female instructor only`, click `Find Slots`. Notice `07:00` rush slots and `OPEN-INST-01` lunch block (`11:00–12:00`) are excluded automatically.
2. **Calendar** (`/calendar`): view Day (15-min colour-coded grid) and Week views.
3. **Enquiries & Trials** (`/enquiries`): add a WhatsApp/call/walk-in enquiry, update status, and click `Trial` to book a `trial` lesson using full overlap rules.
4. **Enrolment & Guardians** (`/enrol`): enrol a learner or convert an open enquiry; link a parent account to a learner (`guardians`).
5. **Fleet, Papers & Breakdown** (`/vehicles`): see `Car 03` and `Car 07` flagged `Due Soon` within 14 days. Click `Report Breakdown` on **Car 07** for `2026-12-19` `07:00` — both lessons move atomically to free backup cars (`Car 11`/`Car 12`).
6. **In-App Reminders** (`/reminders`): view lessons tomorrow, `OPEN-LL-DEMO-03` expiring within 14 days, and vehicle papers due within 14 days.
7. **RTO & Challans** (`/rto`): advance learner stages in order (skips return 409); record a challan at `2026-12-19` `07:15` on any rush car to trace the learner and instructor.
8. **Payments & Cash Receipts** (`/payments`): record a cash payment with split `School Fee` (18% GST) and `Govt RTO Fee` (0% GST), then click `Bill` for the printable receipt.
9. Verify navbar hides `Owner`, `Reports`, `Staff`, and `Backups`.

### Instructor (`Sign in as Instructor`)
1. **Calendar** (`/calendar`): opens own schedule showing `07:00` rush lesson, `09:00` completed lesson, and `11:00–12:00` Lunch block (with `Remove` and `Add 60-min Lunch Block`).
2. **Progress & Skill Notes** (`/progress`): see `Learners Taught` with completed count and last note; click `Mark Completed` on a booked lesson, then save skill notes.
3. Verify navbar shows only `Dashboard`, `Calendar`, and `Progress`. Opening `/owner` returns HTTP 403.

### Learner (`Sign in as Learner`)
1. **My Lessons** (`/my/lessons`): see remaining lessons, browse free slots, book, move, or cancel own lessons (3-hour rule enforced in IST `+05:30`).
2. **Progress** (`/progress`): view instructor skill notes for own lessons.
3. **My Payments** (`/my/payments`): view `Cash` rows, balance due, and click `Print Bill` (`/payments/<id>/bill`).
4. **My RTO** (`/my/rto`): see current stage and LL dates.
5. **Documents & Signature** (`/my/documents`): upload ID/address proof (PDF/JPG/PNG, max 5 MB) and draw/save signature PNG via plain JS canvas (`static/js/signature.js`).

### Parent (`Sign in as Parent`)
1. Linked to `Learner 01 (OPEN)` via `guardians` (`D-23`).
2. **Lessons** (`/my/lessons`), **Progress** (`/progress`), **Payments** (`/my/payments`), and **RTO** (`/my/rto`): read-only view of linked learner only.
3. Direct URL for any unlinked learner (e.g. `/learners/2/payments`, `/learners/2/progress`, `/learners/2/lessons`, `/learners/2/rto`) returns HTTP 403.
