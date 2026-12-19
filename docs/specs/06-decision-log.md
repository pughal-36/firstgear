# 06: Decision log

| ID | Date | Decision | Reason | Status |
|---|---|---|---|---|
| D-1 | Step 0 | Name: FirstGear | Owner's choice | Locked |
| D-2 | Step 0 | Round 2 = five invariants only | 24-hour build | Locked |
| D-3 | Step 1 | Breakdown reassignment changes `vehicle_id` and keeps status `booked` | Keeps one lesson row per slot. Owner to confirm. | To confirm |
| D-4 | Step 0 | Simulators are booked slots inside the 20 lessons | Owner's choice | Locked |
| D-5 | Step 0 | LLR result entered manually by staff | No school-run test | Locked |
| D-6 | Step 0 | Roles: owner, office_staff, instructor, parent, learner | Owner's choice | Locked |
| D-7 | Step 0 | Bootstrap stored locally | Offline rule | Locked |
| D-8 | Step 1 | Razorpay deferred behind `ONLINE_PAYMENTS_ENABLED = False` | Live payments need internet | Locked |
| D-9 | Step 1 | Cash entries get `receipt_no` (`FG-YYYYMMDD-NNNN`) | Owner's choice, needed for bills | Locked |
| D-10 | Step 1 | Refresher lessons recorded under the learner record, no countdown | Owner's choice | Locked |
| D-11 | Step 1 | Refresher billed ₹700 per lesson, recorded manually | Assumed. Owner to confirm the package size. | To confirm |
| D-12 | Step 1 | Car + Licence = 20 lessons, same as Car Learner | Assumed from "everything in Car Learner" | To confirm |
| D-13 | T0 | Bootstrap SHA256 values: `bootstrap.min.css` = `3C8F27E6009CCFD710A905E6DCF12D0EE3C6F2AC7DA05B0572D3E0D12E736FC8`, `bootstrap.bundle.min.js` = `0833B2E9C3A26C258476C46266E6877FC75218625162E0460BE9A3A098A61C6C` (Bootstrap v5.3.3) | Verified locally for offline setup | Done |
| D-14 | T0 | Stage 'failed' → 'ready_for_test' allowed for retest | From PDF retest rule | Locked |
| D-15 | Step 2 | GST 18% on school fee only | Owner's rate. Owner to confirm with an accountant whether course fees are GST-inclusive or exclusive. | To confirm |
| D-16 | T1 | `seed.py` uses `OPEN`-prefixed placeholders for names, phones, vehicle reg numbers, `fee=0` for unconfirmed courses, and `NULL` for hourly rates and insurance/service dates; shift windows set to morning `06:00-13:00` and evening `13:00-20:00` in `config.py` | Avoids inventing real data while keeping schema and demo runnable per `05-tasks.md` | Locked |
| D-17 | T8 | Owner summary `cost_per_car` computes completed car-lesson hours × instructor `hourly_rate` and counts `missing_rate_lessons` when a rate is NULL | Fuel/maintenance tracking is out of scope for Round 2 | Locked |
| D-18 | Step 0 | In-app reminders use a 14-day warning window for licence expiry, insurance expiry, and next service due, plus lessons scheduled for tomorrow (no SMS/WhatsApp/email) | Confirmed for full offline build (`REQ-REM-01`, `REQ-VEH-01`) | Confirmed |
| D-20 | Step 0 | "Now" uses fixed offset `Asia/Kolkata` (`UTC+05:30`) via a helper in `rules.py`, testable with a fixed clock | Avoids Windows tzdata issues and keeps cancellation/challan matching deterministic (`REQ-SET-03`) | Confirmed |
| D-21 | Step 0 | Shift hours are constants in `config.py`: morning `06:00-13:00`, evening `13:00-20:00` (operating hours `06:00-20:00`) | Matches existing `config.SHIFT_WINDOWS` and prompt note on D-21 | Confirmed |
| D-22 | Step 0 | Instructor calendar renders a 15-minute slot grid; lunch blocks are 60 minutes inside the instructor's shift and prevent bookings | Derived from `REQ-CAL-01` and `REQ-CAL-02` (decisions table omitted from prompt) | Confirmed |
| D-23 | Step 0 | Guardian link (`guardians` table) maps `parent_user_id` to `learner_id`; parent sees only linked learner's progress, lessons, and payments (`403` for others) | Enforces `REQ-GUA-01` on server | Confirmed |
| D-24 | Step 0 | Documents (`pdf`, `jpg`, `png`, max 5 MB) and canvas PNG signatures are stored under `uploads/<learner_id>/` (git-ignored) and served only to owner, office_staff, and the learner (plus linked parent if viewing learner) | Derived from `REQ-DOC-01` and `REQ-DOC-02` (decisions table omitted from prompt) | Confirmed |
| D-25 | Step 0 | Backups are written to `backups/` (git-ignored) with timestamped `.db` filenames; owner creates office staff and instructor accounts with unique phone | Derived from `REQ-BKP-01` and `REQ-STAFF-01` (decisions table omitted from prompt) | Confirmed |
| D-26 | Step 0 | Learner self-booking screen allows booking, moving, and cancelling own lessons using the exact same rules as office booking (overlap, shift, lunch block, countdown, 3-hour cancel) | Explicitly stated in `REQ-BOOK-05` | Confirmed |
| D-27 | Step 0 | Progress notes are stored on completed lessons (`lessons.skill_notes`); printable bills show school fee, 18% GST on school fee, and government RTO fee separately | Derived from `REQ-PROG-01`, `REQ-PROG-02`, and `REQ-BILL-01` (decisions table omitted from prompt) | Confirmed |
| D-28 | Step 0 | Reminders are strictly in-app (no outbound SMS, WhatsApp, or email) and respect the 14-day window from D-18 | Explicitly referenced in `REQ-REM-01` | Confirmed |
| D-29 | Step 0 | Demo seed uses placeholder data only (`OPEN` / synthetic demo labels, no real names, phone numbers, or reg numbers) with fixed `DEMO_DATE`, 7 AM rush (15+ learners), lunch block, linked parent, and Car 7 breakdown setup | Explicitly referenced in `REQ-SEED-03` | Confirmed |
| D-30 | Step 2 | Seed split: `seed.py` loads only base data for everyday use (4 courses, 5 demo logins, 18 vehicles, 1 learner, 0 demo lessons/payments/enquiries). `seed_demo.py` adds the demo scenarios only when run. Diagnosis showed zero duplicate rows in `seed.py`, but demo scenarios were previously bundled when running `seed.py` directly. | Separates clean everyday DB from demo rush data (`REQ-SEED-04`) | Locked |
| D-31 | Step 2 | Money stored as integer paise in `*_paise` columns (`courses.fee_paise`, `courses.extra_lesson_rate_paise`, `payments.school_fee_paise`, `gst_amount_paise`, `govt_rto_fee_paise`, `amount_paid_paise`). GST uses integer arithmetic `(fee * 18 + 50) // 100` with `GST_PERCENT = 18`. Display helper `rupees(paise)` formats `₹X.XX`. | Eliminates floating-point drift (`REQ-MON-01`) | Locked |
| D-32 | Step 2 | Self-registration: learners and parents register from the login page with name, phone, and password. Status is `pending` until office staff approve or reject. Pending users cannot log in (`403`). Staff and instructors are created by owner only. No OTP. | Controlled onboarding offline (`REQ-REG-01`, `REQ-REG-02`) | Locked |
| D-33 | Step 2 | Instructor "current session" card on dashboard shows the current lesson and next lesson, or "No lesson now." | Quick glance for instructors (`REQ-SESS-01`) | Locked |
| D-34 | Step 2 | Owner panel has no calendar. Remove calendar links and calendar access from the owner role. | Simplifies owner panel to dashboard, staff, vehicles, reports (`REQ-OWN-03`) | Locked |
| D-35 | Step 1 | Demo learner logins and the seeded demo learner are removed. Owner, office, instructor and parent demo logins stay. Learners are created through registration or staff creation. | Prevents fake learner login; learners register or get enrolled (`REQ-SEED-05`) | Locked |
| D-36 | Step 1 | Learner dashboard template and route removed. Learner features live on the learner timeline (`/timeline`), bookings (`/my/lessons`), and payments (`/my/payments`). | Cleaner learner UX with no empty dashboard (`REQ-LES-01`) | Locked |
| D-37 | Step 1 | Demo clock (`/demo-clock`) available only when `DEMO_LOGINS_ENABLED` is on (`404` when off). Owner and office only. Sets/resets a fixed `Asia/Kolkata (+05:30)` datetime used by every "now" in the app. | Deterministic jury demos for cancellation, reminders, session card, and challans (`REQ-DEM-01`) | Locked |
| D-38 | Step 1 | Registration requires documents (ID, address proof, photo) and drawn signature for `Car Learner` and `Car + Licence`; `Refresher` needs ID only; `Scooter Learner` (Two-Wheeler) documents are optional. | Matches onboarding paperwork rules (`REQ-REG-04`) | Locked |
| D-39 | Step 1 | Lesson plans: each course has a fixed list of rows in `lesson_plans` (Car Learner: 20, Car + Licence: 20, Scooter Learner / Two-Wheeler: 10, Refresher: 5 topics with `lesson_no` 1–5). All seeded `status = 'draft'` (owner to confirm). | Structured curriculum timeline (`REQ-LES-01`) | Locked |
| D-40 | Step 1 | Assessment request: learner requests an assessment for any lesson; office sees open requests and closes them with a note (`assessment_requests`). Both actions write `activity_logs`. | Formal readiness check (`REQ-LES-02`) | Locked |
| D-41 | Step 1 | Instructor notes: free text per lesson plus 1–5 skill ratings (`lesson_ratings`) for `steering`, `reverse parking`, `hill start`, `clutch`, `brake`. | Structured skill tracking (`REQ-PROG-03`) | Locked |
| D-48 | Group 1 | Course fees in paise: Two-Wheeler `350000`, Car Learner `750000`, Car + Licence `1050000`, Refresher `70000` per lesson. GST exclusive at 18% (`D-15`, still "to confirm"). | Fixed fees on registration plan table and billing (`GAP-02`) | To confirm (GST) |
| D-49 | Group 1 | Signature and consent required for Two-Wheeler, Car Learner, and Car + Licence. ID, address, and photo optional for Two-Wheeler. Refresher needs ID and consent. | Consistent onboarding paperwork and consent lock (`GAP-01`) | Locked |
| D-50 | Group 1 | Approval requires `docs_verified`. `assigned_instructor_id` is required for ALL learners before the learner's first booking, not before approval. | Enforces document check at approval without blocking unassigned learners (`GAP-03`) | Locked |
| D-51 | Group 1 | Demo clock passed as `clock=` through every mutating function in `rules.py` to `log_activity()` and `paid_at`. Clock stays in memory. | Ensures consistent IST demo timestamps across logs and payments (`GAP-06`, scheduled next group) | Locked |
| D-52 | Group 1 | Course `"Scooter Learner"` renamed to `"Two-Wheeler"` in `seed.py`, schema, and templates. | Matches brief terminology cleanly (`GAP-02`) | Locked |
| D-53 | Group 2 | Demo clock is passed as `clock=` from `app.py` into every mutating function in `rules.py`, which passes it to `log_activity()` and to the `paid_at` / `created_at` timestamps. Without a `clock` argument, functions use `today_ist()` (`Asia/Kolkata`). | Keeps all timestamps consistent under fixed IST demo clock (`REQ-CLK-01`, `REQ-CLK-02`, `GAP-06`) | Locked |
| D-54 | Group 2 | Seeds use `rules.today_ist()`, never `date.today()` (`GAP-07`). | Ensures deterministic IST seed dates regardless of host timezone | Locked |
| D-55 | Group 2 | All SQL uses static strings or `?` placeholders. Column names are never built with f-strings. Use two static SQL statements instead (`GAP-09`). | Eliminates dynamic SQL construction (`_has_overlap`) | Locked |
| D-56 | Group 2 | An unlinked parent gets HTTP 200 with an empty-state message on `/my/payments`, matching `/my/lessons` and `/progress` (`GAP-05`). | Consistent empty-state UX for parents without linked learners | Locked |
| D-57 | Group 3 | Refresher booking lets the learner choose `car` or `scooter` at booking time. The free-slot finder filters by the chosen `vehicle_type`. (`GAP-15`) | Refresher course has `vehicle_type IS NULL`, so users need a per-booking vehicle selector (`REQ-BOOK-07`) | Locked |
| D-58 | Group 3 | Lesson-plan and course keys use the database name `"Two-Wheeler"`. The doc term `skill_notes` is the canonical field name for free-text lesson notes. (`GAP-10`) | Eliminates terminology mismatch between `Two-Wheeler`/`Scooter Learner` and `skill_notes`/`notes` (`REQ-DOC-03`) | Locked |
| D-61 | DB Integrity | Database integrity rules enforced via `CHECK` constraints in `schema.sql` (`learners.remaining_lessons >= 0` or `NULL`, `has_existing_ll = 0 OR (ll_number IS NOT NULL AND ll_issue_date IS NOT NULL)`, `end_time > start_time` on `lessons` and `instructor_blocks`, `users.gender IN ('male','female','other')` or `NULL`, non-negative integer paise on `payments`), backed by input normalisation and HTTP `400` validation before `INSERT`/`UPDATE`. | Defence-in-depth data integrity (`REQ-DB-01`, `REQ-DB-02`) | Locked |

## Open items (do not build until answered)
1. GST rate per course.
2. Instructor names, phones, and hourly rates.
3. Vehicle registration numbers and insurance and service dates.
4. Demo passwords (set via environment variable).
5. Refresher package size (D-11).
6. Car + Licence lesson count (D-12).