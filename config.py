import os

# Razorpay is deferred. Keep this False for the offline build.
ONLINE_PAYMENTS_ENABLED = False

# Set FIRSTGEAR_SECRET_KEY in the environment for anything beyond a demo.
SECRET_KEY = os.environ.get("FIRSTGEAR_SECRET_KEY", "dev-only-change-me")