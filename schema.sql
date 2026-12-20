PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  phone TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('owner','office_staff','instructor','parent','learner')),
  gender TEXT CHECK (gender IS NULL OR gender IN ('male','female','other')),
  hourly_rate REAL,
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
  vehicle_type TEXT NOT NULL CHECK (vehicle_type IN ('car','scooter','scooter_gearless','bike_geared')),
  UNIQUE (instructor_id, vehicle_type)
);

CREATE TABLE IF NOT EXISTS courses (
  id INTEGER PRIMARY KEY,
  name TEXT UNIQUE NOT NULL,
  fee_paise INTEGER NOT NULL,
  total_lessons INTEGER,
  lesson_minutes INTEGER NOT NULL,
  vehicle_type TEXT CHECK (vehicle_type IS NULL OR vehicle_type IN ('car','scooter','scooter_gearless','bike_geared')),
  extra_lesson_rate_paise INTEGER NOT NULL DEFAULT 45000
);

CREATE TABLE IF NOT EXISTS learners (
  id INTEGER PRIMARY KEY,
  user_id INTEGER UNIQUE NOT NULL REFERENCES users(id),
  learner_code TEXT UNIQUE NOT NULL CHECK (length(learner_code) = 4 AND learner_code GLOB '[0-9][0-9][0-9][0-9]'),
  access_code TEXT CHECK (access_code IS NULL OR (length(access_code) = 6 AND access_code GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]')),
  application_no TEXT UNIQUE NOT NULL,
  course_id INTEGER NOT NULL REFERENCES courses(id),
  stage TEXT NOT NULL DEFAULT 'enrolled'
    CHECK (stage IN ('enrolled','docs_collected','ll_issued','ready_for_test','passed','failed')),
  prefer_female_instructor INTEGER NOT NULL DEFAULT 0,
  total_lessons INTEGER,
  remaining_lessons INTEGER CHECK (remaining_lessons IS NULL OR remaining_lessons >= 0),
  ll_number TEXT UNIQUE,
  ll_issue_date TEXT,
  test_date TEXT,
  signature_path TEXT,
  pickup_address TEXT,
  guardian_name TEXT,
  guardian_phone TEXT,
  preferred_vehicle_type TEXT CHECK (preferred_vehicle_type IS NULL OR preferred_vehicle_type IN ('car','scooter','scooter_gearless','bike_geared')),
  preferred_time_window TEXT CHECK (preferred_time_window IS NULL OR preferred_time_window IN ('morning','evening')),
  has_existing_ll INTEGER NOT NULL DEFAULT 0,
  consent_accepted INTEGER NOT NULL DEFAULT 0,
  consent_accepted_at TEXT,
  enrolment_locked INTEGER NOT NULL DEFAULT 0,
  docs_verified INTEGER NOT NULL DEFAULT 0,
  ll_verified INTEGER NOT NULL DEFAULT 0,
  assigned_instructor_id INTEGER REFERENCES users(id),
  CHECK (has_existing_ll = 0 OR (ll_number IS NOT NULL AND ll_issue_date IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS vehicles (
  id INTEGER PRIMARY KEY,
  label TEXT NOT NULL,
  vehicle_type TEXT NOT NULL CHECK (vehicle_type IN ('car','scooter','scooter_gearless','bike_geared')),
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
  instructor_id INTEGER NOT NULL REFERENCES users(id),
  start_date TEXT NOT NULL,
  end_date TEXT NOT NULL,
  reason TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
  reviewed_by INTEGER REFERENCES users(id),
  reviewed_at TEXT,
  created_at TEXT NOT NULL,
  CHECK (end_date >= start_date)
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
    CHECK (status IN ('booked','completed','cancelled','cancelled_late','reassigned','needs_reschedule')),
  is_extra INTEGER NOT NULL DEFAULT 0,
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
  CHECK (amount_paid_paise = school_fee_paise + gst_amount_paise + govt_rto_fee_paise)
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
  instructor_id INTEGER NOT NULL REFERENCES users(id),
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
  lesson_type TEXT NOT NULL,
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

CREATE INDEX IF NOT EXISTS idx_learners_learner_code ON learners(learner_code);
CREATE INDEX IF NOT EXISTS idx_learners_application_no ON learners(application_no);
CREATE INDEX IF NOT EXISTS idx_learners_assigned_instructor ON learners(assigned_instructor_id);
CREATE INDEX IF NOT EXISTS idx_learners_stage ON learners(stage);
CREATE INDEX IF NOT EXISTS idx_users_name ON users(name);
CREATE INDEX IF NOT EXISTS idx_users_phone ON users(phone);
CREATE INDEX IF NOT EXISTS idx_lessons_date_instructor ON lessons(lesson_date, instructor_id);
CREATE INDEX IF NOT EXISTS idx_lessons_date_vehicle ON lessons(lesson_date, vehicle_id);
CREATE INDEX IF NOT EXISTS idx_lessons_learner_status ON lessons(learner_id, status);
CREATE INDEX IF NOT EXISTS idx_lessons_status_date ON lessons(status, lesson_date);
CREATE INDEX IF NOT EXISTS idx_payments_learner_paid_at ON payments(learner_id, paid_at);
CREATE INDEX IF NOT EXISTS idx_payments_paid_at ON payments(paid_at);
CREATE INDEX IF NOT EXISTS idx_instructor_blocks_inst_date ON instructor_blocks(instructor_id, block_date);
CREATE INDEX IF NOT EXISTS idx_instructor_leaves_inst_dates ON instructor_leaves(instructor_id, start_date, end_date);
CREATE INDEX IF NOT EXISTS idx_learner_documents_learner ON learner_documents(learner_id);
CREATE INDEX IF NOT EXISTS idx_assessment_requests_status ON assessment_requests(status, learner_id);
CREATE INDEX IF NOT EXISTS idx_enquiries_status ON enquiries(status);
CREATE INDEX IF NOT EXISTS idx_challans_vehicle_date ON challans(vehicle_id, challan_date);
