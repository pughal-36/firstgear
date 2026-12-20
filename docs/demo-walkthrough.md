# FirstGear Round 2 Demo Walkthrough

All names, phones, licence numbers, addresses, and vehicle plates (`MH12 FG 0001`–`0018`) are **fictional demo data**.

Reference date: **`2026-12-21`** (`config.DEMO_DATE`).  
Fixed working day: **`07:00`–`16:30`**, fixed lunch break: **`12:00`–`13:00`** (D-64).

## Demo Accounts (one-click buttons on `/login`)

| Role | Demo Name | Phone | Notes |
|---|---|---|---|
| Owner | Rajesh Kulkarni | `9000000001` | Trimmed management menu (D-72) |
| Office Staff | Sneha Joshi | `9000000002` | Full operations, payments, cash register, reschedule queue |
| Instructor | Kavita Nair | `9100000001` | Car instructor (female), lunch block `11:00`–`12:00` on `2026-12-21` |
| Parent | Meenakshi Deshmukh | `9300000001` | Linked to judges' demo learner `Rohan Kulkarni` |
| Learner (direct login) | Rohan Kulkarni | `9899000900` | D-59 judges' demo learner (`learner_code = 7777`, `access_code = 246810`) |

> Password for seeded demo accounts is read from `FIRSTGEAR_DEMO_PASSWORD` (default in `config.py`, never printed in HTML).

## Rebuild Commands (Run in Order)

```powershell
.\.venv\Scripts\python.exe seed.py
.\.venv\Scripts\python.exe seed_bulk.py --count 200
.\.venv\Scripts\python.exe seed_demo.py
```

## 1. Parent Lookup on `/login` (D-66)

1. Open `/login` (logged out).
2. Under **Parent Progress Lookup**, enter:
   - Learner code: `7777`
   - Access code: `246810`
3. Submit to view read-only progress: first name, course, curriculum timeline, skill notes, and 1–5 ratings (no payments, documents, phone, or address).
4. Five wrong attempts for the same `learner_code` lock lookups for 15 minutes using the DB (`parent_lookup_attempts`) and clock helper.

## 2. Demo Clock (D-53, REQ-DEM-01)

1. Log in as **Owner** or **Office Staff**.
2. Click **Demo Clock** (`/demo-clock`).
3. Set date `2026-12-21` and time `07:15` (IST +05:30).
4. All bookings, 3-hour cancellation checks, leave lockouts, and `activity_logs` timestamps now use the fixed demo clock. Click **Reset** to return to live IST.

## 3. Owner Flow (D-65, D-69, D-72)

1. Click **Owner** (`/owner`): inspect Income per Course, **Cost per Vehicle** (lesson cost + fuel + expenses + insurance in integer paise), first-attempt pass rate, and enquiry conversion. Notice there are **no** calendar, reminders, payments, progress, or enrolment links in the owner menu.
2. Click **Reports** (`/owner/reports`) for the printable management report.
3. Click **Staff** (`/staff`) -> **Edit** on any instructor (`/staff/<id>/edit`) to update name, phone, hourly rate (rupees input, stored in paise), active/inactive status, licence number, and vehicle categories.
4. Click **Vehicles** (`/vehicles`): inspect all 18 confirmed Indian models (`MH12 FG 0001`–`0018`), add a **Fuel Log**, **Expense**, or annual **Insurance Policy**, or mark **`Hyundai Grand i10 Nios`** into maintenance (breakdown recovery moves same-day lessons to backup cars atomically).
5. Click **Leave Approvals** (`/leave-approvals`): approve or reject pending instructor leave requests.
6. Click **Backups** (`/backups`) to create a timestamped SQLite backup.

## 4. Office Staff Flow (D-73, D-67)

1. Click **Registrations** (`/registrations`): approve pending registration `Pooja Sawant` with `docs_verified` checked; balanced instructor assignment (D-70) assigns an active qualified instructor automatically.
2. Click **Bookings** (`/bookings`) and **Calendar** (`/calendar`): view the `2026-12-21` 7 AM rush (16 learners across cars and two-wheelers) and fixed `12:00`–`13:00` lunch break.
3. Click **Income Reports** (`/income-reports`): filter by date range and payment method (`cash`, `card`, `upi`), inspect the daily cash register counts/totals, and click any receipt link (`/payments/<id>/bill`).
4. Click **Reschedule Queue** (`/reschedule-queue`): rebook any lesson moved to `needs_reschedule` after leave approval.
5. Click **Reminders** (`/reminders`): view tomorrow's lessons, expiring LLs, and upcoming vehicle insurance/service renewals (office only).

## 5. Instructor Flow (D-67, D-71)

1. Log in as **Kavita Nair** (`9100000001`).
2. Click **Calendar** (`/calendar`): see the current session card, `07:00`–`16:30` working day, `11:00`–`12:00` lunch block, and fixed `12:00`–`13:00` lunch.
3. Click **Learner Search** (`/instructor/learners`): search any learner by name. Unassigned learners open in **Read-only** mode (name, course, timeline, skill notes, ratings only — no phone, address, guardian phone, or LL number).
4. Click **Leave** (`/leave`): submit a leave request (`start_date`, `end_date`, `reason`), then switch to **Owner** (`/leave-approvals`) to approve it and watch booked lessons move to the next working day, another qualified instructor, or the office **Reschedule Queue**.

## 6. Learner Account Flow (D-74)

1. Log in as `Rohan Kulkarni` (`9899000900`).
2. Click **My Account** (`/my/account`): view `learner_code` (`7777`), parent `access_code` (`246810`), assigned instructor, curriculum timeline, and payment history with balance due (D-77).
3. Click **My Lessons** (`/my/lessons`) to book/move/cancel own lessons within working hours.
