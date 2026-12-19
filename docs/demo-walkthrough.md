# FirstGear Demo Walkthrough (All Roles)

## 1. Offline Preparation (Before Jury Demo)

1. Turn **Wi-Fi off**.
2. Activate the virtual environment and load the database:
   - **Base everyday database** (`seed.py`, D-30/D-35/D-39: 4 courses, 55 draft `lesson_plans`, 4 demo logins, 18 vehicles, **0 learners**, 0 lessons, 0 payments, 0 guardians):
     ```powershell
     .\.venv\Scripts\Activate.ps1
     $env:FIRSTGEAR_DEMO_PASSWORD = "demo-open-change-me"
     python seed.py
     ```
   - **Full jury demo database** (`seed_demo.py`, `DEMO_DATE = 2026-12-19`: 7 AM rush with 16 learners, `OPEN-INST-01` lunch block, `Car 07` breakdown setup, pending registration, sample ₹1000 + ₹180 GST + ₹500 RTO receipt, **no demo learner login**, **unlinked parent**):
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
5. Open `http://127.0.0.1:5000/login` — verify **4 demo buttons only** (`Owner`, `Office Staff`, `Instructor`, `Parent` — NO Learner demo button per D-35) and zero external URLs in DevTools → Network.

> All seeded names, phones (`OPEN-*`), and reg numbers (`OPEN-CAR-*`, `OPEN-SCOOTER-*`) are placeholder values (`D-29`). Money is integer paise (`D-31`, GST = `(fee * 18 + 50) // 100`). All `lesson_plans` rows are marked `draft` (owner to confirm, `D-39`).

---

## 2. Role-by-Role Click Path

### Self-Registration (Public, `/register`)
1. From `/login`, click `New learner or parent? Register here`.
2. Inspect the **Course Plans & Fees** table loaded from `courses` (`rupees(fee_paise)`).
3. Select `Car Learner` or `Car + Licence` — requires **ID proof**, **address proof**, **photo** (PDF/JPG/PNG, max 5 MB), **drawn signature** (`static/js/signature.js`), and **consent checkbox**. Missing items block submission with HTTP `409`.
4. `Refresher` requires **ID proof** and **consent**; `Two-Wheeler` requires **signature** and **consent** (documents optional, `D-49`).
5. Submitted accounts are `pending`; attempting to log in before approval returns HTTP `403`.

### Owner (`Sign in as Owner`)
1. **Owner Dashboard** (`/owner`): toggle `Today`, `This Week`, `This Month` for income per course (`₹X.XX`), cost per car, first-attempt pass rate, enquiry conversion, and instructor payouts.
2. **Printable Report** (`/owner/reports`): print-friendly table.
3. **Staff Accounts** (`/staff`): create `office_staff` or `instructor` accounts (unique phone).
4. **Vehicles & Papers** (`/vehicles`): view `Car 03` and `Car 07` flagged within 14 days.
5. **Backups** (`/backups`): one-click timestamped SQLite snapshot to `backups/` (git-ignored).
6. **Demo Clock** (`/demo-clock`): set/reset fixed `Asia/Kolkata (+05:30)` time (`404` when demo flag is off).
7. **No calendar** (`D-34`): no calendar link in nav, `/owner-calendar` returns `404`, `/calendar` returns `403`.

### Office Staff (`Sign in as Office Staff`)
1. **Pending Registrations** (`/registrations`): approve or reject pending accounts (`activity_logs`; non-office gets `403`).
2. **Assessment Requests** (`/assessments`): view open learner requests and close with an office note (`D-40`).
3. **Bookings & Free-Slot Finder** (`/bookings`): pick `2026-12-19`, `Car Learner`, toggle `Female instructor only`.
4. **Calendar** (`/calendar`): day/week 15-min grid; add/remove 60-min lunch blocks.
5. **Enquiries & Trials** (`/enquiries`): log enquiries, update status, book `trial` lessons.
6. **Enrolment & Guardians** (`/enrol`): enrol learners or convert enquiries; link `OPEN-PARENT-1` to a learner (`guardians`).
7. **Fleet, Papers & Breakdown** (`/vehicles`): click `Report Breakdown` on **Car 07** (`2026-12-19` `07:00`) — lessons move atomically to backup cars.
8. **In-App Reminders** (`/reminders`): tomorrow's lessons, expiring LLs (`<= 14d`), and vehicle papers (`<= 14d`).
9. **RTO & Challans** (`/rto`): advance stages in order (skips return `409`); trace challans.
10. **Payments & Cash Receipts** (`/payments`): whole-rupee entry converted to integer paise; printable GST bill (`/payments/<id>/bill`).
11. **Demo Clock** (`/demo-clock`): set/reset fixed IST time.

### Instructor (`Sign in as Instructor`)
1. **Dashboard — Current Session Card** (`/dashboard`, `D-33`): active lesson & next lesson, or `No lesson now.` (uses Demo Clock when set).
2. **Calendar** (`/calendar`): own 15-min day/week schedule and lunch block controls.
3. **Timeline** (`/timeline`): inspect a learner's `draft` course plan with the current lesson highlighted (`D-39`).
4. **Progress & Skill Notes** (`/progress`): taught learners summary, mark completed, save free-text notes + **1–5 skill ratings** (`steering`, `reverse parking`, `hill start`, `clutch`, `brake`, `D-41`).

### Learner (Register + Office Approve, or Staff Enrol)
1. No dashboard route (`D-36`): logging in redirects directly to **Timeline** (`/timeline`), and `/dashboard` returns `404`.
2. **Timeline** (`/timeline`): view course plan with current lesson marked, and submit **Assessment Requests** (`D-40`).
3. **My Lessons** (`/my/lessons`): free slots, book, move, cancel (3-hour IST rule using Demo Clock when set).
4. **Progress** (`/progress`): view own notes and 1–5 skill ratings.
5. **My Payments** (`/my/payments`): `Cash` rows, balance due in `₹X.XX`, printable GST bill.
6. **My RTO** (`/my/rto`): current stage and LL dates.
7. **Documents & Signature** (`/my/documents`): upload PDF/JPG/PNG (max 5 MB) and draw/save PNG signature.

### Parent (`Sign in as Parent`)
1. Starts with **no linked learner** until office staff link one via `/enrol` (`REQ-SEED-05`).
2. Once linked, read-only access to linked learner's **Timeline**, **Lessons**, **Progress**, **Payments**, and **RTO**.
3. Unlinked learner URLs return HTTP `403`.
