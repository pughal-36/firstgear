# 00: Problem statement

## Name
FirstGear Driving School Management System.

## Context
FirstGear is a driving school in Pune. It trains about 120 new learners a month on 12 dual-control cars, 6 scooters, and 10 instructors. Today it runs on WhatsApp, a whiteboard timetable, and paper files. Enquiries, progress, licence dates, fines, and cash are not tracked in one place.

## Goal
One offline web app that replaces those tools for the core operations.

## Round 2 scope (the five invariants only)
1. **Zero double-booking:** no overlapping lesson for the same instructor or the same vehicle. Overlap returns HTTP 409.
2. **Lesson countdown:** a 20-lesson course counts down. Cancelling 3 or more hours ahead frees the slot and restores the count. Cancelling under 3 hours ahead keeps the count used. Lessons after the course are extra lessons at ₹450.
3. **Breakdown recovery:** one action marks a vehicle out of service and moves its lessons for the day to free backup vehicles of the same type, in one transaction.
4. **RTO stages and challan tracing:** stages move in order. Test eligibility is licence issue date plus 30 days. Licence expiry warning is issue date plus 180 days. A traffic challan is matched to the learner and instructor driving that vehicle at that time.
5. **Split-fee billing and payouts:** school fee, GST, and government RTO fee are stored separately. Office staff record cash receipts with a receipt number. Learners see their payment history. Instructor payout is completed hours times hourly rate.

## Out of scope for Round 2
- Enquiry pipeline screens and trial-to-enrolment flow
- Document uploads
- Practice test question bank
- Live Razorpay payments (designed and deferred behind a flag)
- SMS, WhatsApp, and email reminders (in-app only)
- E-signature capture, fuel cost tracking, and insurance or service reminders beyond display

## Roles
owner, office_staff, instructor, parent, learner.

## Constraints
- Runs on one Windows machine with no internet.
- Solo build within 24 hours.
- Round 1 (abstract review) at 11:45 AM. Round 2 (working core demo) at 3:30 PM. Round 3 (final judging) TBD.