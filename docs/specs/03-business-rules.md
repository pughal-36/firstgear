# 03: Business rules

Each rule is one plain function in `rules.py` with unit tests. Rules are written in plain English here.

## Money & GST (D-31, D-63, D-77)
- All money values are stored in integer paise (`*_paise`) and formatted via `rupees(paise)`.
- **GST-inclusive extraction (D-63):** `base = (fee_paise * 100 + 59) // 118` and `gst_amount_paise = fee_paise - base`. For example, `350000` paise gives `school_fee_paise = 296610` and `gst_amount_paise = 53390`. `courses.extra_lesson_rate_paise` is also GST-inclusive (`D-63`).
- GST applies to the school fee only. `govt_rto_fee_paise` has no GST and is entered separately by staff.
- **Learner balance due (D-77):** `total_due_paise` = course fee (or `fee_paise * count` of `booked`/`completed`/`cancelled_late`/`reassigned` `refresher`/`extra` lessons for Refresher — only `'cancelled'` excluded) + `(extra_lessons_count * courses.extra_lesson_rate_paise)` for non-cancelled `is_extra = 1` lessons on fixed courses + `SUM(payments.govt_rto_fee_paise)`. `balance_due_paise = total_due_paise - SUM(payments.amount_paid_paise)`.

## Booking & working hours (D-64, D-65, D-68)
- A slot is `[start_time, end_time)` on one date (`YYYY-MM-DD`, `HH:MM`).
- Two slots overlap when `new_start < existing_end` AND `new_end > existing_start`.
- Check the **instructor**, the **vehicle**, AND the **learner** (self-overlap). Any overlap returns 409.
- Fixed working hours for every instructor: `07:00` to `16:30`, with mandatory lunch `12:00` to `13:00` (`config.py`). Outside `07:00–16:30`, overlapping `12:00–13:00`, overlapping `instructor_blocks`, or falling on an `'approved'` leave returns 409.
- `instructor_shifts` and `preferred_time_window` are removed.
- Length: `car` 45 min, Two-Wheeler (`scooter_gearless` / `bike_geared`) 30 min, `Refresher` 60 min.
- `lesson_type` is restricted by course type (`refresher` for Refresher; `driving`/`simulator`/`extra` for counted courses; `trial` only via enquiries).
- Instructor must be `'active'` in `instructors` and qualified for the vehicle's `vehicle_type` in `instructor_categories`.

## Countdown
- A driving or simulator booking decrements `remaining_lessons` by 1.
- When `remaining_lessons = 0`, the new booking is `lesson_type = 'extra'`, `is_extra = 1`, fee ₹450 (`45000` paise).
- Refresher has no countdown (`total_lessons` and `remaining_lessons` stay `NULL`). Each refresher lesson is ₹700 (`70000` paise).

## Cancellation
- Hours until start = start datetime minus now (`Asia/Kolkata` clock helper).
- `>= 3 hours`: status `cancelled`, slot freed, `remaining_lessons` +1.
- `< 3 hours`: status `cancelled_late`, slot kept, count unchanged.
- Cancelling an already completed or cancelled lesson returns 409.

## Instructor assignment & leave (D-67, D-70)
- **Assignment at approval (D-70):** select from `instructors.status = 'active'` who teach the learner's vehicle category, are not on approved leave on the approval date, honour `prefer_female_instructor`, pick lowest current load, and break ties with `random.Random(seed)`.
- **Leave approval (D-67):** when owner approves leave (`start_date`..`end_date`), booked lessons for that instructor in that range move in one transaction to: (1) the next working day after `end_date` at the same time with the same instructor, else (2) another active instructor teaching that `vehicle_type` (respecting female preference, working hours, lunch, and learner overlap), else (3) status `'needs_reschedule'` in the office reschedule queue. Logged to `activity_logs` and rollback-tested.

## Breakdown recovery
1. Mark the vehicle `'maintenance'` (`maintenance_reason = 'breakdown'`).
2. Find every `'booked'` lesson on that vehicle for the given date.
3. For each lesson, find an `'active'` vehicle of the same `vehicle_type` with no overlapping lesson for that time.
4. If every lesson gets a backup, set each to the backup vehicle (per **D-3**, keeping status `'booked'`).
5. If any lesson has no backup, roll back everything and return 409 with the list of unmatched lessons.
6. Write one `vehicle_incidents` row and one `activity_logs` row inside the same transaction.

## RTO & challan matching
- Test eligible date = `ll_issue_date + 30 days`. Setting `test_date < ll_issue_date + 30 days` returns 400/409.
- Licence expiry = `ll_issue_date + 180 days`. Warning when today is within 14 days of expiry, or past it.
- Stage moves must follow `enrolled → docs_collected → ll_issued → ready_for_test → passed` (`failed → ready_for_test` allowed).
- **Challan matching:** match `lessons` where `vehicle_id`, `lesson_date = challan_date`, `start_time <= challan_time < end_time`, and `status IN ('booked','completed')`. Return learner + instructor for 1 match, `"no match"` for 0, and flag `match_status = 'multiple'` for the owner if >1 match.

## Payments, receipts, and payouts
- Per row: `amount_paid_paise > 0` and `amount_paid_paise = school_fee_paise + gst_amount_paise + govt_rto_fee_paise` exactly. Partial school-fee portions split via `D-63` (`base = (portion * 100 + 59) // 118`, `gst = portion - base`), and `govt_rto_fee_paise` is entered separately.
- `rules.record_payment` enforces `SUM(amount_paid_paise) <= total_due_paise` in the same transaction, returning `400` on overpayment (refunds out of scope; per-receipt GST rounding may differ by 1–2 paise from GST on the full fee).
- Receipt number: `FG-YYYYMMDD-NNNN`, unique, sequence per day inside the same transaction.
- Learners see only their own payments. Method `cash` is labelled `"Cash"`.
- **Instructor payout (D-65):** integer paise `(completed_minutes * instructors.hourly_rate_paise + 30) // 60`. Missing `hourly_rate_paise` returns 409, not zero.

## Parent lookup (D-66)
- Login-page `POST` accepts 4-digit `learner_code` + 6-digit `access_code`.
- Returns read-only first name, course, lesson timeline, skill notes, and ratings only.
- Generic error for any wrong input; 5 failures for one `learner_code` lock lookups for 15 minutes in `parent_lookup_attempts` using the clock helper.

## Online payments
- Not active while `ONLINE_PAYMENTS_ENABLED = False`.

## Decisions to confirm (see 06)
- **D-3:** Breakdown reassignment changes `vehicle_id` and keeps status `'booked'`.
