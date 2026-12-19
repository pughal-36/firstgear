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

CREATE TABLE IF NOT EXISTS courses (
  id INTEGER PRIMARY KEY,
  name TEXT UNIQUE NOT NULL,
  fee_paise INTEGER NOT NULL,
  total_lessons INTEGER,
  lesson_minutes INTEGER NOT NULL,
  vehicle_type TEXT CHECK (vehicle_type IS NULL OR vehicle_type IN ('car','scooter')),
  extra_lesson_rate_paise INTEGER NOT NULL DEFAULT 45000
);

CREATE TABLE IF NOT EXISTS learners (
  id INTEGER PRIMARY KEY,
  user_id INTEGER UNIQUE NOT NULL REFERENCES users(id),
  learner_code TEXT UNIQUE NOT NULL CHECK (length(learner_code) = 4 AND learner_code GLOB '[0-9][0-9][0-9][0-9]'),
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
  preferred_vehicle_type TEXT CHECK (preferred_vehicle_type IS NULL OR preferred_vehicle_type IN ('car','scooter')),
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
  vehicle_type TEXT NOT NULL CHECK (vehicle_type IN ('car','scooter')),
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
  amount_paid_paise INTEGER NOT NULL CHECK (amount_paid_paise >= 0),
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
  amount_paise INTEGER NOT NULL CHECK (amount_paise >= 0),
  matched_lesson_id INTEGER REFERENCES lessons(id)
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
CREATE INDEX IF NOT EXISTS idx_users_name ON users(name);
CREATE INDEX IF NOT EXISTS idx_users_phone ON users(phone);
CREATE INDEX IF NOT EXISTS idx_lessons_date_instructor ON lessons(lesson_date, instructor_id);
