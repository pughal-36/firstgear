# 08: Stage Plan (D-63 to D-77 & Stages 1 to 6)

REGULAR MODE. Work in stages. STOP at the end of every stage and wait for my reply.
Do not commit or push without my approval. Read `AGENTS.md` and `docs/specs/00` to `07` first.

## SAFETY
- Never run `git reset`, `git checkout --`, `git restore`, `git clean`, or anything that discards uncommitted work.
- Do not delete `instance/firstgear.db`. Rebuilding is done by `seed.py` only, after owner approval.
- Stack is locked: Python, Flask, `sqlite3`, Jinja2, local Bootstrap, `unittest`. No new packages, no ORM, no external URLs, no OOP business logic. Keep the existing blueprint layout in `routes/`.
- Names, phones and plates are fictional demo data, marked so in seed comments.

## STAGE 1 DECISIONS (APPROVED)
- Rebuild by backup then `seed.py`. No table-rebuild migration.
- Keep the `parent` role and `guardians` table. The login-page lookup (`D-66`) is the primary parent path.
- CSRF with stdlib only (session token, `hmac.compare_digest`, `SameSite=Lax`, `HttpOnly`).
- `role_required` also checks `users.approval_status` and `instructors.status = 'active'`.
- Demo logins stay on by default, with an env switch and a startup warning. Blank passwords for staff-enrolled learners get a random password shown once to staff.
- Instructors see unassigned learners read-only: name, course, timeline, notes, ratings. No phone, address, guardian phone or LL number.
- `lesson_type` is restricted by course type. Challan matching counts only `booked` and `completed` lessons and flags multiple matches. Add a learner self-overlap check.
- Instructor FKs reference `instructors(user_id)`. `payments` gets `amount_paid_paise > 0` and `amount_paid_paise = school_fee_paise + gst_amount_paise + govt_rto_fee_paise` per row.
- Add `tests/helpers.py` for shared fixtures so the schema change does not touch 20 files by hand.

## DECISIONS (added to `06-decision-log.md` in Stage 2)
- **D-63**: GST is included in the fee. `base = (fee_paise*100 + 59)//118`, `gst = fee_paise - base`. 350000 paise gives base 296610, gst 53390. Govt RTO fee has no GST. Replaces `D-15`.
- **D-64**: Working day 07:00 to 16:30 for every instructor, lunch 12:00 to 13:00. No `instructor_shifts` and no `preferred_time_window`. Lessons start at or after 07:00, end by 16:30, and never overlap lunch. Hours live in `config.py`. Overrides the brief's 06:00 to 20:00 window.
- **D-65**: Keep `users` and `learners`. Keep the existing 4-digit `learner_code`. Add `learners.access_code` (6 digits). Add an `instructors` table (`user_id`, `licence_no`, `joined_on`, `status` active/inactive, `hourly_rate_paise` INTEGER, teaches categories via a child table `instructor_categories`). Remove `users.hourly_rate` (REAL). Owner can edit instructor name, phone, rate, status, licence number.
- **D-66**: Parent lookup on the login page. Input: `learner_code` + `access_code`. Read-only: first name, course, lesson timeline, skill notes and ratings. No payments, documents, phone or address. One generic error for any wrong input. After 5 failures for one `learner_code`, lock lookups for that code for 15 minutes, stored in the database and using the clock helper. Because `learner_code` is only 4 digits, the lockout and the access code are the protection. Keep `parent` role and `guardians` table; login-page lookup is the primary parent path.
- **D-67**: Instructor leave. Instructor applies (date range, reason). Owner approves or rejects. On approval, that instructor's booked lessons on those days move to the next working day, same time, same instructor. If blocked, try another active instructor who teaches that vehicle category. If none, set the lesson to `'needs_reschedule'` and show it in an office queue. One transaction, logged, rollback tested.
- **D-68**: `vehicle_type` values: `car`, `scooter_gearless`, `bike_geared` (under 150 cc). Fleet: 12 cars, 2 gearless scooters, 4 geared bikes, labelled with real Indian models. Plates use the fictional pattern `MH12 FG 0001` onward, marked demo. Learner picks gearless or geared for Two-Wheeler. Vehicle status stays `'active'` or `'maintenance'`.
- **D-69**: Tables `vehicle_fuel_log` (date, litres, amount_paise, odometer optional), `vehicle_expenses` (date, category, amount_paise, note), `insurance_policies` (vehicle_id, provider, policy_no, start_date, annual renewal_date, premium_paise). Owner and office enter them. Owner dashboard shows cost per vehicle.
- **D-70**: Instructor assignment at approval, not registration. Pick among active instructors who teach the learner's category, are not on leave, respect the woman-instructor preference, choose lowest load, break ties with `random.Random(seed)`.
- **D-71**: Instructors search all learners by name. Learners not assigned to them are read-only (name, course, timeline, notes, ratings only; no phone, address, guardian phone, or LL number). Notes and ratings only for their own learners.
- **D-72**: Owner menu keeps dashboard, reports, staff and employee editing, vehicles and costs, leave approvals, backups, demo clock. Owner menu removes reminders, payments, progress, enrolment. Office keeps payments, cash history, income reports.
- **D-73**: Office income reports: filter by date range and method, daily cash register view (count, total), each row links to its receipt. Read-only.
- **D-74**: Learner account section: `learner_code`, `access_code`, instructor, lesson timeline, own payment history.
- **D-75**: No `"(OPEN)"` or `"Instructor 01"` labels. 10 fictional Indian instructor names, 200 learners with fictional Indian names and fake phones from one reserved block, fixed random seed. Owner can edit instructor names.
- **D-76**: Every form keeps entered values on error with HTTP 400 (already built as `D-62`). Keep it working for all new forms.
- **D-77** *(Approved)*: Learner `total_due_paise` = course school fee (or `fee_paise * count` of `booked`/`completed`/`cancelled_late`/`reassigned` `refresher`/`extra` lessons for Refresher — only `'cancelled'` excluded) + GST-inclusive `extra_lesson_rate_paise` for non-cancelled extra lessons + `SUM(payments.govt_rto_fee_paise)`; `balance_due_paise = total_due_paise - SUM(payments.amount_paid_paise)`. Each `payments` row enforces `amount_paid_paise > 0` and `amount_paid_paise = school_fee_paise + gst_amount_paise + govt_rto_fee_paise`, and `record_payment` rejects overpayments (`400`).

## STAGE 1: SIX READ-ONLY REVIEWER PASSES (Completed)
1. Logic verifier
2. Schema reviewer
3. Security reviewer
4. Stack auditor
5. Form and UX tester
6. Data realism reviewer

## STAGE 2: SPEC DELTA (docs only)
Commit `08-stage-plan.md` together with `D-63` to `D-76`, the requirements (`REQ-GST-02`, `REQ-HRS-01`, `REQ-EMP-01`, `REQ-PAR-01`, `REQ-LEV-01`, `REQ-VEH-02` to `REQ-VEH-04`, `REQ-ASG-01`, `REQ-SRCH-01`, `REQ-NAV-02`, `REQ-INC-01`, `REQ-ACC-01`, `REQ-SEED-06`), a refreshed `02-domain-and-schema.md`, cleanup of stale `REAL` and `out_of_service` text, and proposed `D-77` (awaiting approval before any billing code). Commit as `docs(specs): record D-63 to D-77 and schema v2`. STOP.

## STAGE 3A: HARDENING (NO schema change, one commit per item, tests first, suite green)
- `advance_rto_stage`: validate ISO dates and the 30-day rule, catch duplicate `ll_number` (`L-05`, `P5-01`)
- `register_applicant`: catch bad base64 signature (`P5-02`)
- `enrol_page`: safe int for `enquiry_id` (`P5-03`)
- `book_lesson`, `move_lesson`, `book_trial_from_enquiry`: validate date and `lesson_type`, restrict `lesson_type` by course type, add learner self-overlap check (`P5-04`, `L-10`)
- vehicle, block and challan inputs: validate dates and FK existence; challan matching counts only `booked` and `completed` lessons and flags multiple matches (`P5-05`)
- `utils.get_payload` for empty or non-dict JSON, and `ratings` type check (`P5-06`)
- query-param dates and months (`P5-11`)
- challan parse via `to_paise` only, no `float` (`SA-03`)
- CSRF tokens on every POST form, cookie flags (`SameSite=Lax`, `HttpOnly`), strip password from `form_dict` (`SEC-02`, `SEC-09`)
- upload magic bytes, `nosniff`, path containment, `doc_type` allowlist (`SEC-04`, `SEC-08`)
- `role_required` checks approval and active status; demo logins env switch + startup warning; random password shown once for blank staff-enrolled learner passwords (`SEC-03`, `SEC-05`)
- form error fixes from `P5-07` to `P5-09`
STOP and report: commits, test count, `git status`.

## STAGE 3B: SCHEMA V2 AND NEW RULES (only after Stage 3A approval; tests/helpers.py for shared fixtures)
a. schema v2 with the new tables, `CHECK`s and indexes (`SCH-01` to `SCH-11`)
b. GST-inclusive billing, after `D-77` is approved
c. 07:00 to 16:30 day with lunch, removing `instructor_shifts` and `preferred_time_window`
d. balanced instructor assignment at approval (`D-70`)
e. leave with `needs_reschedule` and rollback test (`D-67`)
f. parent lookup POST with lockout and generic error (`D-66`)
Every state change writes `activity_logs` and uses the clock helper. Do not rebuild the local database. STOP and report.

## STAGE 4: SCREENS (tests first, one commit each)
- owner employee edit, leave approvals, vehicle costs, trimmed menu
- office income reports and cash register and reschedule queue
- instructor leave and search (read-only unassigned learners: name, course, timeline, notes, ratings only)
- learner account section
- vehicles with real model names, fuel, expenses, insurance
Each screen: allowed role 200, wrong role 403, logged out 401, no `http://` or `https://`. STOP and report.

## STAGE 5: DATA
- `seed.py` small and learner-free (10 instructors, 18 vehicles, owner, office, parent).
- `seed_bulk.py --count 200` with `random.Random(42)`, idempotent, passing every Reviewer 6 invariant, with tests on a temporary database.
- Update `seed_demo.py` for the new hours.
- Ask before running any seed on `instance/firstgear.db` and give the exact commands.
STOP and report.

## STAGE 6: FINAL REVIEW
Re-run passes 1 to 6, fix blockers with tests, report the test count, `git log --oneline -15`, `git status`, and any REQ still Draft or Partial. Do not push.
