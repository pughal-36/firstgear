# 02: Domain and schema

## Roles
- `owner`: full access, reports, payouts, staff accounts.
- `office_staff`: enquiries (deferred), bookings at the desk, cash receipts, fleet records.
- `instructor`: own schedule, skill notes.
- `parent`: progress and payments for linked learners (linking is deferred).
- `learner`: own lessons, RTO status, payment history.

## Entities
- **users**: a person who can log in (authentication identity, role, approval status). Kept separate from `learners` so authentication concerns (credentials, roles across `owner`/`office_staff`/`instructor`/`parent`/`learner`, staff `hourly_rate`) stay decoupled from learner-specific training/RTO state (enrolment, `learner_code`, `application_no`, LL verification, course countdown). A `UNIQUE` constraint on `learners.user_id` enforces a clean 1-to-1 learner profile per learner user.
- **courses**: fee (integer paise) and lesson rules. Refresher has no fixed count and no vehicle type.
- **learners**: training profile (`learner_code` 4-digit unique numeric lookup code, `application_no` like `APP-2026-0001`, unique nullable `ll_number`, RTO stage, counts, documents/consent lock).
- **vehicles**: 12 cars and 6 scooters, with `status IN ('active','maintenance')`, `maintenance_reason`, `maintenance_notes`, and paper expiry dates.
- **instructor_shifts**: morning or evening shift per instructor per date.
- **lessons**: one booked slot for one learner, one instructor, and one vehicle.
- **payments**: one receipt per payment, with integer paise fee split (`school_fee_paise`, `gst_amount_paise`, `govt_rto_fee_paise`, `amount_paid_paise`).
- **vehicle_incidents**: maintenance & breakdown reassignment records.
- **challans**: traffic fines stored in integer paise (`amount_paise`).
- **activity_logs**: audit trail for every state change.

## Links
- A lesson points to one learner, one instructor, and one vehicle. This is what makes overlap checks possible.
- A challan or incident is matched to a lesson by vehicle, date, and time.
- A payment belongs to a learner. Reports sum payments by course.

## Build scope
Built in Round 2: `users`, `courses`, `learners`, `vehicles`, `instructor_shifts`, `lessons`, `payments`, `vehicle_incidents`, `challans`, `activity_logs`.
Deferred: `enquiries`, `guardians`, `learner_documents`.

## Schema

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  phone TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('owner','office_staff','instructor','parent','learner')),
  gender TEXT,
  hourly_rate REAL
);

CREATE TABLE IF NOT EXISTS courses (
  id INTEGER PRIMARY KEY,
  name TEXT UNIQUE NOT NULL,
  fee REAL NOT NULL,
  total_lessons INTEGER,
  lesson_minutes INTEGER NOT NULL,
  vehicle_type TEXT CHECK (vehicle_type IS NULL OR vehicle_type IN ('car','scooter')),
  extra_lesson_rate REAL NOT NULL DEFAULT 450
);

CREATE TABLE IF NOT EXISTS learners (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  course_id INTEGER NOT NULL REFERENCES courses(id),
  stage TEXT NOT NULL DEFAULT 'enrolled'
    CHECK (stage IN ('enrolled','docs_collected','ll_issued','ready_for_test','passed','failed')),
  prefer_female_instructor INTEGER NOT NULL DEFAULT 0,
  total_lessons INTEGER,
  remaining_lessons INTEGER,
  ll_number TEXT,
  ll_issue_date TEXT,
  test_date TEXT
);

CREATE TABLE IF NOT EXISTS vehicles (
  id INTEGER PRIMARY KEY,
  label TEXT NOT NULL,
  vehicle_type TEXT NOT NULL CHECK (vehicle_type IN ('car','scooter')),
  reg_no TEXT UNIQUE NOT NULL,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','out_of_service')),
  insurance_expiry TEXT,
  next_service_date TEXT
);

CREATE TABLE IF NOT EXISTS instructor_shifts (
  id INTEGER PRIMARY KEY,
  instructor_id INTEGER NOT NULL REFERENCES users(id),
  shift_date TEXT NOT NULL,
  shift TEXT NOT NULL CHECK (shift IN ('morning','evening')),
  UNIQUE (instructor_id, shift_date, shift)
);

CREATE TABLE IF NOT EXISTS lessons (
  id INTEGER PRIMARY KEY,
  learner_id INTEGER NOT NULL REFERENCES learners(id),
  instructor_id INTEGER NOT NULL REFERENCES users(id),
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  lesson_type TEXT NOT NULL CHECK (lesson_type IN ('trial','driving','simulator','refresher','extra')),
  lesson_date TEXT NOT NULL,
  start_time TEXT NOT NULL,
  end_time TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'booked'
    CHECK (status IN ('booked','completed','cancelled','cancelled_late','reassigned')),
  is_extra INTEGER NOT NULL DEFAULT 0,
  skill_notes TEXT
);

CREATE TABLE IF NOT EXISTS payments (
  id INTEGER PRIMARY KEY,
  learner_id INTEGER NOT NULL REFERENCES learners(id),
  receipt_no TEXT UNIQUE NOT NULL,
  school_fee REAL NOT NULL DEFAULT 0,
  gst_amount REAL NOT NULL DEFAULT 0,
  govt_rto_fee REAL NOT NULL DEFAULT 0,
  amount_paid REAL NOT NULL,
  method TEXT NOT NULL CHECK (method IN ('cash','card','upi','razorpay')),
  recorded_by INTEGER NOT NULL REFERENCES users(id),
  paid_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vehicle_incidents (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  incident_date TEXT NOT NULL,
  incident_time TEXT NOT NULL,
  matched_lesson_id INTEGER REFERENCES lessons(id),
  reassigned_to_vehicle_id INTEGER REFERENCES vehicles(id),
  notes TEXT
);

CREATE TABLE IF NOT EXISTS challans (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  challan_date TEXT NOT NULL,
  challan_time TEXT NOT NULL,
  amount REAL NOT NULL,
  matched_lesson_id INTEGER REFERENCES lessons(id)
);

CREATE TABLE IF NOT EXISTS activity_logs (
  id INTEGER PRIMARY KEY,
  actor_id INTEGER REFERENCES users(id),
  action TEXT NOT NULL,
  details TEXT,
  created_at TEXT NOT NULL
);
```

## Notes
- Dates are `YYYY-MM-DD`. Times are `HH:MM`, 24-hour.
- Refresher: `total_lessons` and `remaining_lessons` stay NULL.
- Car + Licence: 20 lessons, the same as Car Learner. **OPEN:** confirm this.
- Car + Licence and Car Learner each have 4 simulator sessions within the 20.