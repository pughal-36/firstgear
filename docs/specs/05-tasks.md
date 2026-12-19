# 05: Task list

Work top to bottom. Stop after each task for approval.

## Prompt to give Antigravity for every task
> Read AGENTS.md and docs/specs/00 to 06. Do only task [ID]. List the REQ IDs it covers, write the unittest tests first, then the code. Run the tests and report the output. Do not change anything outside this task. Log decisions in 06-decision-log.md. Stop and wait for my approval.

## Setup
- **T0** Project folders, `requirements.txt`, `.gitignore`, `README.md`, venv, Flask installed, Bootstrap files copied and hashed. Covers REQ-SET-01 (partly).
- **T1** `config.py`, `db.py`, `schema.sql`, `seed.py`. Covers REQ-SET-02. Demo data uses placeholders marked `OPEN`.

## Core
- **T2** Login, logout, role check decorator, `/health`. Covers REQ-AUTH-01, REQ-AUTH-02.
- **T3** Booking with overlap, shift, and hour checks. Covers REQ-BOOK-01 to REQ-BOOK-04.
- **T4** Countdown, late cancellation, extra lessons, simulator counting. Covers REQ-CNT-01 to REQ-CNT-05.
- **T5** Breakdown recovery with rollback and incident log. Covers REQ-FLT-01 to REQ-FLT-03.
- **T6** RTO stages, date rules, challan matching. Covers REQ-RTO-01 to REQ-RTO-04.
- **T7** Cash receipts with receipt numbers, learner payment history, balance, instructor payout. Covers REQ-PAY-01 to REQ-PAY-06.
- **T8** Owner summary (income per course, cost per car). Covers REQ-OWN-01.

## Demo
- **T9** Offline check (Wi-Fi off, all pages 200), demo script, jury walkthrough.

## Not in this task list
REQ-PAY-ONLINE (deferred), enquiries, guardians, learner documents, practice tests.