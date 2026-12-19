# FirstGear Driving School Management System

Offline-first driving school management system built with Python, Flask, SQLite, Jinja2, and local Bootstrap 5.3.

## Setup and Run (PowerShell)

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python seed.py
python app.py
```

If PowerShell blocks script execution:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## Offline Bootstrap 5.3 Assets

Place the compiled Bootstrap 5.3 release files (from getbootstrap.com, not the source zip) here:

- `static/css/bootstrap.min.css`
- `static/js/bootstrap.bundle.min.js`

Verify the first line of `static/css/bootstrap.min.css` starts with `Bootstrap v5.3` and record both SHA256 hashes in `docs/specs/06-decision-log.md` (`D-13`).

## Running Tests

```powershell
python -m unittest discover -s tests
```
