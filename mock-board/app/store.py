import json
import os
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS applications (
    application_id TEXT PRIMARY KEY,
    receipt_id     TEXT UNIQUE,
    job_id         TEXT NOT NULL,
    board          TEXT NOT NULL,
    job_title      TEXT NOT NULL,
    company        TEXT NOT NULL,
    full_name      TEXT NOT NULL,
    email          TEXT NOT NULL,
    phone          TEXT,
    cv_url         TEXT NOT NULL,
    cover_note     TEXT,
    answers        TEXT NOT NULL,
    status         TEXT NOT NULL,
    otp            TEXT,
    submitted_at   TEXT NOT NULL,
    received_at    TEXT
);
CREATE INDEX IF NOT EXISTS ix_app_email ON applications(email);
"""


class InvalidOtp(Exception):
    pass


def _db_path() -> str:
    return os.getenv("MOCK_BOARD_DB", "mock_board.db")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def _connect():
    conn = sqlite3.connect(_db_path())
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _public(row: sqlite3.Row | None, include_otp: bool = False) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    d["answers"] = json.loads(d["answers"])
    if not include_otp:
        d.pop("otp")
    return d


def init() -> None:
    with _connect() as conn:
        conn.executescript(SCHEMA)


def reset() -> None:
    with _lock, _connect() as conn:
        conn.execute("DELETE FROM applications")


def create_application(job: dict, fields: dict, answers: dict, pending_otp: bool) -> dict:
    app_id = "APP-" + secrets.token_hex(5).upper()
    ts = _now()
    receipt = None if pending_otp else _receipt_id(job["board"])
    with _lock, _connect() as conn:
        conn.execute(
            "INSERT INTO applications VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                app_id, receipt, job["id"], job["board"], job["title"], job["company"],
                fields["full_name"], fields["email"].lower(), fields.get("phone") or None,
                fields["cv_url"], fields.get("cover_note") or None, json.dumps(answers),
                "pending_verification" if pending_otp else "received",
                f"{secrets.randbelow(10**6):06d}" if pending_otp else None,
                ts, None if pending_otp else ts,
            ),
        )
    return get_application(app_id)


def get_application(app_id: str, include_otp: bool = False) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM applications WHERE application_id = ?", (app_id,)).fetchone()
    return _public(row, include_otp)


def get_by_receipt(receipt_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM applications WHERE receipt_id = ?", (receipt_id,)).fetchone()
    return _public(row)


def confirm_otp(app_id: str, otp: str) -> dict | None:
    app = get_application(app_id, include_otp=True)
    if app is None:
        return None
    if app["status"] == "received":
        return get_application(app_id)
    if otp.strip() != app["otp"]:
        raise InvalidOtp()
    with _lock, _connect() as conn:
        conn.execute(
            "UPDATE applications SET status='received', receipt_id=?, received_at=? WHERE application_id=?",
            (_receipt_id(app["board"]), _now(), app_id),
        )
    return get_application(app_id)


def list_applications(email: str | None = None, job_id: str | None = None, include_otp: bool = False) -> list[dict]:
    sql, args = "SELECT * FROM applications WHERE 1=1", []
    if email:
        sql += " AND email = ?"
        args.append(email.lower())
    if job_id:
        sql += " AND job_id = ?"
        args.append(job_id)
    with _connect() as conn:
        rows = conn.execute(sql + " ORDER BY submitted_at, rowid", args).fetchall()
    return [_public(r, include_otp) for r in rows]


def inbox(email: str, reveal_otp: bool) -> list[dict]:
    """Mock mailbox derived from applications. OTP codes are only revealed to the human-facing page."""
    messages = []
    for app in list_applications(email, include_otp=True):
        if app["otp"]:
            code = app["otp"] if reveal_otp else "[hidden - open the mailbox page to read the code]"
            messages.append({
                "message_id": f"MSG-{app['application_id']}-OTP",
                "to": app["email"],
                "sent_at": app["submitted_at"],
                "subject": f"Verify your application: {app['job_title']} at {app['company']}",
                "body": f"Your verification code is {code}. Enter it on the application page to finish applying.",
                "application_id": app["application_id"],
                "receipt_id": None,
            })
        if app["status"] == "received":
            messages.append({
                "message_id": f"MSG-{app['application_id']}-RCV",
                "to": app["email"],
                "sent_at": app["received_at"],
                "subject": f"Application received: {app['job_title']} at {app['company']}",
                "body": f"Hi {app['full_name']}, we have received your application for {app['job_title']}. "
                        f"Your receipt ID is {app['receipt_id']}.",
                "application_id": app["application_id"],
                "receipt_id": app["receipt_id"],
            })
    return sorted(messages, key=lambda m: m["sent_at"])


def _receipt_id(board: str) -> str:
    return f"RCPT-{board.upper()}-{secrets.token_hex(4).upper()}"
