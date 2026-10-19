"""Executor: submit an approved application exactly once.

1. The approval must be 'approved' and its stored payload must still hash to what
   the student approved.
2. The action row is claimed with a UNIQUE idempotency key ("<profile>:<job>") and
   committed *before* any network call, so a crash, retry or double click finds it.
3. Any attempt after the first starts by reading the board's application history.
   If the application is there, we reconcile instead of resubmitting (TC4). If the
   history can't be read, the action stays 'unknown' and we do not retry blindly.
4. The board's response is only *observed* here; receipt verification is a
   separate step.
"""
import json
import os
from datetime import datetime, timezone
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from . import approvals, cap, db
from . import profile as profiles
from .errors import Conflict, NotFound

MAX_ATTEMPTS = 2


def submit_timeout() -> float:
    return float(os.getenv("SUBMIT_TIMEOUT_SECONDS", "8"))


def get_action(action_id: str) -> dict:
    with db.connect() as conn:
        r = conn.execute("SELECT * FROM actions WHERE action_id = ?", (action_id,)).fetchone()
    if r is None:
        raise NotFound(f"No action {action_id}")
    return {**dict(r), "detail": json.loads(r["detail"]) if r["detail"] else {}}


def _update(action_id: str, event: str, info: dict | None = None, **fields) -> dict:
    action = get_action(action_id)
    detail = action["detail"]
    if info:
        detail.setdefault("log", []).append({"at": db.now(), "event": event, **info})
    sets = {**fields, "detail": json.dumps(detail), "updated_at": db.now()}
    with db.connect() as conn:
        conn.execute(f"UPDATE actions SET {', '.join(f'{k} = ?' for k in sets)} WHERE action_id = ?",
                     (*sets.values(), action_id))
        db.log_event(conn, "action", action_id, event, {**(info or {}), **{k: v for k, v in fields.items()
                                                                            if k in ("state", "attempts")}})
    return get_action(action_id)


def _claim(ap: dict) -> tuple[dict, bool]:
    key = f"{ap['profile_id']}:{ap['job_id']}"
    action_id, ts = db.new_id("ACT"), db.now()
    with db.connect() as conn:
        cur = conn.execute(
            """INSERT INTO actions (action_id, idempotency_key, profile_id, approval_id, job_id, payload_hash, state,
                                   attempts, detail, created_at, updated_at)
               VALUES (?,?,?,?,?,?,'claimed',0,?,?,?) ON CONFLICT(idempotency_key) DO NOTHING""",
            (action_id, key, ap["profile_id"], ap["approval_id"], ap["job_id"], ap["payload_hash"],
             json.dumps({"destination": ap["destination"], "posting_id": ap["posting_id"]}), ts, ts),
        )
        created = cur.rowcount == 1
        if created:
            db.log_event(conn, "action", action_id, "action.claimed",
                         {"idempotency_key": key, "approval_id": ap["approval_id"]})
        row = conn.execute("SELECT action_id FROM actions WHERE idempotency_key = ?", (key,)).fetchone()
    return get_action(row["action_id"]), created


def _external_id(posting_id: str) -> str:
    return posting_id.split(":", 1)[1]


def check_history(client: httpx.Client, ap: dict) -> tuple[str, dict | None, str]:
    """('found' | 'absent' | 'unavailable', matching application, url) from the board's own history."""
    url = urljoin(ap["destination"], "/api/applications")
    params = {"email": ap["payload"].get("email", ""), "job_id": _external_id(ap["posting_id"])}
    try:
        resp = client.get(url, params=params, timeout=submit_timeout())
        resp.raise_for_status()
        apps = resp.json()["applications"]
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        return "unavailable", {"error": str(exc)}, url
    return ("found", apps[-1], url) if apps else ("absent", None, url)


def _observe(resp: httpx.Response) -> dict:
    soup = BeautifulSoup(resp.text, "html.parser")
    node = soup.select_one("[data-status]")
    seen = {"http_status": resp.status_code, "status": node.get("data-status") if node else None}
    if node is not None:
        seen.update({k: node.get(f"data-{k.replace('_', '-')}") for k in ("application_id", "receipt_id")})
        if seen["status"] == "rejected":
            seen["missing_fields"] = [li.get("data-field") for li in soup.select(".missing-field")]
    return seen


def execute(approval_id: str, client: httpx.Client) -> dict:
    ap = approvals.get(approval_id)
    if ap["status"] != "approved":
        raise Conflict(f"Approval {approval_id} is {ap['status']}; only approved applications are submitted.")
    approvals.check_integrity(ap)

    with db.connect() as conn:
        existing = conn.execute("SELECT action_id FROM actions WHERE idempotency_key = ?",
                                (f"{ap['profile_id']}:{ap['job_id']}",)).fetchone()
    if existing is None:
        prof = profiles.get_profile(ap["profile_id"], confirmed_only=True)
        # This approval already counts towards the cap, so exclude its own job when checking.
        if cap.remaining(ap["profile_id"], prof["data"]["weekly_cap"], exclude_job=ap["job_id"]) <= 0:
            raise Conflict("Weekly cap reached; not submitting.")

    action, created = _claim(ap)
    if not created and action["state"] == "in_progress":
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(action["updated_at"])).total_seconds()
        if age < submit_timeout() + 30:
            return {**action, "outcome": "in_progress",
                    "message": "This application is being submitted by another request; not submitting twice."}
        action = _update(action["action_id"], "action.stale", {"age_s": int(age)}, state="unknown")
    if not created and action["state"] in ("submitted", "action_required"):
        with db.connect() as conn:
            db.log_event(conn, "action", action["action_id"], "action.resubmit_refused",
                         {"approval_id": ap["approval_id"], "state": action["state"]})
        return {**action, "outcome": "already_done",
                "message": f"Not resubmitted: this job already has action {action['action_id']} ({action['state']})."}
    if not created and action["approval_id"] != ap["approval_id"]:
        _update(action["action_id"], "action.second_approval_seen", {"approval_id": ap["approval_id"]})
    return _attempt(action["action_id"], ap, client)


def _attempt(action_id: str, ap: dict, client: httpx.Client) -> dict:
    action = get_action(action_id)
    if action["attempts"] > 0:
        result, app, url = check_history(client, ap)
        action = _update(action_id, "history.checked", {"url": url, "result": result,
                                                        "application": app if result == "found" else None,
                                                        "error": app.get("error") if result == "unavailable" else None})
        if result == "found":
            state = "submitted" if app["status"] == "received" else "action_required"
            return {**_update(action_id, "action.reconciled",
                              {"from": "history", "board_status": app["status"]},
                              state=state, board_application_id=app["application_id"], last_error=None),
                    "outcome": "reconciled_from_history",
                    "message": "The board already has this application; it was not submitted again."}
        if result == "unavailable":
            return {**_update(action_id, "action.unknown", {"reason": "history unavailable; not retrying blindly"},
                              state="unknown"),
                    "outcome": "unknown",
                    "message": "Could not confirm with the board whether it was received. Not retrying until we can."}
        if action["attempts"] >= MAX_ATTEMPTS:
            return {**_update(action_id, "action.failed", {"reason": "not in history after max attempts"},
                              state="failed"),
                    "outcome": "failed", "message": "Submission did not reach the board after retrying."}

    # Optimistic lock: only one caller can move this action into 'in_progress' for a given attempt number.
    with db.connect() as conn:
        won = conn.execute("UPDATE actions SET state = 'in_progress', attempts = attempts + 1, updated_at = ? "
                           "WHERE action_id = ? AND attempts = ? AND state != 'in_progress'",
                           (db.now(), action_id, action["attempts"])).rowcount == 1
    if not won:
        return {**get_action(action_id), "outcome": "in_progress",
                "message": "Another request is submitting this application right now; not submitting twice."}
    _update(action_id, "action.submitting", {"attempt": action["attempts"] + 1})
    try:
        resp = client.post(ap["destination"], data=ap["payload"], timeout=submit_timeout())
    except httpx.TimeoutException as exc:
        _update(action_id, "action.timeout", {"error": type(exc).__name__, "timeout_s": submit_timeout()},
                state="unknown", last_error=f"timed out after {submit_timeout()}s")
        return _attempt(action_id, ap, client)
    except httpx.TransportError as exc:
        _update(action_id, "action.network_error", {"error": str(exc)}, state="unknown", last_error=str(exc))
        return _attempt(action_id, ap, client)

    seen = _observe(resp)
    if seen["status"] == "received":
        return {**_update(action_id, "action.submitted", {"observed": seen}, state="submitted",
                          board_application_id=seen.get("application_id"), last_error=None),
                "outcome": "submitted", "message": "Submitted. Waiting for independent receipt verification."}
    if seen["status"] == "pending_verification":
        return {**_update(action_id, "action.action_required", {"observed": seen}, state="action_required",
                          board_application_id=seen.get("application_id")),
                "outcome": "action_required",
                "message": "The board sent an OTP to the student's email. The student must enter it on the board; "
                           "the agent never reads or bypasses OTPs."}
    if resp.status_code >= 500:
        _update(action_id, "action.server_error", {"observed": seen}, state="unknown",
                last_error=f"HTTP {resp.status_code}")
        return _attempt(action_id, ap, client)
    reason = {"rejected": f"board rejected the form; missing {seen.get('missing_fields')}",
              "closed": "posting closed before submission"}.get(seen["status"], f"unexpected HTTP {resp.status_code}")
    return {**_update(action_id, "action.failed", {"observed": seen, "reason": reason}, state="failed",
                      last_error=reason),
            "outcome": "failed", "message": reason}


def reconcile(action_id: str, client: httpx.Client) -> dict:
    """Re-read board history for an action that is unknown or waiting on the student (e.g. OTP)."""
    action = get_action(action_id)
    if action["state"] not in ("unknown", "action_required", "in_progress", "claimed"):
        return {**action, "outcome": "unchanged", "message": f"Action is {action['state']}; nothing to reconcile."}
    ap = approvals.get(action["approval_id"])
    result, app, url = check_history(client, ap)
    _update(action_id, "history.checked", {"url": url, "result": result,
                                           "application": app if result == "found" else None})
    if result == "found" and app["status"] == "received":
        return {**_update(action_id, "action.reconciled", {"from": "history", "board_status": app["status"]},
                          state="submitted", board_application_id=app["application_id"], last_error=None),
                "outcome": "submitted", "message": "The board now shows the application as received."}
    if result == "absent" and action["state"] == "unknown":
        return _attempt(action_id, ap, client)
    return {**get_action(action_id), "outcome": action["state"],
            "message": {"found": f"Board status is still {app['status'] if app else ''}.",
                        "absent": "Not on the board yet.", "unavailable": "Board history unavailable."}[result]}
