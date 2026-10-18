"""Verifier: proves an application was received, separately from submitting it.

Inputs are only what the board says *after* the fact:
  1. the receipt API (receipt must exist and match this job, email and application)
  2. the student's inbox (an 'application received' email with the same receipt)
  3. the confirmation screen the executor saw, if any (supporting, never sufficient)

verified = receipt API matches AND (inbox email OR confirmation screen) agrees.
failed   = the board contradicts us (unknown receipt, other job/email/application).
pending  = not enough evidence yet; checked again with backoff, never assumed.
"""
import json
import os
import time
from urllib.parse import urljoin

import httpx

from . import approvals, db, executor
from .errors import Conflict


def _claimed_receipt(action: dict) -> tuple[str | None, str | None]:
    """Receipt the executor saw and where it saw it: ('RCPT-…', 'screen' | 'history')."""
    for entry in reversed(action["detail"].get("log", [])):
        if (entry.get("observed") or {}).get("receipt_id"):
            return entry["observed"]["receipt_id"], "screen"
        if (entry.get("application") or {}).get("receipt_id"):
            return entry["application"]["receipt_id"], "history"
    return None, None


def check_once(action: dict, client: httpx.Client) -> dict:
    ap = approvals.get(action["approval_id"])
    email, external_id = ap["payload"].get("email", "").lower(), ap["posting_id"].split(":", 1)[1]
    receipt, seen_on = _claimed_receipt(action)
    evidence = {"claimed_receipt": receipt, "claimed_from": seen_on}

    if receipt is None:  # e.g. reconciled before the board issued a receipt
        found, app, url = executor.check_history(client, ap)
        evidence["history"] = {"url": url, "result": found}
        receipt = app.get("receipt_id") if found == "found" else None
        if receipt is None:
            return {"state": "pending", "receipt_id": None, "reason": "board has not issued a receipt yet",
                    "evidence": evidence}

    url = urljoin(ap["destination"], f"/api/receipts/{receipt}")
    try:
        resp = client.get(url, timeout=executor.submit_timeout())
    except httpx.HTTPError as exc:
        evidence["receipt_api"] = {"url": url, "error": str(exc)}
        return {"state": "pending", "receipt_id": receipt, "reason": "receipt API unreachable", "evidence": evidence}
    if resp.status_code == 404:
        evidence["receipt_api"] = {"url": url, "http_status": 404}
        return {"state": "failed", "receipt_id": receipt, "reason": "board does not recognise this receipt",
                "evidence": evidence}
    rec = resp.json()
    mismatches = [k for k, ok in {
        "job": rec.get("job_id") == external_id,
        "email": rec.get("email", "").lower() == email,
        "application": not action["board_application_id"] or rec.get("application_id") == action["board_application_id"],
        "status": rec.get("status") == "received",
    }.items() if not ok]
    evidence["receipt_api"] = {"url": url, "http_status": resp.status_code, "mismatches": mismatches,
                               "record": {k: rec.get(k) for k in ("receipt_id", "application_id", "job_id",
                                                                  "status", "received_at")}}
    if mismatches:
        return {"state": "failed", "receipt_id": receipt, "reason": f"receipt does not match this application "
                f"({', '.join(mismatches)})", "evidence": evidence}

    inbox_url = urljoin(ap["destination"], "/api/inbox")
    try:
        messages = client.get(inbox_url, params={"email": email}, timeout=executor.submit_timeout()).json()["messages"]
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        messages, evidence["inbox_error"] = [], str(exc)
    mail = next((m for m in messages if m.get("receipt_id") == receipt), None)
    evidence["inbox"] = ({"url": inbox_url, "message_id": mail["message_id"], "subject": mail["subject"],
                          "sent_at": mail["sent_at"]} if mail else {"url": inbox_url, "found": False})

    confirmations = (["inbox"] if mail else []) + (["screen"] if seen_on == "screen" else [])
    if not confirmations:
        return {"state": "pending", "receipt_id": receipt,
                "reason": "receipt exists but no confirmation email or screen yet", "evidence": evidence}
    return {"state": "verified", "receipt_id": receipt, "method": "+".join(["receipt_api"] + confirmations),
            "reason": "receipt matches job, email and application; confirmed by " + " and ".join(confirmations),
            "evidence": evidence}


def verify(action_id: str, client: httpx.Client, attempts: int | None = None, delay: float | None = None) -> dict:
    action = executor.get_action(action_id)
    if action["state"] != "submitted":
        raise Conflict(f"Action {action_id} is {action['state']}; only submitted applications can be verified.")
    attempts = attempts or int(os.getenv("VERIFY_ATTEMPTS", "3"))
    delay = float(os.getenv("VERIFY_DELAY_SECONDS", "2")) if delay is None else delay
    for i in range(attempts):
        result = check_once(action, client)
        vid = db.new_id("VER")
        with db.connect() as conn:
            conn.execute("INSERT INTO verifications VALUES (?,?,?,?,?,?,?)",
                         (vid, action_id, result["state"], result.get("receipt_id"), result.get("method"),
                          json.dumps({**result["evidence"], "reason": result["reason"], "check": i + 1}), db.now()))
            db.log_event(conn, "action", action_id, f"verification.{result['state']}",
                         {"verification_id": vid, "receipt_id": result.get("receipt_id"), "reason": result["reason"]})
        if result["state"] != "pending":
            break
        if i + 1 < attempts:
            time.sleep(delay * (i + 1))
    return {"verification_id": vid, "action_id": action_id, **result}


def latest(action_id: str) -> dict | None:
    with db.connect() as conn:
        r = conn.execute("SELECT * FROM verifications WHERE action_id = ? ORDER BY rowid DESC LIMIT 1",
                         (action_id,)).fetchone()
    return {**dict(r), "evidence": json.loads(r["evidence"])} if r else None


def verify_pending(profile_id: str, client: httpx.Client) -> list[dict]:
    """Verify every submitted action of this profile that is not verified yet."""
    with db.connect() as conn:
        ids = [r["action_id"] for r in conn.execute(
            "SELECT action_id FROM actions WHERE profile_id = ? AND state = 'submitted' ORDER BY rowid", (profile_id,))]
    out = []
    for action_id in ids:
        last = latest(action_id)
        out.append(last if last and last["state"] == "verified" else verify(action_id, client))
    return out
