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

## Process rules (turbo mode)
1. Run tasks from docs/specs/05-tasks.md in order, T0 to T9, without waiting for approval between tasks.
2. For each task: write the unittest tests first, write the code, run all tests, commit on main, push to origin main, then go to the next task.
3. Mark a REQ `Done` in 01-requirements.md only when its acceptance criteria pass.
4. Log every decision in 06-decision-log.md with the date and reason.
5. STOP and report only when one of these happens:
   a. A test still fails after 2 fix attempts.
   b. A value marked OPEN or "To confirm" is needed to finish the task. Do not guess. Use a placeholder only where the spec allows it.
   c. A requirement conflicts with another spec, or needs a new dependency.
   d. git push fails.
   e. An action would delete data, force-push, or rewrite history.
6. When you stop, report: task ID, failing test names and output, the question, and what you have already completed.
7. After T9, report the final `git log --oneline` and tag `round2-demo` only after I approve.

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
- No `http://` or `https://` URLs in any `<link>` or `<script>` tag./

## Git and commit messages
- Work directly on `main`. Do not create branches unless the exception below applies.
- Branch exception: create a branch only when the owner explicitly asks for one, or when a change would leave `main` with failing tests and needs review first. Name it `wip/<short-name>` and merge it back once tests pass.
- Commit after each approved task, never in the middle of one.
- Run `python -m unittest discover -s tests` before every commit. Do not commit if any test fails.
- Push to `origin main` only after the tests pass and the owner approves the task.
- Use Conventional Commits: `type(scope): summary`.
- Allowed types: `feat`, `fix`, `test`, `refactor`, `docs`, `chore`, `style`.
- Scope is the area touched, for example `booking`, `auth`, `db`, `rules`, `payments`, `ui`, `setup`.
- Summary: imperative mood, lowercase, no full stop, 72 characters or fewer.
- Body (when the change is not obvious): explain why, not what. Wrap at 72 characters.
- Footer: `Refs: REQ-...` listing the requirement IDs covered.
- One logical change per commit. Tests and the code they test go in the same commit.
- Never commit `instance/`, `uploads/`, `.venv/`, `__pycache__/`, or any `.db` file.
- Never use vague messages such as `update`, `fix bug`, `changes`, or `wip`.
- Never force-push, rewrite published history, or delete `main`.
- After each push, report the output of `git log --oneline -5` and `git status`.