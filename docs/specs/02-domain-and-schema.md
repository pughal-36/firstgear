# 02: Domain and schema (Schema v2)

## Roles
- `owner`: dashboard, reports, staff and instructor editing, vehicles and costs, leave approvals, backups, demo clock (`D-72`).
- `office_staff`: registrations, bookings, calendar, enquiries, enrolment, payments, income reports, cash history, vehicle logs, reschedule queue, reminders, RTO.
- `instructor`: own schedule, current session, leave requests, learner name search (own learners editable, others read-only per `D-71`), skill notes & ratings.
- `parent`: primary read-only lookup via `learner_code` + `access_code` on login page (`D-66`); logged-in `parent` role retained with `guardians` link (`D-23`).
- `learner`: own timeline, bookings, account section (`D-74`), payment history, RTO status, documents.

## Entities
- **users**: authentication identity, `role`, `gender`, `approval_status`. Kept separate from `learners` and `instructors` (`D-65`).
- **instructors**: 1-to-1 instructor profile (`user_id` UNIQUE FK to `users`), `licence_no` UNIQUE, `joined_on`, `status` (`'active'`/`'inactive'`), `hourly_rate_paise` (`INTEGER`).
- **instructor_categories**: vehicle categories each instructor teaches (`'car'`, `'scooter_gearless'`, `'bike_geared'`).
- **courses**: GST-inclusive `fee_paise` (`INTEGER`), `extra_lesson_rate_paise` (`INTEGER`), `lesson_minutes`, `total_lessons` (`NULL` for Refresher), `vehicle_type` (`'car'` or `NULL` for Two-Wheeler/Refresher).
- **learners**: 1-to-1 learner profile (`user_id` UNIQUE FK to `users`), 4-digit `learner_code` UNIQUE, 6-digit `access_code` (`D-65`), `application_no` UNIQUE, `ll_number` UNIQUE, RTO stage, counts, documents/consent lock, `assigned_instructor_id` referencing `instructors(user_id)`.
- **vehicles**: 12 `car`, 2 `scooter_gearless`, 4 `bike_geared` (`D-68`), Indian model `label`, fictional demo `reg_no` (`MH12 FG 0001` onward), `status IN ('active','maintenance')`, `maintenance_reason`, `maintenance_notes`, paper expiry dates.
- **vehicle_fuel_log / vehicle_expenses / insurance_policies**: per-vehicle operating costs and annual insurance records in integer `*_paise` (`D-69`).
- **instructor_leaves**: instructor leave applications (`start_date`, `end_date`, `reason`, `status` pending/approved/rejected) (`D-67`).
- **instructor_blocks**: manual unavailable/lunch blocks within `07:00–16:30`.
- **lessons**: one booked slot for one learner, one instructor (`instructors(user_id)`), and one vehicle; `status` includes `'needs_reschedule'` (`D-67`).
- **payments**: one receipt per payment, with integer paise fee split (`school_fee_paise`, `gst_amount_paise`, `govt_rto_fee_paise`, `amount_paid_paise`), enforcing `amount_paid_paise > 0` and `amount_paid_paise <= school_fee_paise + gst_amount_paise + govt_rto_fee_paise` per row.
- **parent_lookup_attempts**: per-`learner_code` failed lookup counter and 15-minute lockout timestamp (`D-66`).
- **vehicle_incidents**: breakdown reassignment records.
- **challans**: traffic fines in integer paise (`amount_paise`), matching `booked`/`completed` lessons and flagging multiple matches.
- **enquiries / guardians / learner_documents / lesson_plans / assessment_requests / lesson_ratings / activity_logs**: full CRM, guardian link, uploads, curriculum, readiness requests, 1–5 skill ratings, and audit trail.

## Target Schema (Schema v2)

> All money columns use `INTEGER` paise (`*_paise`). Zero `REAL` money columns exist. `instructor_shifts` and `learners.preferred_time_window` are removed (`D-64`).

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  phone TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('owner','office_staff','instructor','parent','learner')),
  gender TEXT CHECK (gender IS NULL OR gender IN ('male','female','other')),
  approval_status TEXT NOT NULL DEFAULT 'approved'
    CHECK (approval_status IN ('pending','approved','rejected'))
);

CREATE TABLE IF NOT EXISTS instructors (
  id INTEGER PRIMARY KEY,
  user_id INTEGER UNIQUE NOT NULL REFERENCES users(id),
  licence_no TEXT UNIQUE NOT NULL,
  joined_on TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
  hourly_rate_paise INTEGER CHECK (hourly_rate_paise IS NULL OR hourly_rate_paise >= 0)
);

CREATE TABLE IF NOT EXISTS instructor_categories (
  id INTEGER PRIMARY KEY,
  instructor_id INTEGER NOT NULL REFERENCES instructors(user_id) ON DELETE CASCADE,
  vehicle_type TEXT NOT NULL CHECK (vehicle_type IN ('car','scooter_gearless','bike_geared')),
  UNIQUE (instructor_id, vehicle_type)
);

CREATE TABLE IF NOT EXISTS courses (
  id INTEGER PRIMARY KEY,
  name TEXT UNIQUE NOT NULL,
  fee_paise INTEGER NOT NULL CHECK (fee_paise >= 0),
  total_lessons INTEGER CHECK (total_lessons IS NULL OR total_lessons > 0),
  lesson_minutes INTEGER NOT NULL CHECK (lesson_minutes > 0),
  vehicle_type TEXT CHECK (vehicle_type IS NULL OR vehicle_type IN ('car','scooter_gearless','bike_geared')),
  extra_lesson_rate_paise INTEGER NOT NULL DEFAULT 45000 CHECK (extra_lesson_rate_paise >= 0)
);

CREATE TABLE IF NOT EXISTS learners (
  id INTEGER PRIMARY KEY,
  user_id INTEGER UNIQUE NOT NULL REFERENCES users(id),
  learner_code TEXT UNIQUE NOT NULL CHECK (length(learner_code) = 4 AND learner_code GLOB '[0-9][0-9][0-9][0-9]'),
  access_code TEXT NOT NULL CHECK (length(access_code) = 6 AND access_code GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]'),
  application_no TEXT UNIQUE NOT NULL,
  course_id INTEGER NOT NULL REFERENCES courses(id),
  stage TEXT NOT NULL DEFAULT 'enrolled'
    CHECK (stage IN ('enrolled','docs_collected','ll_issued','ready_for_test','passed','failed')),
  prefer_female_instructor INTEGER NOT NULL DEFAULT 0 CHECK (prefer_female_instructor IN (0,1)),
  total_lessons INTEGER CHECK (total_lessons IS NULL OR total_lessons > 0),
  remaining_lessons INTEGER CHECK (remaining_lessons IS NULL OR remaining_lessons >= 0),
  ll_number TEXT UNIQUE,
  ll_issue_date TEXT,
  test_date TEXT,
  signature_path TEXT,
  pickup_address TEXT,
  guardian_name TEXT,
  guardian_phone TEXT,
  preferred_vehicle_type TEXT CHECK (preferred_vehicle_type IS NULL OR preferred_vehicle_type IN ('car','scooter_gearless','bike_geared')),
  has_existing_ll INTEGER NOT NULL DEFAULT 0 CHECK (has_existing_ll IN (0,1)),
  consent_accepted INTEGER NOT NULL DEFAULT 0 CHECK (consent_accepted IN (0,1)),
  consent_accepted_at TEXT,
  enrolment_locked INTEGER NOT NULL DEFAULT 0 CHECK (enrolment_locked IN (0,1)),
  docs_verified INTEGER NOT NULL DEFAULT 0 CHECK (docs_verified IN (0,1)),
  ll_verified INTEGER NOT NULL DEFAULT 0 CHECK (ll_verified IN (0,1)),
  assigned_instructor_id INTEGER REFERENCES instructors(user_id),
  CHECK (total_lessons IS NULL OR remaining_lessons IS NULL OR remaining_lessons <= total_lessons),
  CHECK (has_existing_ll = 0 OR (ll_number IS NOT NULL AND ll_issue_date IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS vehicles (
  id INTEGER PRIMARY KEY,
  label TEXT NOT NULL,
  vehicle_type TEXT NOT NULL CHECK (vehicle_type IN ('car','scooter_gearless','bike_geared')),
  reg_no TEXT UNIQUE NOT NULL,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','maintenance')),
  maintenance_reason TEXT CHECK (
    maintenance_reason IS NULL OR maintenance_reason IN (
      'breakdown','scheduled_service','insurance_complaint','accident','other'
    )
  ),
  maintenance_notes TEXT,
  insurance_expiry TEXT,
  next_service_date TEXT
);

CREATE TABLE IF NOT EXISTS vehicle_fuel_log (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  log_date TEXT NOT NULL,
  litres TEXT NOT NULL,
  amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
  odometer INTEGER CHECK (odometer IS NULL OR odometer >= 0),
  recorded_by INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vehicle_expenses (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  expense_date TEXT NOT NULL,
  category TEXT NOT NULL,
  amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
  note TEXT,
  recorded_by INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS insurance_policies (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  provider TEXT NOT NULL,
  policy_no TEXT UNIQUE NOT NULL,
  start_date TEXT NOT NULL,
  renewal_date TEXT NOT NULL,
  premium_paise INTEGER NOT NULL CHECK (premium_paise > 0),
  recorded_by INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL,
  CHECK (renewal_date > start_date)
);

CREATE TABLE IF NOT EXISTS instructor_leaves (
  id INTEGER PRIMARY KEY,
  instructor_id INTEGER NOT NULL REFERENCES instructors(user_id),
  start_date TEXT NOT NULL,
  end_date TEXT NOT NULL,
  reason TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
  reviewed_by INTEGER REFERENCES users(id),
  reviewed_at TEXT,
  created_at TEXT NOT NULL,
  CHECK (end_date >= start_date)
);

CREATE TABLE IF NOT EXISTS lessons (
  id INTEGER PRIMARY KEY,
  learner_id INTEGER NOT NULL REFERENCES learners(id),
  instructor_id INTEGER NOT NULL REFERENCES instructors(user_id),
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  lesson_type TEXT NOT NULL CHECK (lesson_type IN ('trial','driving','simulator','refresher','extra')),
  lesson_date TEXT NOT NULL,
  start_time TEXT NOT NULL,
  end_time TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'booked'
    CHECK (status IN ('booked','completed','cancelled','cancelled_late','reassigned','needs_reschedule')),
  is_extra INTEGER NOT NULL DEFAULT 0 CHECK (is_extra IN (0,1)),
  skill_notes TEXT,
  CHECK (end_time > start_time)
);

CREATE TABLE IF NOT EXISTS payments (
  id INTEGER PRIMARY KEY,
  learner_id INTEGER NOT NULL REFERENCES learners(id),
  receipt_no TEXT UNIQUE NOT NULL,
  school_fee_paise INTEGER NOT NULL DEFAULT 0 CHECK (school_fee_paise >= 0),
  gst_amount_paise INTEGER NOT NULL DEFAULT 0 CHECK (gst_amount_paise >= 0),
  govt_rto_fee_paise INTEGER NOT NULL DEFAULT 0 CHECK (govt_rto_fee_paise >= 0),
  amount_paid_paise INTEGER NOT NULL CHECK (amount_paid_paise > 0),
  method TEXT NOT NULL CHECK (method IN ('cash','card','upi','razorpay')),
  recorded_by INTEGER NOT NULL REFERENCES users(id),
  paid_at TEXT NOT NULL,
  CHECK (amount_paid_paise <= school_fee_paise + gst_amount_paise + govt_rto_fee_paise)
);

CREATE TABLE IF NOT EXISTS parent_lookup_attempts (
  learner_code TEXT PRIMARY KEY,
  failed_count INTEGER NOT NULL DEFAULT 0 CHECK (failed_count >= 0),
  locked_until TEXT,
  updated_at TEXT NOT NULL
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
  amount_paise INTEGER NOT NULL CHECK (amount_paise >= 0),
  matched_lesson_id INTEGER REFERENCES lessons(id),
  match_status TEXT NOT NULL DEFAULT 'unmatched'
    CHECK (match_status IN ('unmatched','matched','multiple'))
);

CREATE TABLE IF NOT EXISTS activity_logs (
  id INTEGER PRIMARY KEY,
  actor_id INTEGER REFERENCES users(id),
  action TEXT NOT NULL,
  details TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS instructor_blocks (
  id INTEGER PRIMARY KEY,
  instructor_id INTEGER NOT NULL REFERENCES instructors(user_id),
  block_date TEXT NOT NULL,
  start_time TEXT NOT NULL,
  end_time TEXT NOT NULL,
  block_type TEXT NOT NULL CHECK (block_type IN ('lunch','unavailable')),
  CHECK (end_time > start_time)
);

CREATE TABLE IF NOT EXISTS enquiries (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  phone TEXT NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('call','walk-in','WhatsApp')),
  interest TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'new'
    CHECK (status IN ('new','trial booked','enrolled','lost')),
  learner_id INTEGER REFERENCES learners(id),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS guardians (
  id INTEGER PRIMARY KEY,
  parent_user_id INTEGER NOT NULL REFERENCES users(id),
  learner_id INTEGER NOT NULL REFERENCES learners(id),
  UNIQUE (parent_user_id, learner_id)
);

CREATE TABLE IF NOT EXISTS learner_documents (
  id INTEGER PRIMARY KEY,
  learner_id INTEGER NOT NULL REFERENCES learners(id),
  doc_type TEXT NOT NULL,
  file_path TEXT NOT NULL,
  uploaded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lesson_plans (
  id INTEGER PRIMARY KEY,
  course_id INTEGER NOT NULL REFERENCES courses(id),
  lesson_no INTEGER NOT NULL,
  lesson_type TEXT NOT NULL CHECK (lesson_type IN ('trial','driving','simulator','refresher','extra')),
  title TEXT NOT NULL,
  goals TEXT,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','active','archived')),
  UNIQUE (course_id, lesson_no)
);

CREATE TABLE IF NOT EXISTS assessment_requests (
  id INTEGER PRIMARY KEY,
  learner_id INTEGER NOT NULL REFERENCES learners(id),
  lesson_id INTEGER REFERENCES lessons(id),
  note TEXT,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')),
  office_note TEXT,
  created_at TEXT NOT NULL,
  closed_at TEXT
);

CREATE TABLE IF NOT EXISTS lesson_ratings (
  id INTEGER PRIMARY KEY,
  lesson_id INTEGER NOT NULL REFERENCES lessons(id),
  skill TEXT NOT NULL,
  rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
  UNIQUE (lesson_id, skill)
);
```

## Indexes (200-Learner Scale)
- `idx_learners_learner_code` on `learners(learner_code)`
- `idx_learners_application_no` on `learners(application_no)`
- `idx_learners_assigned_instructor` on `learners(assigned_instructor_id)`
- `idx_learners_stage` on `learners(stage)`
- `idx_users_name` on `users(name)`
- `idx_users_phone` on `users(phone)`
- `idx_lessons_date_instructor` on `lessons(lesson_date, instructor_id)`
- `idx_lessons_date_vehicle` on `lessons(lesson_date, vehicle_id)`
- `idx_lessons_learner_status` on `lessons(learner_id, status)`
- `idx_lessons_status_date` on `lessons(status, lesson_date)`
- `idx_payments_learner_paid_at` on `payments(learner_id, paid_at)`
- `idx_payments_paid_at` on `payments(paid_at)`
- `idx_instructor_blocks_inst_date` on `instructor_blocks(instructor_id, block_date)`
- `idx_instructor_leaves_inst_dates` on `instructor_leaves(instructor_id, start_date, end_date)`
- `idx_learner_documents_learner` on `learner_documents(learner_id)`
- `idx_assessment_requests_status` on `assessment_requests(status, learner_id)`
- `idx_enquiries_status` on `enquiries(status)`
- `idx_challans_vehicle_date` on `challans(vehicle_id, challan_date)`

## Notes
- Dates are `YYYY-MM-DD`. Times are `HH:MM`, 24-hour.
- Refresher: `total_lessons` and `remaining_lessons` stay `NULL`.
- Car + Licence: 20 lessons, the same as Car Learner (`4` simulator sessions within the `20`).
- Two-Wheeler: 10 lessons (`scooter_gearless` or `bike_geared` selected by learner).
