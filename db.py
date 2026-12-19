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
    """Create all tables from schema.sql. Safe to run more than once."""
    conn = get_db(db_path)
    try:
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()
