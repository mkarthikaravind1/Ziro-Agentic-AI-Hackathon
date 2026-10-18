"""Retrieval run: read every board, store each value with provenance, group duplicates."""
import json
from dataclasses import dataclass

import httpx

from . import db
from .dedupe import canonical, job_id_for
from .sources import SOURCES, Extracted, parse_detail


@dataclass
class Fetched:
    posting_id: str
    source: str
    external_id: str
    url: str
    retrieved_at: str
    fields: dict[str, Extracted] | None
    error: str | None = None


def retrieve(client: httpx.Client) -> dict:
    run_id = db.new_id("RUN")
    started = db.now()
    with db.connect() as conn:
        conn.execute("INSERT INTO runs (run_id, kind, status, started_at) VALUES (?, 'retrieve', 'running', ?)",
                     (run_id, started))

    fetched, source_report, errors = [], [], []
    for src in SOURCES:
        try:
            resp = client.get(src.listing_path)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            errors.append({"source": src.key, "url": src.listing_path, "error": str(exc)})
            source_report.append({"source": src.key, "listing_url": src.listing_path, "postings": 0, "ok": False})
            continue
        items = src.parse_listing(resp.text, str(resp.url))
        source_report.append({"source": src.key, "listing_url": str(resp.url), "postings": len(items), "ok": True})
        for item in items:
            posting_id = f"{src.key}:{item.external_id}"
            try:
                detail = client.get(item.url)
                detail.raise_for_status()
                fetched.append(Fetched(posting_id, src.key, item.external_id, str(detail.url), db.now(),
                                       parse_detail(detail.text, str(detail.url))))
            except httpx.HTTPError as exc:
                fetched.append(Fetched(posting_id, src.key, item.external_id, item.url, db.now(), None, str(exc)))
                errors.append({"source": src.key, "posting_id": posting_id, "url": item.url, "error": str(exc)})

    with db.connect() as conn:
        for f in fetched:
            _store_posting(conn, run_id, f)
        groups = _dedupe(conn, run_id, [f for f in fetched if f.fields])
        summary = {
            "run_id": run_id,
            "started_at": started,
            "sources": source_report,
            "postings_read": len(fetched),
            "unique_jobs": len(groups),
            "duplicates": [
                {"job_id": g["job_id"], "kept": g["postings"][0], "merged": g["postings"][1:], "reason": g["reason"]}
                for g in groups if len(g["postings"]) > 1
            ],
            "errors": errors,
        }
        conn.execute("UPDATE runs SET status='completed', finished_at=?, summary=? WHERE run_id=?",
                     (db.now(), json.dumps(summary), run_id))
        db.log_event(conn, "run", run_id, "retrieve.completed",
                     {k: summary[k] for k in ("postings_read", "unique_jobs")} | {"errors": len(errors)}, run_id)
    return summary


def _store_posting(conn, run_id: str, f: Fetched) -> None:
    conn.execute(
        """INSERT INTO postings (posting_id, source, external_id, url, first_seen_at, retrieved_at, run_id,
                                 fetch_status, fetch_error)
           VALUES (?,?,?,?,?,?,?,?,?)
           ON CONFLICT(posting_id) DO UPDATE SET url=excluded.url, retrieved_at=excluded.retrieved_at,
               run_id=excluded.run_id, fetch_status=excluded.fetch_status, fetch_error=excluded.fetch_error""",
        (f.posting_id, f.source, f.external_id, f.url, f.retrieved_at, f.retrieved_at, run_id,
         "ok" if f.fields else "error", f.error),
    )
    for e in (f.fields or {}).values():
        conn.execute(
            """INSERT OR REPLACE INTO posting_fields
               (posting_id, field, value, status, method, source_url, retrieved_at, run_id, note)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (f.posting_id, e.field, json.dumps(e.value), e.status, e.method, e.source_url, f.retrieved_at,
             run_id, e.note),
        )
    db.log_event(conn, "posting", f.posting_id, "retrieved" if f.fields else "retrieve.failed",
                 {"url": f.url, "error": f.error} if f.error else {"url": f.url}, run_id)


def _dedupe(conn, run_id: str, fetched: list[Fetched]) -> list[dict]:
    groups: dict[str, dict] = {}
    for f in fetched:
        parts = {k: f.fields.get(k) for k in ("company", "title", "location")}
        missing = [k for k, p in parts.items() if p is None or p.status != "ok"]
        if missing:
            # Without trustworthy identity fields we never merge; the posting stands alone.
            key, normalised, steps = f"posting|{f.posting_id}", {}, []
            note = f"not compared for duplicates: {', '.join(missing)} {'is' if len(missing) == 1 else 'are'} missing or conflicting"
        else:
            key, normalised, steps = canonical(*(parts[k].value for k in ("company", "title", "location")))
            note = None
        g = groups.setdefault(key, {"key": key, "job_id": job_id_for(key), "normalised": normalised,
                                    "postings": [], "steps": [], "note": note})
        g["postings"].append(f.posting_id)
        g["steps"].extend(f"{f.posting_id}: {s}" for s in steps)

    for g in groups.values():
        primary = g["postings"][0]
        if len(g["postings"]) > 1:
            g["reason"] = (f"{len(g['postings'])} postings share company={g['normalised']['company']!r}, "
                           f"title={g['normalised']['title']!r}, city={g['normalised']['city']!r}"
                           + (f" after normalising ({'; '.join(g['steps'])})" if g["steps"] else ""))
        else:
            g["reason"] = g["note"] or "no other posting has the same normalised company, title and city"
        conn.execute(
            """INSERT INTO jobs (job_id, canonical_key, normalised, primary_posting_id, created_at, updated_at)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(job_id) DO UPDATE SET updated_at=excluded.updated_at""",
            (g["job_id"], g["key"], json.dumps(g["normalised"]), primary, db.now(), db.now()),
        )
        for pid in g["postings"]:
            conn.execute(
                "INSERT OR REPLACE INTO dedupe_links (posting_id, job_id, role, reason, run_id) VALUES (?,?,?,?,?)",
                (pid, g["job_id"], "primary" if pid == primary else "duplicate", g["reason"], run_id),
            )
        if len(g["postings"]) > 1:
            db.log_event(conn, "job", g["job_id"], "deduped", {"postings": g["postings"], "reason": g["reason"]}, run_id)
    return list(groups.values())
