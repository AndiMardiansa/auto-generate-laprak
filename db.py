import os
import sqlite3
from contextlib import contextmanager

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "laprakin.db")


@contextmanager
def get_db():
    """Yield a SQLite connection with row_factory enabled.

    WAL mode + busy timeout so the app survives many classmates
    generating at once: readers no longer block the writer, and a
    writer waits up to 5 seconds instead of failing at once with
    "database is locked" when another write is in progress.
    """
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA synchronous=NORMAL")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    """Initialize SQLite tables if they do not exist."""
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                username TEXT NOT NULL UNIQUE,
                nim TEXT NOT NULL DEFAULT '',
                gemini_api_key TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            )
            """
        )
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
        if "nim" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN nim TEXT NOT NULL DEFAULT ''")
        if "gemini_api_key" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN gemini_api_key TEXT NOT NULL DEFAULT ''")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                module_key TEXT NOT NULL,
                module_name TEXT NOT NULL,
                nim TEXT NOT NULL,
                student_name TEXT NOT NULL,
                meeting_number INTEGER NOT NULL,
                class_name TEXT NOT NULL,
                topic_title TEXT NOT NULL,
                pj_assistant TEXT DEFAULT '',
                filename TEXT NOT NULL,
                file_path TEXT NOT NULL,
                word_count INTEGER DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS custom_modules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                module_key TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                short TEXT NOT NULL,
                meetings INTEGER NOT NULL DEFAULT 14,
                tools TEXT NOT NULL DEFAULT '',
                needs_pj INTEGER NOT NULL DEFAULT 0,
                topics_json TEXT NOT NULL DEFAULT '[]',
                slots_json TEXT NOT NULL DEFAULT '{}',
                filename_format TEXT NOT NULL DEFAULT '',
                icon_color TEXT NOT NULL DEFAULT 'blue',
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            )
            """
        )
        mod_cols = [r["name"] for r in conn.execute("PRAGMA table_info(custom_modules)").fetchall()]
        if "slots_json" not in mod_cols:
            conn.execute("ALTER TABLE custom_modules ADD COLUMN slots_json TEXT NOT NULL DEFAULT '{}'")
        if "filename_format" not in mod_cols:
            conn.execute("ALTER TABLE custom_modules ADD COLUMN filename_format TEXT NOT NULL DEFAULT ''")
