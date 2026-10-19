"""Results report and per-job Flight Recorder trace.

Every row in the report says which bucket it is in, why, and links to a trace that
connects posting -> decision -> question/answer -> draft -> approval -> action ->
verification, plus the timestamped event log. Nothing failed or pending is hidden.
"""
import json

from . import cap, db, jobs, matcher, verifier
from . import profile as profiles

BUCKETS = ("applied", "awaiting", "attention", "skipped")
BUCKET_TITLES = {
    "applied": "Applied (receipt verified)",
    "awaiting": "Awaiting your approval or input",
    "attention": "Needs attention",
    "skipped": "Skipped",
}


def _rows(conn, sql: str, args) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, args)]


def _latest_by_job(rows: list[dict]) -> dict[str, dict]:
    out = {}
    for r in rows:  # rows are in insertion order, so the last one per job wins
        out[r["job_id"]] = r
    return out


def report(profile_id: str) -> dict:
    prof = profiles.get_profile(profile_id, confirmed_only=True)
    with db.connect() as conn:
        approvals = _latest_by_job(_rows(conn, "SELECT * FROM approvals WHERE profile_id = ? AND status != 'expired' "
                                               "ORDER BY rowid", (profile_id,)))
        actions = _latest_by_job(_rows(conn, "SELECT * FROM actions WHERE profile_id = ? ORDER BY rowid", (profile_id,)))
        open_q = _rows(conn, "SELECT question_id, job_id, label, question_key FROM questions "
                             "WHERE profile_id = ? AND status = 'open'", (profile_id,))

    rows = []
    for d in matcher.latest_decisions(profile_id):
        job = jobs.get_job(d["job_id"])
        a, ap = actions.get(d["job_id"]), approvals.get(d["job_id"])
        v = verifier.latest(a["action_id"]) if a else None
        questions = [q for q in open_q if q["job_id"] == d["job_id"]]
        bucket, status, reason = _classify(d, ap, a, v, questions)
        rows.append({
            "bucket": bucket, "status": status, "reason": reason,
            "job_id": d["job_id"], "title": job["fields"]["title"]["value"],
            "company": job["fields"]["company"]["value"],
            "sources": [p["posting_id"] for p in job["postings"]],
            "receipt_id": v["receipt_id"] if v and v["state"] == "verified" else None,
            "decision_id": d["decision_id"], "approval_id": ap["approval_id"] if ap else None,
            "action_id": a["action_id"] if a else None, "verification_id": v["verification_id"] if v else None,
            "open_questions": [{"question_id": q["question_id"], "label": q["label"]} for q in questions],
            "trace": f"/api/trace/{d['job_id']}?profile_id={profile_id}",
        })
    order = {b: i for i, b in enumerate(BUCKETS)}
    rows.sort(key=lambda r: (order[r["bucket"]], r["title"]))
    return {
        "profile_id": profile_id, "profile_version": prof["version"], "generated_at": db.now(),
        "weekly_cap": prof["data"]["weekly_cap"], "cap_used": cap.used(profile_id),
        "counts": {b: sum(r["bucket"] == b for r in rows) for b in BUCKETS},
        "titles": BUCKET_TITLES,
        "rows": rows,
    }


def _classify(d: dict, ap: dict | None, a: dict | None, v: dict | None, questions: list[dict]) -> tuple[str, str, str]:
    asks = "; ".join(q["label"] for q in questions)
    if a:
        state = a["state"]
        if state == "submitted" and v and v["state"] == "verified":
            return "applied", "Applied", v["evidence"]["reason"]
        if state == "submitted":
            why = (v["evidence"]["reason"] if v else "verification has not run yet")
            return "attention", f"Submitted, not verified ({v['state'] if v else 'unchecked'})", why
        if state == "action_required":
            return "awaiting", "Waiting for you: enter the OTP", (
                "The board emailed you a one-time code. Enter it on the board; the agent never reads or bypasses OTPs.")
        if state == "failed":
            return "attention", "Failed", a["last_error"] or "submission failed"
        return "attention", "Outcome unknown", (
            "We could not confirm whether the board received it. Board history will be checked before any retry.")
    if ap:
        if ap["status"] == "pending":
            return "awaiting", "Awaiting your approval", "Review the destination and exact content, then approve."
        if ap["status"] == "blocked":
            return "awaiting", "Waiting for your answer", asks or ap["status_reason"]
        if ap["status"] == "approved":
            return "awaiting", "Approved, not yet submitted", "Ready to submit."
        if ap["status"] == "rejected":
            return "skipped", "Rejected by you", "You chose not to send this application."
    if d["outcome"] == "matched":
        return "awaiting", "Ready for review", d["reason"]
    if d["outcome"] == "uncertain":
        return "awaiting", "Waiting for your answer", asks or d["reason"]
    return "skipped", "Skipped", d["reason"]


def trace(profile_id: str, job_id: str) -> dict:
    """Everything that led to this job's current state, in one exportable record."""
    prof = profiles.get_profile(profile_id, confirmed_only=True)
    job = jobs.get_job(job_id)
    with db.connect() as conn:
        decisions = _rows(conn, "SELECT * FROM decisions WHERE profile_id = ? AND job_id = ? ORDER BY rowid",
                          (profile_id, job_id))
        questions = _rows(conn, "SELECT * FROM questions WHERE profile_id = ? AND job_id = ? ORDER BY rowid",
                          (profile_id, job_id))
        drafts = _rows(conn, "SELECT * FROM drafts WHERE profile_id = ? AND job_id = ? ORDER BY rowid",
                       (profile_id, job_id))
        approvals = _rows(conn, "SELECT * FROM approvals WHERE profile_id = ? AND job_id = ? ORDER BY rowid",
                          (profile_id, job_id))
        action = conn.execute("SELECT * FROM actions WHERE idempotency_key = ?",
                              (f"{profile_id}:{job_id}",)).fetchone()
        action = dict(action) if action else None
        verifications = _rows(conn, "SELECT * FROM verifications WHERE action_id = ? ORDER BY rowid",
                              (action["action_id"],)) if action else []
        ids = ([job_id] + [p["posting_id"] for p in job["postings"]] + [q["question_id"] for q in questions]
               + [x["draft_id"] for x in drafts] + [x["approval_id"] for x in approvals]
               + ([action["action_id"]] if action else []))
        events = _rows(conn, f"SELECT at, run_id, entity, entity_id, kind, detail FROM events WHERE entity_id IN "
                             f"({','.join('?' * len(ids))}) ORDER BY event_id", ids)

    def unjson(row: dict, *keys) -> dict:
        return {**row, **{k: json.loads(row[k]) if row.get(k) else row.get(k) for k in keys}}

    # Jobs and postings are shared by every profile and every retrieval run. Keep only this profile's
    # decisions and the retrieval run that produced the field values shown above.
    decision_ids = {d["decision_id"] for d in decisions}
    retrieval_run = job["fields"]["title"]["run_id"]

    def belongs(e: dict) -> bool:
        if e["kind"].startswith("decision."):
            return (json.loads(e["detail"] or "{}")).get("decision_id") in decision_ids
        if e["entity"] == "posting" or e["kind"] == "deduped":
            return e["run_id"] == retrieval_run
        return True

    events = [e for e in events if belongs(e)]

    return {
        "profile": {"profile_id": profile_id, "version": prof["version"], "confirmed_at": prof["confirmed_at"],
                    "cv_sha256": prof["data"]["cv_sha256"]},
        "job": {**{k: job[k] for k in ("job_id", "canonical_key", "normalised", "postings")},
                "fields": {k: v for k, v in job["fields"].items() if k != "application_form"},
                "application_form": job["fields"]["application_form"]},
        "decisions": [unjson(d, "evidence") for d in decisions],
        "questions": [unjson(q, "options") for q in questions],
        "drafts": [unjson(x, "citations", "firewall") for x in drafts],
        "approvals": [unjson(x, "payload", "field_sources", "blocked_on") for x in approvals],
        "action": unjson(action, "detail") if action else None,
        "verifications": [unjson(v, "evidence") for v in verifications],
        "timeline": [unjson(e, "detail") for e in events],
    }
