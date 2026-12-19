import sys
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "instance" / "firstgear.db"
SCHEMA_FILE = BASE_DIR / "schema.sql"


def get_db(db_path=None):
    """Open a SQLite connection with foreign keys enabled and dict-like rows."""
    target = Path(db_path) if db_path is not None else DATABASE
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path=None):
    """Create all tables and indexes from schema.sql. Safe to run more than once."""
    conn = get_db(db_path)
    try:
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


def reset_db(db_path=None, with_demo=False):
    """Drop/recreate the SQLite database cleanly using base or demo seeders."""
    if with_demo:
        import seed_demo

        seed_demo.seed_demo_db(db_path)
    else:
        import seed

        seed.seed_db(db_path)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "init"
    if cmd == "init":
        init_db()
        print(f"Initialized database schema at {DATABASE}")
    elif cmd == "reset":
        demo_flag = "--demo" in sys.argv[2:]
        reset_db(with_demo=demo_flag)
        mode = "demo" if demo_flag else "base"
        print(f"Reset database ({mode} seed) at {DATABASE}")
    else:
        print("Usage: python db.py [init | reset [--demo]]")
        sys.exit(1)
