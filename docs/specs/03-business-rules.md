# 03: Business rules

Each rule is one plain function in `rules.py` with unit tests. Rules are written in plain English here.

- GST = ROUND(school_fee × GST_RATE, 2), where GST_RATE = 0.18 (from config.py).
- GST base is `school_fee` only. `govt_rto_fee` is never taxed.
- Total due = school_fee + gst_amount + govt_rto_fee. Each stays in its own column.

## Booking
- A slot is `[start_time, end_time)` on one date.
- Two slots overlap when `new_start < existing_end` AND `new_end > existing_start`.
- Check the instructor AND the vehicle. Any overlap returns 409.
- Allowed hours are 06:00 to 20:00. Outside these hours returns 409.
- Length: car 45 min, scooter 30 min, refresher 60 min.

## Countdown
- A driving or simulator booking decrements `remaining_lessons` by 1.
- When `remaining_lessons = 0`, the new booking is `lesson_type = 'extra'`, `is_extra = 1`, fee ₹450.
- Refresher has no countdown. Each refresher lesson is ₹700, recorded as a payment by office staff.

## Cancellation
- Hours until start = start datetime minus now.
- 3 or more hours: status `cancelled`, slot freed, `remaining_lessons` +1.
- Under 3 hours: status `cancelled_late`, slot kept, count unchanged.
- Cancelling an already completed or cancelled lesson returns 409.

## Breakdown recovery
1. Mark the vehicle `out_of_service`.
2. Find every `booked` lesson on that vehicle for the given date.
3. For each lesson, find an `active` vehicle of the same type with no overlapping lesson for that time.
4. If every lesson gets a backup, set each to the new vehicle and set the old lesson status to `reassigned`... **see decision D-3.**
5. If any lesson has no backup, roll back everything and return 409 with the list of unmatched lessons.
6. Write one `vehicle_incidents` row and one `activity_logs` row, inside the same transaction.

## RTO
- Test eligible date = `ll_issue_date + 30 days`.
- Licence expiry = `ll_issue_date + 180 days`.
- Warning when today is within 14 days of expiry, or past it.
- Stage moves must follow the order in REQ-RTO-01.

## Challan matching
- Find `lessons` where `vehicle_id` matches, `lesson_date` equals the challan date, and `start_time ≤ challan_time < end_time`.
- Return the learner and instructor if one lesson matches. Return "no match" if none. If more than one matches, return all and flag for the owner.

## Payments
- Total due = `school_fee + gst_amount + govt_rto_fee`. Kept separate in the database.
- Balance due = total due − sum of `amount_paid` for that learner.
- Cash entry requires a learner ID and an amount greater than 0.
- Receipt number: `FG-` + `YYYYMMDD` + `-` + 4-digit sequence for that day. The sequence is read and the row is inserted in the same transaction.
- Learners see only their own payments. Method `cash` is labelled "Cash".

## Instructor payout
- Hours = sum of (end_time − start_time) for `completed` lessons in the period.
- Payout = hours × `users.hourly_rate`. Missing rate returns an error, not zero.

## Online payments
- Not active while `ONLINE_PAYMENTS_ENABLED = False`.

## Decisions to confirm (see 06)
- **D-3:** Breakdown reassignment changes the lesson's `vehicle_id` and keeps its status `booked`, rather than creating a new lesson. Learners are notified in-app only.
- **OPEN:** GST rate for each course.
- **OPEN:** Instructor hourly rates.