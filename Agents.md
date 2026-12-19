# AGENTS.md: Rules for the coding agent

## Project
FirstGear Driving School Management System. Offline-first, solo build, 24-hour hackathon.

## Before you write any code
1. Read `docs/specs/` in order (00 to 06).
2. Work on one task from `05-tasks.md` at a time, in order.
3. If a requirement or value is marked `OPEN`, stop and ask. Do not guess.

## Locked stack (do not change without approval)
- Python 3.11+ and Flask (the only third-party package)
- SQLite through the built-in `sqlite3` module, with parameterized SQL (`?`)
- Jinja2 templates
- Local Bootstrap 5.3 in `static/` (no CDN)
- Flask `session` and `werkzeug.security` for login
- `unittest` for tests

## Forbidden
- ORMs (SQLAlchemy and similar), Docker, Node.js, Tailwind, background workers
- OOP classes for business logic (use plain functions and dicts)
- Any runtime call to an external API or CDN (the app must run offline)
- New dependencies without asking first
- Features outside `docs/specs/` (for example, live Razorpay, SMS, WhatsApp, e-signature capture)
- Inventing fees, GST rates, names, phone numbers, registration numbers, or dates

## Process rules
1. Implement one REQ at a time. Each REQ needs a passing `unittest`.
2. Mark a REQ `Done` in `01-requirements.md` only when every acceptance criterion passes.
3. Log every decision you make in `06-decision-log.md`, with the date and reason.
4. After each task, stop and report: files changed, tests run, and results. Wait for approval before the next task.

## Code rules
- Every state change (booking, cancel, reassign, payment) runs in one transaction and writes a row to `activity_logs`.
- Check permissions on the server using `session['user_id']` and the role read from the database. Never trust hidden fields or UI buttons.
- HTTP codes: 401 not logged in, 403 wrong role, 409 conflict, 200 or 302 success.
- Every SQL query uses `?` placeholders.
- Keep functions short and named clearly. The code must be readable for a jury demo.
- Business logic lives in `rules.py`. Routes in `app.py` stay thin.

## Definition of done
- All acceptance criteria for the REQ pass in `unittest`.
- Pages load with status 200 with Wi-Fi off.
- Every state change has an `activity_logs` row.
- No `http://` or `https://` URLs in any `<link>` or `<script>` tag.