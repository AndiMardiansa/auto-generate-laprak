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
        # Kolom keamanan (ditambah 25 Des 2026): email untuk reset password,
        # google_sub untuk login Google UAD, mfa_* untuk TOTP, password_usable
        # = 0 untuk akun yang hanya bisa login lewat Google.
        if "email" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN email TEXT NOT NULL DEFAULT ''")
        if "google_sub" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN google_sub TEXT NOT NULL DEFAULT ''")
        if "mfa_secret" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN mfa_secret TEXT NOT NULL DEFAULT ''")
        if "mfa_enabled" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN mfa_enabled INTEGER NOT NULL DEFAULT 0")
        if "password_usable" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN password_usable INTEGER NOT NULL DEFAULT 1")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS login_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ip TEXT NOT NULL DEFAULT '',
                identifier TEXT NOT NULL DEFAULT '',
                attempted_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS password_reset_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                expires_at REAL NOT NULL,
                used INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
            """
        )
        # Pemakaian Tanya Milo (rate limit 20 pesan/jam per user).
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS milo_chat_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                sent_at REAL NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
            """
        )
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
