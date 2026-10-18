import json
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .config import get_settings

SCHEMA = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(5).upper()}"


@contextmanager
def connect():
    conn = sqlite3.connect(get_settings().db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init() -> None:
    with connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)


def log_event(conn: sqlite3.Connection, entity: str, entity_id: str, kind: str,
              detail: dict | None = None, run_id: str | None = None) -> None:
    conn.execute(
        "INSERT INTO events (run_id, entity, entity_id, kind, detail, at) VALUES (?,?,?,?,?,?)",
        (run_id, entity, entity_id, kind, json.dumps(detail) if detail is not None else None, now()),
    )
