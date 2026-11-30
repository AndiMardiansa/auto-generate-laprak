import os
from contextlib import contextmanager

import pymysql
import pymysql.cursors


class _CompatRow(dict):
    """Row supporting both column-name lookup (row['id']) and positional index (row[0])."""

    def __init__(self, mapping):
        super().__init__(mapping)
        self._values = list(mapping.values())

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


class _MySQLCursorWrapper:
    def __init__(self, cursor):
        self._cur = cursor
        self.lastrowid = cursor.lastrowid

    def fetchone(self):
        row = self._cur.fetchone()
        return _CompatRow(row) if isinstance(row, dict) else row

    def fetchall(self):
        rows = self._cur.fetchall()
        return [_CompatRow(r) if isinstance(r, dict) else r for r in rows]


class _MySQLConnWrapper:
    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql, params=()):
        mysql_sql = sql.replace("?", "%s")
        cur = self._conn.cursor()
        cur.execute(mysql_sql, params or ())
        return _MySQLCursorWrapper(cur)

    def commit(self):
        self._conn.commit()

    def close(self):
        self._conn.close()


def _load_dotenv_vars() -> dict[str, str]:
    """Read key=value pairs from local .env file if present."""
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    values: dict[str, str] = {}
    if not os.path.exists(env_path):
        return values
    try:
        with open(env_path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return values


def _mysql_config() -> dict:
    dotenv = _load_dotenv_vars()
    return {
        "host": (os.environ.get("MYSQL_HOST") or dotenv.get("MYSQL_HOST") or "127.0.0.1").strip(),
        "port": int(os.environ.get("MYSQL_PORT") or dotenv.get("MYSQL_PORT") or 3306),
        "user": (os.environ.get("MYSQL_USER") or dotenv.get("MYSQL_USER") or "admin").strip(),
        "password": (
            os.environ.get("MYSQL_PASSWORD")
            if "MYSQL_PASSWORD" in os.environ
            else dotenv.get("MYSQL_PASSWORD", "")
        ),
        "database": (os.environ.get("MYSQL_DATABASE") or dotenv.get("MYSQL_DATABASE") or "labcraft").strip(),
    }


@contextmanager
def get_db():
    """Yield a MySQL connection."""
    cfg = _mysql_config()
    raw_conn = pymysql.connect(
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        database=cfg["database"],
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
    )
    conn = _MySQLConnWrapper(raw_conn)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    """Initialize users and reports tables in MySQL if they do not exist."""
    cfg = _mysql_config()
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INT AUTO_INCREMENT PRIMARY KEY,
                full_name VARCHAR(255) NOT NULL,
                username VARCHAR(120) NOT NULL UNIQUE,
                nim VARCHAR(64) NOT NULL DEFAULT '',
                password_hash VARCHAR(255) NOT NULL,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reports (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                module_key VARCHAR(64) NOT NULL,
                module_name VARCHAR(255) NOT NULL,
                nim VARCHAR(64) NOT NULL,
                student_name VARCHAR(255) NOT NULL,
                meeting_number INT NOT NULL,
                class_name VARCHAR(64) NOT NULL,
                topic_title VARCHAR(255) NOT NULL,
                pj_assistant VARCHAR(255) DEFAULT '',
                filename VARCHAR(255) NOT NULL,
                file_path VARCHAR(512) NOT NULL,
                word_count INT DEFAULT 0,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT fk_reports_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """
        )
        col_check = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = ? AND TABLE_NAME = 'users' AND COLUMN_NAME = 'nim'
            """,
            (cfg["database"],),
        ).fetchone()
        if not col_check["cnt"]:
            conn.execute("ALTER TABLE users ADD COLUMN nim VARCHAR(64) NOT NULL DEFAULT ''")
