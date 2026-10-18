"""Read models for jobs: canonical job + every source posting + per-field provenance."""
import json

from . import db

SUMMARY_FIELDS = ("title", "company", "location", "work_mode", "stipend_monthly", "apply_by", "is_open")


def _fields(conn, posting_id: str) -> dict:
    rows = conn.execute("SELECT * FROM posting_fields WHERE posting_id = ? ORDER BY field", (posting_id,)).fetchall()
    return {
        r["field"]: {
            "value": json.loads(r["value"]) if r["value"] is not None else None,
            "status": r["status"], "method": r["method"], "source_url": r["source_url"],
            "retrieved_at": r["retrieved_at"], "run_id": r["run_id"], "note": r["note"],
        }
        for r in rows
    }


def _postings(conn, job_id: str) -> list[dict]:
    rows = conn.execute(
        """SELECT p.posting_id, p.source, p.external_id, p.url, p.retrieved_at, p.fetch_status, l.role, l.reason
           FROM dedupe_links l JOIN postings p USING (posting_id)
           WHERE l.job_id = ? ORDER BY l.role DESC, p.posting_id""",
        (job_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def list_jobs() -> list[dict]:
    with db.connect() as conn:
        jobs = conn.execute("SELECT * FROM jobs ORDER BY job_id").fetchall()
        out = []
        for j in jobs:
            fields = _fields(conn, j["primary_posting_id"])
            out.append({
                "job_id": j["job_id"],
                "primary_posting_id": j["primary_posting_id"],
                "sources": [p["posting_id"] for p in _postings(conn, j["job_id"])],
                **{k: fields.get(k, {}).get("value") for k in SUMMARY_FIELDS},
                "uncertain_fields": [k for k, v in fields.items() if v["status"] != "ok"],
            })
        return out


def get_job(job_id: str) -> dict | None:
    with db.connect() as conn:
        j = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        if j is None:
            return None
        return {
            "job_id": j["job_id"],
            "canonical_key": j["canonical_key"],
            "normalised": json.loads(j["normalised"]),
            "primary_posting_id": j["primary_posting_id"],
            "postings": _postings(conn, job_id),
            "fields": _fields(conn, j["primary_posting_id"]),
        }


def get_run(run_id: str) -> dict | None:
    with db.connect() as conn:
        r = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if r is None:
        return None
    return {**dict(r), "summary": json.loads(r["summary"]) if r["summary"] else None}
