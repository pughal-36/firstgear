import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "instance" / "firstgear.db"
SCHEMA_FILE = BASE_DIR / "schema.sql"


def get_db():
    """Open a connection with foreign keys enforced and rows as dict-like objects."""
    DATABASE.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create all tables from schema.sql. Safe to run more than once."""
    conn = get_db()
    conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
    conn.commit()
    conn.close()