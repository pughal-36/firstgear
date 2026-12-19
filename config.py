import os

# Razorpay is deferred. Keep this False for the offline build.
ONLINE_PAYMENTS_ENABLED = False

# Set FIRSTGEAR_SECRET_KEY in the environment for anything beyond a demo.
SECRET_KEY = os.environ.get("FIRSTGEAR_SECRET_KEY", "dev-only-change-me")

# Demo login password read from environment. Placeholder for local demo only (OPEN).
DEMO_PASSWORD = os.environ.get("FIRSTGEAR_DEMO_PASSWORD", "demo-open-change-me")

# One-click demo logins on the login page. Override via FIRSTGEAR_DEMO_LOGINS=0.
DEMO_LOGINS_ENABLED = os.environ.get("FIRSTGEAR_DEMO_LOGINS", "1").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)

# Maps allowed demo roles to seeded placeholder phones (no passwords stored here).
# D-35: Demo learner login removed; learners register or are enrolled by office staff.
DEMO_ACCOUNTS = {
    "owner": "OPEN-OWNER-1",
    "office_staff": "OPEN-STAFF-1",
    "instructor": "OPEN-INST-01",
    "parent": "OPEN-PARENT-1",
}

# GST percentage applied to school_fee_paise only (never govt_rto_fee_paise). See REQ-PAY-07, D-15, D-31.
GST_PERCENT = 18
GST_RATE = GST_PERCENT / 100

# Extra lesson fee after 20-lesson course is exhausted (integer paise: ₹450.00 = 45000).
EXTRA_LESSON_RATE_PAISE = 45000
EXTRA_LESSON_RATE = 450

# Morning and evening instructor shift time windows (24-hour HH:MM).
SHIFT_WINDOWS = {
    "morning": ("06:00", "13:00"),
    "evening": ("13:00", "20:00"),
}

OPERATING_START = "06:00"
OPERATING_END = "20:00"

# Fixed Asia/Kolkata timezone offset (D-20, REQ-SET-03).
IST_OFFSET_HOURS = 5
IST_OFFSET_MINUTES = 30

# Calendar grid and lunch block rules (D-22).
SLOT_STEP_MINUTES = 15
LUNCH_BLOCK_MINUTES = 60

# In-app reminders window in days (D-18, D-28).
REMINDER_WINDOW_DAYS = 14

# Fixed demo date for reproducible Round 2 walkthrough (D-29, REQ-SEED-03).
DEMO_DATE = os.environ.get("FIRSTGEAR_DEMO_DATE", "2026-12-19")

# Document and signature uploads (REQ-DOC-01, REQ-DOC-02, D-24).
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_UPLOAD_EXTENSIONS = ("pdf", "jpg", "jpeg", "png")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")
BACKUPS_DIR = os.path.join(BASE_DIR, "backups")
