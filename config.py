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
DEMO_ACCOUNTS = {
    "owner": "OPEN-OWNER-1",
    "office_staff": "OPEN-STAFF-1",
    "instructor": "OPEN-INST-01",
    "learner": "OPEN-LEARNER-01",
    "parent": "OPEN-PARENT-1",
}

# GST rate applied to school_fee only (never govt_rto_fee). See REQ-PAY-07, D-15.
GST_RATE = 0.18

# Extra lesson fee after 20-lesson course is exhausted.
EXTRA_LESSON_RATE = 450

# Morning and evening instructor shift time windows (24-hour HH:MM).
SHIFT_WINDOWS = {
    "morning": ("06:00", "13:00"),
    "evening": ("13:00", "20:00"),
}

OPERATING_START = "06:00"
OPERATING_END = "20:00"
