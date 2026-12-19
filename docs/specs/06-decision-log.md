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

## Open items (do not build until answered)
1. GST rate per course.
2. Instructor names, phones, and hourly rates.
3. Vehicle registration numbers and insurance and service dates.
4. Demo passwords (set via environment variable).
5. Refresher package size (D-11).
6. Car + Licence lesson count (D-12).