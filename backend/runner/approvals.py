"""Approval lock: the student approves an exact payload for an exact destination.

prepare() fills the board's own form from the confirmed profile, the cover-note
draft and answers the student has given. A required field the agent cannot fill
from those sources becomes a question and the approval is 'blocked': the agent
never guesses (TC3).

The approval stores sha256(destination, method, payload). approve() must be called
with that hash, so the student approves what they saw; the executor re-checks the
hash before sending. Any edit creates a new approval and expires the old one.
"""
import hashlib
import json

from . import cap, db, jobs, matcher, writer
from . import profile as profiles
from .errors import Conflict, Invalid, NotFound

PROFILE_FIELDS = {
    "full_name": "name", "name": "name", "applicant_name": "name",
    "email": "email", "email_address": "email",
    "phone": "phone", "mobile": "phone", "phone_number": "phone",
    "cv_url": "cv_url", "resume_url": "cv_url", "cv_link": "cv_url", "resume": "cv_url",
}
COVER_FIELDS = {"cover_note", "cover_letter", "message", "why_hire"}


def payload_hash(destination: str, method: str, payload: dict) -> str:
    blob = json.dumps({"destination": destination, "method": method, "payload": payload},
                      sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()


def _latest_draft(profile_id: str, job_id: str) -> dict:
    with db.connect() as conn:
        row = conn.execute("SELECT draft_id FROM drafts WHERE profile_id = ? AND job_id = ? "
                           "ORDER BY rowid DESC LIMIT 1", (profile_id, job_id)).fetchone()
    return writer.get_draft(row["draft_id"]) if row else writer.draft(profile_id, job_id)


def _open_question(conn, profile_id: str, job_id: str, key: str, label: str, options) -> str:
    row = conn.execute("SELECT question_id FROM questions WHERE profile_id = ? AND question_key = ? AND status = 'open'",
                       (profile_id, key)).fetchone()
    if row:
        return row["question_id"]
    qid = db.new_id("Q")
    conn.execute("INSERT INTO questions VALUES (?,?,?,?,?,?,?,?,?,?)",
                 (qid, profile_id, job_id, key, label, json.dumps(options) if options else None, "open", None,
                  db.now(), None))
    db.log_event(conn, "question", qid, "asked", {"key": key, "job_id": job_id, "reason": "required form field "
                                                  "not in profile; agent will not guess"})
    return qid


def prepare(profile_id: str, job_id: str, cover_note: str | None = None) -> dict:
    prof = profiles.get_profile(profile_id, confirmed_only=True)
    job = jobs.get_job(job_id)
    if job is None:
        raise NotFound(f"No job {job_id}")
    decision = next((d for d in matcher.latest_decisions(profile_id) if d["job_id"] == job_id), None)
    if decision is None or decision["outcome"] != "matched":
        raise Conflict(f"Job {job_id} is not matched for this profile; nothing to approve.")
    form = job["fields"]["application_form"]["value"]
    if not job["fields"]["is_open"]["value"] or not form:
        raise Conflict(f"Job {job_id} is not accepting applications.")

    draft = None if cover_note is not None else _latest_draft(profile_id, job_id)
    payload, sources, missing = {}, {}, []
    for field in form["fields"]:
        name = field["name"]
        answer = prof["answers"].get(f"form:{name}")
        if name in PROFILE_FIELDS and prof["data"].get(PROFILE_FIELDS[name]):
            value, source = prof["data"][PROFILE_FIELDS[name]], f"profile v{prof['version']}.{PROFILE_FIELDS[name]}"
        elif name in COVER_FIELDS:
            value, source = ((cover_note, "edited by student") if cover_note is not None
                             else (draft["note"], f"draft {draft['draft_id']}"))
        elif answer:
            value, source = answer["answer"], f"student answer {answer['question_id']}"
        else:
            value, source = None, None
        if value is not None and field.get("options") and value not in field["options"]:
            value, source = None, None  # a stored answer that this form does not accept is not used
        if value is None:
            if field["required"]:
                missing.append(field)
            sources[name] = {"source": "left blank", "required": field["required"]}
            continue
        payload[name] = value
        sources[name] = {"source": source, "required": field["required"]}

    if cover_note is not None:
        allowed = writer.allowed_skills(prof, decision)
        sources[next(n for n in payload if n in COVER_FIELDS)]["firewall"] = writer.audit(
            cover_note, allowed, [], prof["data"]["cv_text"],
            (job["fields"]["title"]["value"], job["fields"]["company"]["value"]))

    destination, method = form["action"], form["method"]
    digest = payload_hash(destination, method, payload)
    with db.connect() as conn:
        same = conn.execute("SELECT approval_id FROM approvals WHERE profile_id = ? AND job_id = ? AND payload_hash = ? "
                            "AND status IN ('pending', 'approved', 'blocked')", (profile_id, job_id, digest)).fetchone()
        if same and not missing:
            return get(same["approval_id"])
        blocked_on = [_open_question(conn, profile_id, job_id, f"form:{f['name']}", f["label"], f.get("options"))
                      for f in missing]
        conn.execute("UPDATE approvals SET status = 'expired', status_reason = 'replaced by a newer version' "
                     "WHERE profile_id = ? AND job_id = ? AND status IN ('pending', 'blocked')", (profile_id, job_id))
        approval_id = db.new_id("APR")
        status = "blocked" if blocked_on else "pending"
        conn.execute(
            "INSERT INTO approvals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (approval_id, profile_id, prof["version"], job_id, job["primary_posting_id"],
             draft["draft_id"] if draft else None, destination, method, json.dumps(payload, ensure_ascii=False),
             digest, json.dumps(sources), json.dumps(blocked_on) if blocked_on else None, status,
             f"waiting for the student to answer {len(blocked_on)} question(s)" if blocked_on else None,
             db.now(), None),
        )
        db.log_event(conn, "approval", approval_id, f"approval.{status}",
                     {"job_id": job_id, "destination": destination, "payload_hash": digest, "blocked_on": blocked_on})
    return get(approval_id)


def get(approval_id: str) -> dict:
    with db.connect() as conn:
        r = conn.execute("SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)).fetchone()
    if r is None:
        raise NotFound(f"No approval {approval_id}")
    return {**dict(r), "payload": json.loads(r["payload"]), "field_sources": json.loads(r["field_sources"]),
            "blocked_on": json.loads(r["blocked_on"]) if r["blocked_on"] else []}


def list_for(profile_id: str, status: str | None = None) -> list[dict]:
    sql, args = "SELECT approval_id FROM approvals WHERE profile_id = ?", [profile_id]
    if status:
        sql += " AND status = ?"
        args.append(status)
    with db.connect() as conn:
        ids = [r["approval_id"] for r in conn.execute(sql + " ORDER BY rowid", args)]
    return [get(i) for i in ids]


def _expire(approval_id: str, reason: str) -> None:
    with db.connect() as conn:
        conn.execute("UPDATE approvals SET status = 'expired', status_reason = ? WHERE approval_id = ?",
                     (reason, approval_id))
        db.log_event(conn, "approval", approval_id, "approval.expired", {"reason": reason})


def check_integrity(ap: dict) -> None:
    """Raise Conflict (and expire the approval) if what would be sent is not what was approved."""
    if payload_hash(ap["destination"], ap["method"], ap["payload"]) != ap["payload_hash"]:
        _expire(ap["approval_id"], "stored payload no longer matches the approved hash")
        raise Conflict("Approval expired: the content changed after it was approved.")
    current = profiles.get_profile(ap["profile_id"], confirmed_only=True)["version"]
    if current != ap["profile_version"]:
        _expire(ap["approval_id"], f"profile changed (v{ap['profile_version']} -> v{current})")
        raise Conflict("Approval expired: the profile changed after it was prepared. Prepare it again.")


def approve(approval_id: str, approved_hash: str) -> dict:
    ap = get(approval_id)
    if ap["status"] != "pending":
        raise Conflict(f"Approval {approval_id} is {ap['status']}" +
                       (f" ({ap['status_reason']})" if ap["status_reason"] else "") + "; it cannot be approved.")
    if approved_hash != ap["payload_hash"]:
        raise Conflict("The content you approved is not the current version of this application. Reload and review it.")
    check_integrity(ap)
    prof = profiles.get_profile(ap["profile_id"], confirmed_only=True)
    left = cap.remaining(ap["profile_id"], prof["data"]["weekly_cap"], exclude_job=ap["job_id"])
    if left <= 0:
        raise Conflict(f"Weekly cap of {prof['data']['weekly_cap']} applications reached; this one waits for next week.")
    with db.connect() as conn:
        conn.execute("UPDATE approvals SET status = 'approved', decided_at = ? WHERE approval_id = ?",
                     (db.now(), approval_id))
        db.log_event(conn, "approval", approval_id, "approval.approved",
                     {"payload_hash": approved_hash, "destination": ap["destination"]})
    return get(approval_id)


def reject(approval_id: str) -> dict:
    ap = get(approval_id)
    if ap["status"] not in ("pending", "blocked"):
        raise Conflict(f"Approval {approval_id} is {ap['status']}; it cannot be rejected.")
    with db.connect() as conn:
        conn.execute("UPDATE approvals SET status = 'rejected', decided_at = ? WHERE approval_id = ?",
                     (db.now(), approval_id))
        db.log_event(conn, "approval", approval_id, "approval.rejected", {})
    return get(approval_id)


def edit(approval_id: str, cover_note: str) -> dict:
    ap = get(approval_id)
    if ap["status"] not in ("pending", "blocked"):
        raise Conflict(f"Approval {approval_id} is {ap['status']}; prepare a new one to change it.")
    if len(cover_note.split()) < 20:
        raise Invalid(["cover note is too short (under 20 words)"])
    return prepare(ap["profile_id"], ap["job_id"], cover_note=cover_note)


def rebuild_blocked(profile_id: str) -> list[dict]:
    """After the student answers form questions, re-prepare the approvals that were waiting on them."""
    return [prepare(ap["profile_id"], ap["job_id"]) for ap in list_for(profile_id, "blocked")]
