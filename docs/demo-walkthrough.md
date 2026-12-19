# FirstGear Demo Walkthrough (All Roles)

## 1. Offline Preparation (Before Jury Demo)

1. Turn **Wi-Fi off**.
2. Activate the virtual environment and load the database:
   - **Base everyday database** (`seed.py`, D-30: 4 courses, 5 demo logins, 18 vehicles, 1 learner, 0 demo lessons/payments):
     ```powershell
     .\.venv\Scripts\Activate.ps1
     $env:FIRSTGEAR_DEMO_PASSWORD = "demo-open-change-me"
     python seed.py
     ```
   - **Full jury demo database** (`seed_demo.py`, `DEMO_DATE = 2026-12-19`: 7 AM rush with 16 learners, `OPEN-INST-01` lunch block, linked parent, `Car 07` breakdown setup, sample pending registration, sample ₹1000+GST+₹500 payment):
     ```powershell
     python seed_demo.py
     ```
3. Run the automated verification suite:
   ```powershell
   python -m unittest discover -s tests -v
   ```
4. Start the local server:
   ```powershell
   python app.py
   ```
5. Open `http://127.0.0.1:5000/login` — verify zero external URLs in DevTools → Network (only `/static/css/bootstrap.min.css` and `/static/js/bootstrap.bundle.min.js`).

> All seeded names, phone numbers (`OPEN-*`), and registration numbers (`OPEN-CAR-*`, `OPEN-SCOOTER-*`) are placeholder values (`D-29`). All money is stored as integer paise (`D-31`) with GST at `18%` via `(fee * 18 + 50) // 100`.

---

## 2. Role-by-Role Click Path

### New User Self-Registration (Public, `/register`)
1. On `/login`, click `New learner or parent? Register here`.
2. Register as `learner` or `parent` (duplicate phone returns HTTP 409).
3. Attempting to log in while `pending` returns HTTP 403 (`Your account is pending office staff approval.`).

### Owner (`Sign in as Owner`)
1. **Owner Dashboard** (`/owner`): toggle `Today`, `This Week`, `This Month` for income per course (integer paise rendered as `₹X.XX`), cost per car, first-attempt pass rate, enquiry conversion rate, and instructor payouts.
2. **Printable Report** (`/owner/reports`): click `Print`.
3. **Staff Accounts** (`/staff`): create `office_staff` or `instructor` accounts (duplicate phone returns 409).
4. **Vehicles & Papers** (`/vehicles`): inspect `Car 03` and `Car 07` flagged within 14 days.
5. **Backups** (`/backups`): click `Create Backup Now` to write a timestamped SQLite snapshot to `backups/` (git-ignored).
6. **No calendar** (`D-34`, `REQ-OWN-03`): navbar contains no calendar link, `/owner-calendar` returns 404, and `/calendar` returns 403.

### Office Staff (`Sign in as Office Staff`)
1. **Pending Registrations** (`/registrations`): approve or reject `Pending Learner (OPEN)` (writes `activity_logs`; non-office gets 403).
2. **Bookings & Free-Slot Finder** (`/bookings`): pick `2026-12-19`, `Car Learner`, toggle `Female instructor only`. Notice `07:00` rush slots and `OPEN-INST-01`'s `11:00–12:00` lunch block are excluded.
3. **Calendar** (`/calendar`): inspect day (15-min colour-coded grid) and week views; add/remove 60-min lunch blocks.
4. **Enquiries & Trials** (`/enquiries`): add enquiries, update status, book `trial` lessons with full overlap checks.
5. **Enrolment & Guardians** (`/enrol`): enrol learners or convert enquiries; link parent accounts (`guardians`).
6. **Fleet, Papers & Breakdown** (`/vehicles`): click `Report Breakdown` on **Car 07** for `2026-12-19` `07:00` — both lessons reassign atomically to backup cars.
7. **In-App Reminders** (`/reminders`): view lessons tomorrow, `OPEN-LL-DEMO-03` expiring within 14 days, and vehicle papers due within 14 days.
8. **RTO & Challans** (`/rto`): advance stages in order (skips return 409); trace a challan at `2026-12-19` `07:15`.
9. **Payments & Cash Receipts** (`/payments`): enter whole-number rupees (converted to integer paise on save); click `Bill` for the printable GST receipt.

### Instructor (`Sign in as Instructor`)
1. **Dashboard — Current Session Card** (`/dashboard`, `D-33`): displays the current active lesson and next upcoming lesson, or `No lesson now.` (computed in fixed `Asia/Kolkata` `+05:30`).
2. **Calendar** (`/calendar`): day/week 15-min grid with lunch block add/remove.
3. **Progress & Skill Notes** (`/progress`): taught learners summary + completed count + last note; mark booked lessons completed, then save skill notes.
4. Opening `/owner` or `/registrations` returns HTTP 403.

### Learner (`Sign in as Learner`)
1. **My Lessons** (`/my/lessons`): free slots, book, move, cancel (3-hour IST rule).
2. **Progress** (`/progress`): own skill notes only.
3. **My Payments** (`/my/payments`): `Cash` rows, balance due in `₹X.XX`, printable GST bill (`/payments/<id>/bill`).
4. **My RTO** (`/my/rto`): current stage and LL dates.
5. **Documents & Signature** (`/my/documents`): upload PDF/JPG/PNG (max 5 MB) and draw/save PNG signature (`static/js/signature.js`).

### Parent (`Sign in as Parent`)
1. Linked to `Learner 01 (OPEN)` via `guardians` (`D-23`).
2. Read-only access to linked learner's **Lessons** (`/my/lessons`), **Progress** (`/progress`), **Payments** (`/my/payments`), and **RTO** (`/my/rto`).
3. Any unlinked learner URL returns HTTP 403.
