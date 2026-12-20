# FirstGear

FirstGear is an offline driving school management web application built for single-machine operation with Python, Flask, SQLite, Jinja2, and local Bootstrap 5.3. It enforces zero external network dependencies, zero ORMs, and plain-function business logic in `rules.py` backed by parameterized SQLite transactions.

## Scope

| Scene | What the school needs | Where it lives in the app |
|---|---|---|
| Self-registration and onboarding | Pending learner or parent sign-up, document upload, canvas PNG signature, consent lock, and staff approval with balanced instructor assignment | `/register`, `/registrations`, `/enrol` |
| Enquiries and trials | Call, walk-in, and WhatsApp lead tracking, trial lesson booking, and enquiry-to-learner conversion | `/enquiries`, `/enrol` |
| Lesson scheduling and calendar | Fixed 07:00 to 16:30 operating hours, 12:00 to 13:00 lunch break, 15-minute slot grid, overlap prevention, free-slot finder, and learner self-booking | `/bookings`, `/calendar`, `/my/lessons` |
| Breakdown and fleet upkeep | Atomic same-day vehicle reassignment on breakdown, maintenance reasons, fuel and expense logs, insurance policies, and 14-day alerts | `/vehicles`, `/reminders` |
| Instructor leave and rescheduling | Leave requests, owner approval with automatic next-day or backup-instructor moves, and an office reschedule queue | `/leave`, `/leave-approvals`, `/reschedule-queue` |
| Curriculum, ratings, and readiness | Course lesson plans, 1 to 5 skill ratings, `skill_notes`, assessment requests, and PII-safe instructor learner search | `/timeline`, `/progress`, `/assessments`, `/instructor/learners`, `/my/account` |
| Parent progress visibility | Read-only login-page lookup with 4-digit `learner_code` and 6-digit `access_code`, plus optional linked guardian login | `/parent-lookup`, `/my/lessons`, `/progress`, `/my/payments` |
| RTO stages and challan tracing | Ordered licence stage progression, +30-day test eligibility, +180-day expiry warnings, and vehicle/time challan matching | `/rto`, `/my/rto` |
| Split-fee billing and payouts | GST-inclusive receipts (`FG-YYYYMMDD-NNNN`), separate government RTO fees, daily cash register report, printable bills, and integer-paise payouts | `/payments`, `/income-reports`, `/payments/<id>/bill`, `/my/payments`, `/owner` |
| Owner controls, audit, and backups | Course fee updates, staff and instructor management, KPI dashboard and printable reports, `activity_logs`, `.db` backups, and demo clock | `/owner`, `/owner/reports`, `/staff`, `/courses`, `/activity-logs`, `/backups`, `/demo-clock` |

## Stack and constraints

| Component | Status | Choice and reason |
|---|---|---|
| Python 3.11+ and Flask | Used | Single third-party runtime dependency listed in `requirements.txt` |
| `sqlite3` (`PRAGMA foreign_keys = ON`) | Used | Built-in file database in `instance/firstgear.db` with `?` placeholders |
| Jinja2 templates | Used | Server-rendered HTML with sticky form errors and HTTP `400` re-renders |
| Local Bootstrap v5.3.3 (`static/`) | Used | Served from `static/css/` and `static/js/` so pages load with Wi-Fi off |
| `werkzeug.security` and Flask `session` | Used | PBKDF2 password hashes and signed HTTP-only session cookies |
| `unittest` | Used | Standard-library test runner across `tests/` |
| ORMs (SQLAlchemy or similar) | Excluded | Raw parameterized SQL keeps queries explicit and avoids hidden state |
| OOP business service classes | Excluded | Plain functions and dicts in `rules.py` keep rules easy to trace and test |
| Docker, Node.js, Tailwind CSS | Excluded | Single-machine Windows demo setup with zero build step |
| External CDNs, fonts, or APIs | Excluded | Offline requirement forbids `http://` or `https://` `<link>` or `<script>` tags |
| Background workers and schedulers | Excluded | All mutations and reminders run synchronously on request |
| Live Razorpay, SMS, WhatsApp, email | Excluded | Deferred behind `ONLINE_PAYMENTS_ENABLED = False`; reminders are in-app only |

## Architecture

```mermaid
flowchart TD
    B["Browser (Bootstrap 5.3 + signature.js)"] --> APP["app.py (CSRF, session, errors)"]
    APP --> BP_AUTH["routes/auth.py (auth)"]
    APP --> BP_L["routes/learner.py (learner)"]
    APP --> BP_P["routes/parent.py (parent)"]
    APP --> BP_S["routes/staff.py (staff)"]
    APP --> BP_I["routes/instructor.py (instructor)"]
    APP --> BP_O["routes/owner.py (owner)"]
    BP_AUTH --> RULES["rules.py (business logic)"]
    BP_L --> RULES
    BP_P --> RULES
    BP_S --> RULES
    BP_I --> RULES
    BP_O --> RULES
    RULES --> DB["db.py (sqlite3)"]
    DB --> SQLITE[("instance/firstgear.db")]
    RULES --> UPL["uploads/"]
    RULES --> BKP["backups/"]
```

Requests pass through `app.py` for CSRF validation and error handling, hit one of the six Flask blueprints for role checks and payload parsing, and execute business rules in `rules.py` against SQLite or local storage.

Business logic stays in `rules.py` rather than in route handlers so every state transition runs in one explicit SQLite transaction, records an `activity_logs` row, uses the injected `clock` helper consistently, and can be unit-tested directly without an HTTP server. Routes in `routes/*.py` remain thin adapters that enforce `@utils.role_required`, parse form or JSON inputs, call `rules.py`, and render Jinja2 templates or JSON responses.

## Data model

The SQLite schema in `schema.sql` contains 23 tables across two logical groups: people, scheduling, and progress; and onboarding, fleet, finance, and audit.

### People, courses, scheduling, and progress

```mermaid
erDiagram
    users ||--o| instructors : "user_id"
    users ||--o| learners : "user_id"
    users ||--o{ guardians : "parent_user_id"
    instructors ||--o{ instructor_categories : "instructor_id"
    instructors ||--o{ instructor_leaves : "instructor_id"
    instructors ||--o{ instructor_blocks : "instructor_id"
    courses ||--o{ learners : "course_id"
    courses ||--o{ lesson_plans : "course_id"
    instructors ||--o{ learners : "assigned_instructor_id"
    learners ||--o{ lessons : "learner_id"
    instructors ||--o{ lessons : "instructor_id"
    learners ||--o{ guardians : "learner_id"
    lessons ||--o{ lesson_ratings : "lesson_id"
    learners ||--o{ assessment_requests : "learner_id"
    lessons ||--o{ assessment_requests : "lesson_id"

    users {
        int id PK
        text name
        text phone UK
        text role
        text gender
        text approval_status
    }
    instructors {
        int id PK
        int user_id FK
        text licence_no UK
        text joined_on
        text status
        int hourly_rate_paise
    }
    instructor_categories {
        int id PK
        int instructor_id FK
        text vehicle_type
    }
    instructor_leaves {
        int id PK
        int instructor_id FK
        text start_date
        text end_date
        text status
        int reviewed_by FK
    }
    instructor_blocks {
        int id PK
        int instructor_id FK
        text block_date
        text start_time
        text end_time
        text block_type
    }
    courses {
        int id PK
        text name UK
        int fee_paise
        int total_lessons
        int lesson_minutes
        text vehicle_type
        int extra_lesson_rate_paise
    }
    learners {
        int id PK
        int user_id FK
        text learner_code UK
        text access_code
        text application_no UK
        int course_id FK
        text stage
        int remaining_lessons
        text ll_number UK
        int assigned_instructor_id FK
    }
    lesson_plans {
        int id PK
        int course_id FK
        int lesson_no
        text lesson_type
        text title
        text status
    }
    lessons {
        int id PK
        int learner_id FK
        int instructor_id FK
        int vehicle_id FK
        text lesson_type
        text lesson_date
        text start_time
        text end_time
        text status
        int is_extra
    }
    lesson_ratings {
        int id PK
        int lesson_id FK
        text skill
        int rating
    }
    assessment_requests {
        int id PK
        int learner_id FK
        int lesson_id FK
        text status
    }
    guardians {
        int id PK
        int parent_user_id FK
        int learner_id FK
    }
    parent_lookup_attempts {
        text learner_code PK
        int failed_count
        text locked_until
        text updated_at
    }
```

Instructor foreign keys across `learners`, `lessons`, `instructor_categories`, `instructor_leaves`, and `instructor_blocks` reference `instructors(user_id)`, while `parent_lookup_attempts` tracks failed lookup counts by `learner_code` independently of `learners`.

### Onboarding, fleet, finance, and audit

```mermaid
erDiagram
    vehicles ||--o{ lessons : "vehicle_id"
    vehicles ||--o{ insurance_policies : "vehicle_id"
    vehicles ||--o{ vehicle_fuel_log : "vehicle_id"
    vehicles ||--o{ vehicle_expenses : "vehicle_id"
    vehicles ||--o{ vehicle_incidents : "vehicle_id"
    vehicles ||--o{ challans : "vehicle_id"
    lessons ||--o{ vehicle_incidents : "matched_lesson_id"
    lessons ||--o{ challans : "matched_lesson_id"
    learners ||--o{ payments : "learner_id"
    learners ||--o{ learner_documents : "learner_id"
    learners ||--o{ enquiries : "learner_id"
    users ||--o{ payments : "recorded_by"
    users ||--o{ activity_logs : "actor_id"

    vehicles {
        int id PK
        text label
        text vehicle_type
        text reg_no UK
        text status
        text maintenance_reason
        text insurance_expiry
        text next_service_date
    }
    insurance_policies {
        int id PK
        int vehicle_id FK
        text provider
        text policy_no UK
        text start_date
        text renewal_date
        int premium_paise
        int recorded_by FK
    }
    vehicle_fuel_log {
        int id PK
        int vehicle_id FK
        text log_date
        text litres
        int amount_paise
        int odometer
        int recorded_by FK
    }
    vehicle_expenses {
        int id PK
        int vehicle_id FK
        text expense_date
        text category
        int amount_paise
        int recorded_by FK
    }
    vehicle_incidents {
        int id PK
        int vehicle_id FK
        text incident_date
        text incident_time
        int matched_lesson_id FK
        int reassigned_to_vehicle_id FK
    }
    challans {
        int id PK
        int vehicle_id FK
        text challan_date
        text challan_time
        int amount_paise
        int matched_lesson_id FK
        text match_status
    }
    payments {
        int id PK
        int learner_id FK
        text receipt_no UK
        int school_fee_paise
        int gst_amount_paise
        int govt_rto_fee_paise
        int amount_paid_paise
        text method
        int recorded_by FK
        text paid_at
    }
    enquiries {
        int id PK
        text name
        text phone
        text source
        text status
        int learner_id FK
    }
    learner_documents {
        int id PK
        int learner_id FK
        text doc_type
        text file_path
        text uploaded_at
    }
    activity_logs {
        int id PK
        int actor_id FK
        text action
        text details
        text created_at
    }
```

Every vehicle incident, challan, document upload, enquiry, payment receipt, and audit event connects back to `vehicles`, `lessons`, `learners`, or `users` with `PRAGMA foreign_keys = ON` enforced per connection in `db.py`.

### Schema integrity rules (`CHECK` constraints in `schema.sql`)

| Table | Enforced `CHECK` constraints |
|---|---|
| `users` | `role IN ('owner','office_staff','instructor','parent','learner')`; `gender IS NULL OR gender IN ('male','female','other')`; `approval_status IN ('pending','approved','rejected')` |
| `instructors` | `status IN ('active','inactive')`; `hourly_rate_paise IS NULL OR hourly_rate_paise >= 0` |
| `instructor_categories` | `vehicle_type IN ('car','scooter_gearless','bike_geared')` |
| `instructor_leaves` | `status IN ('pending','approved','rejected')`; `end_date >= start_date` |
| `instructor_blocks` | `block_type IN ('lunch','unavailable')`; `end_time > start_time` |
| `courses` | `vehicle_type IS NULL OR vehicle_type IN ('car','scooter_gearless','bike_geared')` |
| `learners` | 4-digit `learner_code` (`GLOB '[0-9][0-9][0-9][0-9]'`); 6-digit `access_code` (`GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]'`); `stage IN ('enrolled','docs_collected','ll_issued','ready_for_test','passed','failed')`; `remaining_lessons IS NULL OR remaining_lessons >= 0`; `preferred_vehicle_type IS NULL OR preferred_vehicle_type IN ('car','scooter_gearless','bike_geared')`; `has_existing_ll = 0 OR (ll_number IS NOT NULL AND ll_issue_date IS NOT NULL)` |
| `vehicles` | `vehicle_type IN ('car','scooter_gearless','bike_geared')`; `status IN ('active','maintenance')`; `maintenance_reason` in allowed maintenance values or `NULL` |
| `vehicle_fuel_log` | `amount_paise > 0`; `odometer IS NULL OR odometer >= 0` |
| `vehicle_expenses` | `amount_paise > 0` |
| `insurance_policies` | `premium_paise > 0`; `renewal_date > start_date` |
| `lessons` | `lesson_type IN ('trial','driving','simulator','refresher','extra')`; `status IN ('booked','completed','cancelled','cancelled_late','reassigned','needs_reschedule')`; `end_time > start_time` |
| `lesson_ratings` | `rating BETWEEN 1 AND 5` |
| `payments` | `school_fee_paise >= 0`; `gst_amount_paise >= 0`; `govt_rto_fee_paise >= 0`; `amount_paid_paise > 0`; `method IN ('cash','card','upi','razorpay')`; `amount_paid_paise = school_fee_paise + gst_amount_paise + govt_rto_fee_paise` |
| `parent_lookup_attempts` | `failed_count >= 0` |
| `challans` | `amount_paise >= 0`; `match_status IN ('unmatched','matched','multiple')` |
| `enquiries` | `source IN ('call','walk-in','WhatsApp')`; `status IN ('new','trial booked','enrolled','lost')` |
| `lesson_plans` | `status IN ('draft','active','archived')` |
| `assessment_requests` | `status IN ('open','closed')` |

## Roles and access

| Role | Navigation menu (`utils.get_nav_links`) | Additional permitted routes (`@utils.role_required`) | Explicitly blocked (`403` / `404`) |
|---|---|---|---|
| `owner` | `/dashboard`, `/owner`, `/owner/reports`, `/staff`, `/courses`, `/vehicles`, `/leave-approvals`, `/activity-logs`, `/backups`, `/demo-clock` (when demo flag on) | `/staff/<id>/edit`, `/leave-approvals/<id>/review`, `/instructors/<id>/payout`, `/vehicles/*`, `/challans`, `/bookings`, `/lessons`, `/lessons/<id>/move`, `/lessons/<id>/cancel`, `/lessons/<id>/complete`, `/lessons/<id>/notes`, `/enquiries*`, `/guardians`, `/rto`, `/learners/<id>/*` (timeline, lessons, documents, signature, payments, rto, assign-instructor), `/payments/<id>/bill`, `/instructors` | `/calendar` (`403`), `/owner-calendar` (`404`), `/progress` (`403`), `/enrol` (`403`), `/registrations` (`403`), `/payments` (`403`), `/income-reports` (`403`), `/reschedule-queue` (`403`), `/reminders` (`403`), `/assessments` (`403`), `/leave` (`403`), `/instructor/learners` (`403`), `/my/*` (`403`) |
| `office_staff` | `/dashboard`, `/registrations`, `/assessments`, `/bookings`, `/calendar`, `/enquiries`, `/enrol`, `/progress`, `/payments`, `/income-reports`, `/reschedule-queue`, `/vehicles`, `/reminders`, `/rto`, `/demo-clock` (when demo flag on) | `/registrations/<id>/review`, `/assessments/<id>/close`, `/calendar/blocks*`, `/enquiries/*`, `/guardians`, `/lessons`, `/lessons/<id>/move`, `/lessons/<id>/cancel`, `/lessons/<id>/complete`, `/lessons/<id>/notes`, `/reschedule-queue/<id>/rebook`, `/vehicles/*`, `/challans`, `/timeline`, `/learners/<id>/*`, `/payments/<id>/bill`, `/instructors` | `/owner*`, `/staff*`, `/courses`, `/leave-approvals*`, `/activity-logs`, `/backups`, `/instructors/<id>/payout`, `/leave`, `/instructor/learners`, `/my/*` |
| `instructor` | `/dashboard` (session card), `/calendar`, `/timeline`, `/progress`, `/instructor/learners`, `/leave` | `/calendar/blocks*` (own only), `/lessons/<id>/complete` and `/lessons/<id>/notes` (own only), `/learners/<id>/timeline`, `/learners/<id>/progress`, `/learners/<id>/rto`, `/instructor/learners/<id>` (read-only if unassigned) | `/owner*`, `/staff*`, `/courses`, `/vehicles*`, `/leave-approvals*`, `/activity-logs`, `/backups`, `/registrations*`, `/enquiries*`, `/enrol`, `/bookings`, `/payments*`, `/income-reports`, `/reschedule-queue`, `/reminders`, `/assessments*`, `/rto`, `/demo-clock`, `/my/*` |
| `parent` | `/dashboard`, `/timeline`, `/my/lessons` (read-only), `/progress`, `/my/payments`, `/my/rto` (plus unauthenticated `POST /parent-lookup` on `/login`) | `/learners/<id>/timeline`, `/learners/<id>/lessons` (read-only), `/learners/<id>/progress`, `/learners/<id>/payments`, `/learners/<id>/rto`, `/payments/<id>/bill` (linked learner via `guardians` only) | Unlinked learners (`403`), `/my/account`, all booking/mutating endpoints, document uploads/downloads, all staff/instructor/owner pages |
| `learner` | `/timeline`, `/my/lessons`, `/progress`, `/my/payments`, `/my/rto`, `/my/documents`, `/my/account` | `/my/lessons/book`, `/lessons`, `/lessons/<id>/move`, `/lessons/<id>/cancel`, `POST /assessments`, `/instructors`, `/learners/<id>/*` (own learner only for timeline, lessons, progress, payments, rto, documents, signature), `/documents/<id>/file`, `/payments/<id>/bill` | `/dashboard` (`404`), other learners' IDs (`403`), all staff/instructor/owner pages |

Every protected route calls `@utils.role_required(...)` (or `@utils.login_required`), which reads `session['user_id']`, loads the user's `role`, `approval_status`, and `instructors.status` directly from SQLite, and returns HTTP `401` when logged out or HTTP `403` for unapproved, inactive, or unauthorized accounts; learner-scoped endpoints additionally enforce `rules.can_access_learner`.

## Business rules

- **Overlap checks (HTTP 409) (`REQ-BOOK-01`):** `rules.book_lesson`, `rules.move_lesson`, `rules.book_trial_from_enquiry`, and `rules.rebook_reschedule_lesson` call `rules._has_overlap` (`start_a < end_b and end_a > start_b`) across `instructor_id`, `vehicle_id`, and `learner_id`, ignoring only `'cancelled'` and `'needs_reschedule'` lessons.
- **Working hours and lunch break (`REQ-BOOK-02`, `REQ-BOOK-06`, `REQ-HRS-01`, `REQ-CAL-01`, `REQ-CAL-02`):** `config.py` fixes `OPERATING_START = "07:00"`, `OPERATING_END = "16:30"`, `LUNCH_START = "12:00"`, and `LUNCH_END = "13:00"`. `rules._check_operating_hours`, `rules._overlaps_fixed_lunch`, `rules._has_block_overlap`, `rules.find_free_slots`, and `rules.build_instructor_day_slots` reject bookings outside `07:00` to `16:30`, overlapping `12:00` to `13:00`, overlapping `instructor_blocks`, or falling on approved leave with HTTP `409`.
- **Countdown and late cancellation (`REQ-CNT-01`, `REQ-CNT-02`, `REQ-CNT-03`, `REQ-CNT-05`, `REQ-SET-03`):** `rules.book_lesson` decrements `learners.remaining_lessons` by `1` for `'driving'` and `'simulator'` bookings (leaving `Refresher` at `NULL`). `rules.cancel_lesson` checks `(start_dt - current_dt) >= timedelta(hours=3)` in fixed `Asia/Kolkata` (`+05:30`): `>= 3` hours sets `status = 'cancelled'`, frees the slot, and restores `remaining_lessons`; `< 3` hours sets `status = 'cancelled_late'`, keeping both the slot blocked and the lesson count used.
- **Extra lessons (`REQ-CNT-04`):** In `rules.book_lesson`, booking `'extra'` or booking `'driving'`/`'simulator'` when `remaining_lessons <= 0` sets `lesson_type = 'extra'`, `is_extra = 1`, and bills `courses.extra_lesson_rate_paise` (`45000` paise / `₹450.00` in `config.EXTRA_LESSON_RATE_PAISE`).
- **Breakdown recovery (`REQ-FLT-01`, `REQ-FLT-02`, `REQ-FLT-03`):** `rules.report_vehicle_breakdown` sets the vehicle `status = 'maintenance'`, finds all `'booked'` lessons on `incident_date`, and assigns each to an `'active'` vehicle of the same `vehicle_type` with no overlap while keeping status `'booked'`. If any lesson lacks a free backup, it rolls back the transaction and returns `409`; otherwise it inserts `vehicle_incidents` and `activity_logs` and commits.
- **Instructor leave (`REQ-LEV-01`):** `rules.apply_instructor_leave` records a `'pending'` leave range; `rules.review_instructor_leave` on `'approved'` attempts in one transaction to move each booked lesson in `[start_date, end_date]` to the instructor's next working day (`_next_working_day_after_leave`), else to another active category-qualified instructor matching female preference, else marks it `'needs_reschedule'` for `rules.list_needs_reschedule_lessons` and `rules.rebook_reschedule_lesson`.
- **Instructor assignment (`REQ-ASG-01`, `REQ-REG-02`):** `rules.review_registration` and `rules.choose_balanced_instructor` pick an `'active'` approved instructor who teaches the learner's required category, is not on approved leave on the approval date, matches `prefer_female_instructor` if set, and has the lowest `learner_load + lesson_load`, breaking ties deterministically with `random.Random(seed)`. Manual reassignment via `rules.assign_learner_instructor` enforces the same active, gender, and category rules.
- **RTO dates (+30 and +180 days) (`REQ-RTO-01`, `REQ-RTO-02`, `REQ-RTO-03`, `REQ-REM-01`):** `rules.advance_rto_stage` enforces `ALLOWED_STAGE_TRANSITIONS` (`enrolled` -> `docs_collected` -> `ll_issued` -> `ready_for_test` -> `passed` or `failed` -> `ready_for_test`) and rejects `test_date < ll_issue_date + 30 days`. `rules.ll_test_eligible_date` adds `30` days, `rules.ll_expiry_date` adds `180` days, and `rules.ll_expiry_status` sets `warning = True` when `days_remaining <= 14`.
- **Challan matching (`REQ-RTO-04`):** `rules.match_and_record_challan` queries `lessons` where `vehicle_id`, `lesson_date = challan_date`, `start_time <= challan_time < end_time`, and `status IN ('booked', 'completed')`. One match stores `match_status = 'matched'` and returns `learner_id` and `instructor_id`; zero matches store `'unmatched'` (returning `"no match"`); more than one match stores `'multiple'` and sets `flagged_for_owner = True`.
- **GST-inclusive billing (`REQ-PAY-07`, `REQ-GST-02`, `REQ-MON-01`):** `rules.compute_bill` and `rules.compute_gst_paise` extract 18% GST from the inclusive school-fee portion using `base = (fee_paise * 100 + 59) // 118` and `gst = fee_paise - base`. For `350000` paise (`₹3500.00`), `base = (350000 * 100 + 59) // 118 = 296610` paise and `gst = 350000 - 296610 = 53390` paise (`296610 + 53390 = 350000`). `govt_rto_fee_paise` carries zero GST.
- **Balance due (`REQ-PAY-05`, `REQ-PAY-07`):** `rules._compute_learner_due_and_paid` computes `total_due_paise` as course `fee_paise` (or for Refresher, `fee_paise * count` of `refresher`/`extra` lessons with status in `('booked', 'completed', 'cancelled_late', 'reassigned')`) plus `extra_count * extra_lesson_rate_paise` for non-cancelled `is_extra = 1` lessons plus `SUM(payments.govt_rto_fee_paise)`, then `balance_due_paise = total_due_paise - SUM(payments.amount_paid_paise)`. `rules.record_payment` rejects overpayments with HTTP `400`.
- **Instructor payout (`REQ-PAY-06`):** `rules.calculate_instructor_payout` sums `end_time - start_time` in minutes across `'completed'` lessons in `YYYY-MM` and returns `(total_minutes * hourly_rate_paise + 30) // 60` in integer paise, returning HTTP `409` if `hourly_rate_paise` is `NULL`.

## Workflows

### a. Learner lifecycle

Learners self-register into a `'pending'` user state or are enrolled directly by office staff, after which RTO stages progress strictly in order with a retest loop from `'failed'` back to `'ready_for_test'`.

```mermaid
stateDiagram-v2
    [*] --> pending: Self-register
    pending --> rejected: Staff rejects
    pending --> enrolled: Approved without existing LL
    pending --> ll_issued: Approved with existing LL
    [*] --> enrolled: Office enrols or converts trial
    enrolled --> docs_collected: Documents collected
    docs_collected --> ll_issued: LL issued with issue date
    ll_issued --> ready_for_test: Test date at least 30d after LL
    ready_for_test --> passed: RTO test passed
    ready_for_test --> failed: RTO test failed
    failed --> ready_for_test: Retest after extra practice
    passed --> [*]
```

Learner registration gates login behind `'approved'` status, while RTO stages enforce linear progression with a single allowed retest transition from `failed` to `ready_for_test`.

### b. Lesson booking and cancellation

Booking validates course rules, operating hours, lunch, leave, blocks, and three-way overlaps before updating the lesson count, while cancellation branches on the 3-hour IST cutoff.

```mermaid
flowchart TD
    A["Booking or cancel request"] --> B{"Action"}
    B -->|"Book"| C["Validate course, category, female pref"]
    C --> D{"07:00-16:30, no lunch, leave, block, overlap?"}
    D -->|"No"| E["Return 409"]
    D -->|"Yes"| F{"remaining_lessons > 0?"}
    F -->|"Yes"| G["Decrement count; insert booked"]
    F -->|"No / extra"| H["Set is_extra=1, Rs 450; insert booked"]
    B -->|"Cancel"| I{"start - now >= 3 hours?"}
    I -->|"Yes"| J["Status cancelled; free slot; count + 1"]
    I -->|"No"| K["Status cancelled_late; keep slot and count"]
    G --> L["Write activity_logs and commit"]
    H --> L
    J --> L
    K --> L
```

Every booking or cancellation executes inside a single SQLite transaction that enforces schedule invariants up front and records the 3-hour cancellation outcome in `activity_logs`.

### c. Vehicle breakdown recovery

Marking a vehicle into maintenance searches for free same-type active backups for every same-day `'booked'` lesson and rolls back the entire operation if any lesson cannot be covered.

```mermaid
sequenceDiagram
    participant Office as Office / Owner
    participant Rules as rules.py
    participant DB as SQLite
    participant Log as activity_logs
    Office->>Rules: report_vehicle_breakdown(vehicle_id, date, time, reason)
    Rules->>DB: UPDATE vehicles SET status='maintenance'
    Rules->>DB: SELECT booked lessons on vehicle_id & date
    Rules->>DB: SELECT active vehicles of same vehicle_type
    alt All lessons find non-overlapping backup
        Rules->>DB: UPDATE lessons SET vehicle_id = backup_id
        Rules->>DB: INSERT INTO vehicle_incidents
        Rules->>Log: INSERT vehicle_breakdown event
        Rules->>DB: COMMIT
        Rules-->>Office: 200 OK + reassignments
    else Any lesson has no free backup
        Rules->>DB: ROLLBACK
        Rules-->>Office: 409 Conflict + unmatched_lessons
    end
```

Breakdown recovery is all-or-nothing: either every affected lesson gets a free backup vehicle of the same category or the vehicle stays active and no incident or audit rows are written.

### d. Instructor leave approval

Approving an instructor leave request cascades over booked lessons in the leave range in one transaction, moving each to the next working day, a qualified backup instructor, or the office reschedule queue.

```mermaid
sequenceDiagram
    participant Instructor
    participant Owner
    participant Rules as rules.py
    participant DB as SQLite
    participant Queue as Reschedule Queue
    Instructor->>Rules: apply_instructor_leave(start_date, end_date, reason)
    Rules->>DB: INSERT instructor_leaves (status='pending')
    Owner->>Rules: review_instructor_leave(leave_id, 'approved')
    Rules->>DB: UPDATE instructor_leaves SET status='approved'
    loop Each booked lesson in leave range
        alt Next working day free for same instructor
            Rules->>DB: UPDATE lessons SET lesson_date = next_day
        else Active qualified backup instructor free on slot
            Rules->>DB: UPDATE lessons SET instructor_id = backup_id
        else No slot available
            Rules->>DB: UPDATE lessons SET status = 'needs_reschedule'
            Rules-->>Queue: Surface in /reschedule-queue
        end
    end
    Rules->>DB: INSERT activity_logs & COMMIT
```

Leave approval never leaves a lesson orphaned on an unavailable instructor; lessons that cannot be moved automatically enter `'needs_reschedule'` for manual office rebooking.

### e. Parent progress lookup

Unauthenticated parents query learner progress from the login page using two numeric codes, with per-code lockout after five consecutive failures.

```mermaid
flowchart TD
    A["POST /parent-lookup (learner_code, access_code)"] --> B{"Valid 4-digit and 6-digit format?"}
    B -->|"Yes"| C{"locked_until > now in parent_lookup_attempts?"}
    C -->|"Yes"| D["Return 400 generic error"]
    C -->|"No"| E{"Approved learner + access_code digest match?"}
    E -->|"Yes"| F["Clear attempts row"]
    F --> G["Return read-only first name, timeline, notes, ratings"]
    B -->|"No"| D
    E -->|"No"| H["Increment failed_count; if >= 5 lock 15 min"]
    H --> D
```

The parent lookup endpoint hides whether a `learner_code` exists or is locked behind one generic error message and locks repeated wrong guesses for 15 minutes in SQLite.

## Security

- **CSRF (`app.py`, `utils.py`, `templates/base.html`):** Each session gets a 32-byte hex token (`utils.get_csrf_token`) checked in constant time (`hmac.compare_digest`) by `verify_csrf` on `POST`, `PUT`, `PATCH`, and `DELETE` requests via form field `csrf_token`, headers `X-CSRF-Token` or `X-CSRFToken`, or JSON key `csrf_token`. `base.html` exposes `<meta name="csrf-token">`. Tests verify all static JS and inline scripts include CSRF tokens on `POST` calls (`test_4_6_all_static_js_and_inline_scripts_send_csrf`). CSRF is off by default only when `create_app(..., testing=True)` unless `csrf_enabled=True`.
- **Cookie flags (`app.py`):** `SESSION_COOKIE_HTTPONLY = True` and `SESSION_COOKIE_SAMESITE = "Lax"`.
- **Upload checks (`rules.py`, `routes/learner.py`, `routes/auth.py`, `app.py`):** Document uploads check `config.ALLOWED_UPLOAD_EXTENSIONS` (`pdf`, `jpg`, `jpeg`, `png`), `rules.ALLOWED_DOC_TYPES` (`ID Proof`, `Address Proof`, `Photo`, `Learner Licence`), `config.MAX_UPLOAD_BYTES` (5 MB, enforced in `rules.py` and Flask `MAX_CONTENT_LENGTH` returning `413`), and file header magic bytes (`%PDF-`, PNG, JPEG). Filenames are sanitized with `uuid4`, downloads verify `full_path.is_relative_to(uploads_root)` and send `X-Content-Type-Options: nosniff`, and signatures validate `data:image/png;base64,` plus PNG magic bytes.
- **Password hashing (`utils.py`, `rules.py`):** Passwords are hashed and verified using `werkzeug.security.generate_password_hash` and `check_password_hash` (PBKDF2), and `utils.form_dict` strips `password` and `csrf_token` before template error re-render.
- **Parent lookup lockout (`rules.py`):** `lookup_parent_progress` compares `access_code` with `hmac.compare_digest`, clears `parent_lookup_attempts` on match, and after `5` failures locks that `learner_code` for `15` minutes using the IST clock helper.
- **Audit logging (`rules.py`):** State-changing operations write a row to `activity_logs` inside the same database transaction as the mutation.
- **What is not covered:** No HTTPS/TLS termination (`SESSION_COOKIE_SECURE` is not set), no brute-force lockout on `/login` or `/register` (lockout exists only on `/parent-lookup`), no malware scanning of uploaded files, no `Content-Security-Policy` header, `DEMO_LOGINS_ENABLED` defaults to enabled unless `FIRSTGEAR_DEMO_LOGINS=0`, and default `SECRET_KEY` / `DEMO_PASSWORD` placeholders in `config.py` must be replaced via environment variables outside local demos.

## Money handling

- **Integer paise everywhere:** Every fee, expense, fuel log, insurance premium, payout, and payment column uses `INTEGER` `*_paise` columns (`schema.sql`). User rupee inputs convert via `Decimal` in `rules.to_paise` (`ROUND_HALF_UP`), and display uses `rules.rupees`.
- **GST-inclusive extraction (`D-63`):** `config.GST_PERCENT = 18` applies only to the school fee portion (`school_fee_paise` + `gst_amount_paise`). `rules.compute_bill` extracts `base = (fee_paise * 100 + 59) // 118` and `gst = fee_paise - base`, so `350000` paise (`₹3500.00`) yields `296610` paise base and `53390` paise GST.
- **Receipt numbers (`REQ-PAY-03`):** `rules._next_receipt_no` generates unique daily sequential numbers formatted `FG-YYYYMMDD-NNNN` inside the payment transaction.
- **Government RTO fee (`govt_rto_fee_paise`):** Government RTO fees carry zero GST and are not included in course fees. Office staff enter `govt_rto_fee_paise` separately per receipt, and `rules._compute_learner_due_and_paid` adds `SUM(payments.govt_rto_fee_paise)` into `total_due_paise` so receipts and learner balance due stay exact.

## Setup

Run these PowerShell commands from a clean clone:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell blocks activation scripts:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Verify or place the compiled Bootstrap v5.3.3 release assets (not the source archive) in `static/`:

- `static/css/bootstrap.min.css` — SHA256 `3C8F27E6009CCFD710A905E6DCF12D0EE3C6F2AC7DA05B0572D3E0D12E736FC8` (`D-13`)
- `static/js/bootstrap.bundle.min.js` — SHA256 `0833B2E9C3A26C258476C46266E6877FC75218625162E0460BE9A3A098A61C6C` (`D-13`)

```powershell
Get-FileHash .\static\css\bootstrap.min.css -Algorithm SHA256
Get-FileHash .\static\js\bootstrap.bundle.min.js -Algorithm SHA256
```

Seed the database in order (or use `python db.py reset --demo` / `flask --app app.py reset-db --demo`):

```powershell
python seed.py
python seed_bulk.py --count 200
python seed_demo.py
```

Run the server:

```powershell
python app.py
```

Offline check: turn off Wi-Fi, open `http://127.0.0.1:5000/login`, and confirm every page and static Bootstrap file returns HTTP `200` with zero `http://` or `https://` references in `<link>` or `<script>` tags (also automated in `tests/test_offline.py` and `tests/test_setup.py`).

## Demo data

| Seeder | Records created |
|---|---|
| `seed.py` | `4` courses (`Car Learner`, `Car + Licence`, `Two-Wheeler`, `Refresher`), `55` draft `lesson_plans`, `13` users (`1` owner, `1` office_staff, `1` parent, `10` active instructors: `6` car-only, `2` two-wheeler-only, `2` all-category), `18` vehicles (`12` `car`, `2` `scooter_gearless`, `4` `bike_geared`, plates `MH12 FG 0001`–`0018`), `18` `insurance_policies`, `36` `vehicle_fuel_log` rows, `18` `vehicle_expenses` rows, `0` learners, `0` lessons, `0` payments |
| `seed_bulk.py --count 200` | Adds `200` learners (using `random.Random(42)`, ~40% Car Learner, ~25% Car + Licence, ~25% Two-Wheeler, ~10% Refresher), `928` lessons (`completed` + `booked`), `3,670` `lesson_ratings`, and `156` GST-inclusive payments (`cash`, `card`, `upi`) |
| `seed_demo.py` | Runs `seed.py` + `seed_bulk.py` if needed, then adds `1` named demo learner (`9899000900`, `learner_code` `7777`, linked to demo parent), `4` completed history lessons, `1` partial UPI payment (`300000` paise), `16` rush-hour lessons on `DEMO_DATE`, `1` next-day reminder lesson, `1` lunch block (`11:00`–`12:00` on `9100000001`), `2` enquiries, and `1` pending learner registration (`9899000999`); totals: `215` users, `201` learners, `949` lessons, `157` payments |

- **Fixed demo date:** `config.DEMO_DATE` defaults to `2026-12-21` (overridable via `FIRSTGEAR_DEMO_DATE`).
- **Demo logins by role (`config.DEMO_ACCOUNTS`):**

| Role | Seeded phone | Notes |
|---|---|---|
| `owner` | `9000000001` | One-click button on `/login` |
| `office_staff` | `9000000002` | One-click button on `/login` |
| `instructor` | `9100000001` | One-click button on `/login` (`9100000001`–`9100000010` seeded) |
| `parent` | `9300000001` | One-click button on `/login`; linked to learner `9899000900` in `seed_demo.py` |
| `learner` | `9899000900` (from `seed_demo.py`) | Excluded from one-click demo buttons (`D-35`); log in via form |

- **Demo password source:** All seeded accounts hash `config.DEMO_PASSWORD`, which is read from the `FIRSTGEAR_DEMO_PASSWORD` environment variable (never rendered in HTML). Set `FIRSTGEAR_DEMO_LOGINS=0` to disable one-click demo logins and `/demo-clock`.
- **Demo clock (`/demo-clock`):** Available to `owner` and `office_staff` when `DEMO_LOGINS_ENABLED` is true (`404` otherwise). Sets or resets `app.config["DEMO_CLOCK_ISO"]` in fixed `Asia/Kolkata` (`+05:30`) and passes it as `clock=` into mutating `rules.py` calls.

## Testing

Run the full `unittest` suite from the repository root:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Latest run: `176` tests passed (`OK`) across `37` test files (`tests/test_*.py`, using shared fixtures in `tests/helpers.py`).

| Area | Test files |
|---|---|
| Setup, offline assets, and DB | `test_setup.py`, `test_offline.py`, `test_db.py`, `test_db_integrity.py`, `test_schema_v2.py` |
| Auth, foundation, and demo clock | `test_auth.py`, `test_login_ui.py`, `test_foundation.py`, `test_demo_clock_and_no_learner_demo.py`, `test_group2_clock.py` |
| Registration, enquiries, docs, and UX | `test_registration.py`, `test_registration_docs.py`, `test_group1_registration.py`, `test_enquiries.py`, `test_enrol_docs.py`, `test_form_retention.py`, `test_hardening.py` |
| Booking, countdown, calendar, and fleet | `test_booking.py`, `test_booking_ui.py`, `test_countdown.py`, `test_calendar.py`, `test_breakdown.py`, `test_group3_refresher.py`, `test_reminders_fleet.py` |
| Progress, timeline, RTO, and money | `test_progress.py`, `test_skill_ratings.py`, `test_session_card.py`, `test_timeline_assessments.py`, `test_rto.py`, `test_payments.py`, `test_owner.py`, `test_owner_money_ui.py`, `test_owner_no_calendar.py` |
| Screens, blueprints, and seeds | `test_blueprints_and_features.py`, `test_stage4_screens.py`, `test_demo_seed.py`, `test_seed_bulk.py` |

## Project layout

```text
firstgear/
├── app.py                  # Flask app factory, CSRF hook, error handlers, CLI commands
├── config.py               # Environment settings, hours, GST rate, demo flags, paths
├── db.py                   # SQLite connection helper, schema init, and reset CLI
├── rules.py                # All business rules as plain transactional functions
├── schema.sql              # SQLite DDL with 23 tables, CHECK constraints, and indexes
├── seed.py                 # Base data seeder (courses, draft plans, staff, 18 vehicles)
├── seed_bulk.py            # Deterministic 200-learner bulk seeder (random.Random(42))
├── seed_demo.py            # Round 2 demo scenario seeder (7 AM rush, breakdown, judge learner)
├── utils.py                # IDs, password hashing, CSRF, sticky forms, role_required, nav
├── requirements.txt        # Pinned third-party dependency list (Flask)
├── routes/                 # Modular Flask blueprints (auth, learner, parent, staff, instructor, owner)
├── templates/              # Jinja2 HTML templates with local Bootstrap 5.3 markup
├── static/                 # Local Bootstrap CSS/JS and signature.js canvas helper
├── tests/                  # 37 unittest modules (176 tests) and shared fixture helpers
├── docs/                   # Demo walkthrough and specs (00 through 08)
├── instance/               # Runtime SQLite database directory (git-ignored)
├── uploads/                # Learner documents and PNG signatures (git-ignored)
└── backups/                # Manual timestamped SQLite backups (git-ignored)
```

## Decisions and requirements

Specifications, requirements, and decisions live under [docs/specs/](docs/specs/) ([00-problem-statement.md](docs/specs/00-problem-statement.md) through [08-stage-plan.md](docs/specs/08-stage-plan.md)) alongside [demo-walkthrough.md](docs/demo-walkthrough.md).

Key architectural decisions from [06-decision-log.md](docs/specs/06-decision-log.md):

- **GST-inclusive pricing (`D-63`):** 18% GST is extracted from school fees (`(fee_paise * 100 + 59) // 118`); government RTO fees are separate and untaxed.
- **Fixed working day (`D-64`):** Every instructor operates `07:00` to `16:30` with a fixed `12:00` to `13:00` lunch break; `instructor_shifts` and `preferred_time_window` were removed.
- **Integer paise and balance due (`D-31`, `D-77`):** All monetary columns store integer paise; learner balance due combines course fees, non-cancelled extra or refresher lessons, and entered RTO fees minus payments.
- **Parent lookup (`D-66`):** Unauthenticated `POST /parent-lookup` uses 4-digit `learner_code` + 6-digit `access_code` with a generic error and a 15-minute lockout after 5 failures.
- **Instructor leave and reschedule queue (`D-67`):** Approved leave cascades lessons to the next working day, another category-qualified instructor, or `'needs_reschedule'` in the office queue.
- **Vehicle categories and fleet (`D-68`, `D-69`):** Vehicles and `instructor_categories` use `'car'`, `'scooter_gearless'`, and `'bike_geared'`, with fuel, expense, and annual insurance logs feeding owner cost-per-vehicle totals.
- **Balanced assignment and owner separation (`D-70`, `D-72`):** Approval auto-assigns the lowest-load qualified active instructor; the owner menu omits calendar, payments, reminders, progress, and enrolment screens.

Open items noted in [06-decision-log.md](docs/specs/06-decision-log.md) awaiting owner confirmation: Refresher package size (`D-11`), Car + Licence lesson count (`D-12`), and production demo/app secrets via environment variables.

## Known limitations

- **Single machine and Flask dev server:** `app.py` runs Flask's built-in development server (`app.run(debug=False)`), intended for single-machine local use rather than multi-worker production hosting.
- **SQLite single writer:** All persistence goes to one SQLite file (`instance/firstgear.db`), which serializes concurrent writes.
- **No HTTPS:** The server runs over plain HTTP locally, and `SESSION_COOKIE_SECURE` is not configured.
- **In-memory demo clock:** `app.config["DEMO_CLOCK_ISO"]` is held in process memory and resets to live `Asia/Kolkata` time whenever the server restarts.
- **Manual backups only:** Backups in `backups/` are triggered manually by the owner on `/backups`; there is no automatic backup schedule or off-machine replication.
- **Razorpay deferred:** `ONLINE_PAYMENTS_ENABLED = False` (`REQ-PAY-ONLINE`); `'razorpay'` payment attempts return HTTP `409`.
- **On-screen reminders only:** `/reminders` displays tomorrow's lessons, expiring LLs, and vehicle papers in the browser; no SMS, WhatsApp, or email notifications are sent.
- **Unverified canvas signatures:** Signatures drawn via `static/js/signature.js` are plain PNG files saved to `uploads/<learner_id>/`, not legally verified cryptographic or Aadhaar e-signatures.
- **Draft lesson plans:** All `55` rows in `lesson_plans` are seeded with `status = 'draft'` (`D-39`) and await owner confirmation.
- **GST treatment unconfirmed:** Inclusive 18% GST extraction (`D-63`) and 1–2 paise per-receipt rounding differences (`D-77`) require confirmation by the school's accountant.
- **Fictional demo dataset:** All seeded people, phone numbers, addresses, licence numbers, policy numbers, and `MH12 FG 0001`–`0018` number plates are fictional demo data (`D-75`).
