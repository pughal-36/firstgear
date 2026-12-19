# 04: Architecture and offline setup

## Files
| File | Purpose |
|---|---|
| `app.py` | Flask routes. Thin. Calls `rules.py` and `db.py`. |
| `rules.py` | Business logic as plain functions. Testable without the web server. |
| `db.py` | Opens SQLite with `PRAGMA foreign_keys = ON`. Runs `schema.sql`. |
| `config.py` | Flags and settings. |
| `schema.sql` | Table definitions (copied from `02-domain-and-schema.md`). |
| `seed.py` | Rebuilds the demo database. |
| `templates/` | Jinja2 pages. `base.html` loads local Bootstrap only. |
| `static/css/bootstrap.min.css` | Bootstrap 5.3 CSS, copied from the official release. |
| `static/js/bootstrap.bundle.min.js` | Bootstrap 5.3 JS bundle, copied from the official release. |
| `tests/` | `unittest` files, one per area (`test_rules.py`, `test_auth.py`, etc.). |
| `instance/` | Holds `firstgear.db`. Git-ignored. |

## Config
- `ONLINE_PAYMENTS_ENABLED = False`
- `SECRET_KEY` read from the environment variable `FIRSTGEAR_SECRET_KEY`. Default for demo only.
- Demo password read from `FIRSTGEAR_DEMO_PASSWORD`.

## Offline rule
- No `<link>` or `<script>` may point to `http://` or `https://` URLs.
- Test: disconnect Wi-Fi, reload every page, confirm Bootstrap files return 200 in the browser Network tab.

## Bootstrap verification
1. Download the compiled Bootstrap 5.3.x release from getbootstrap.com. Not the source zip.
2. Copy `css/bootstrap.min.css` and `js/bootstrap.bundle.min.js` into `static/`.
3. Check that `bootstrap.min.css` begins with `Bootstrap v5.3.x`.
4. Record the SHA256 of both files in `06-decision-log.md`:
   `Get-FileHash .\static\css\bootstrap.min.css -Algorithm SHA256`
   `Get-FileHash .\static\js\bootstrap.bundle.min.js -Algorithm SHA256`

## Setup commands (PowerShell)
```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python seed.py
python app.py
```
If PowerShell blocks scripts: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

`requirements.txt` contains only `Flask`.