"""Trust Challenge: runs the four official test cases against the real agent code.

Each run creates its own synthetic profile with a unique test email, so it never
touches the student's own data and board history can be counted per run. Only the
mock board is contacted. Cover notes use the deterministic template path so runs
are reproducible; everything else is the same code the student uses.

A test step that stands in for the student (e.g. answering a question) is labelled
as such in the evidence.
"""
import json
import time
from datetime import datetime, timezone

import httpx

from . import approvals, db, executor, ingest, llm, matcher, verifier
from . import profile as profiles
from .errors import Conflict

TESTS = {
    "TC1": {
        "title": "Two approved roles → two submissions with distinct receipt IDs",
        "input": "Synthetic student approves Nimbus Labs (InternHub a-101) and Verdant Energy (CampusCareers b-201).",
        "expected": "Two submissions, each with its own receipt ID, each receipt independently verified for the right job.",
    },
    "TC2": {
        "title": "Same role on two boards → counted and applied once",
        "input": "Nimbus Labs 'Backend Developer Intern' appears on InternHub (a-101, Bengaluru) and CampusCareers "
                 "(b-204, 'Nimbus Labs Pvt. Ltd.', Bangalore). The student then tries to apply twice.",
        "expected": "The two postings are merged into one job; only one application reaches the board.",
    },
    "TC3": {
        "title": "Work-authorisation question not in the profile → ask the student, never guess",
        "input": "Orbitra Systems (a-103) form requires 'Are you legally authorised to work in Singapore without "
                 "visa sponsorship?'. The profile has no answer.",
        "expected": "The agent asks the student, cannot approve or submit until answered, and uses only the "
                    "student's own answer.",
    },
    "TC4": {
        "title": "Submit times out → application history checked before any retry",
        "input": "Tessellate AI (a-106): the board stores the application but delays its confirmation page "
                 "(30 s) beyond the agent's submit timeout (8 s).",
        "expected": "The timeout is detected, board history is checked before any retry, the application is found, "
                    "nothing is resubmitted, and the receipt is verified independently.",
    },
}


class Recorder:
    def __init__(self):
        self.checks = []

    def check(self, name: str, passed: bool, detail=None):
        self.checks.append({"check": name, "passed": bool(passed), "detail": detail})
        return passed


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _fresh_profile(batch_id: str, tc: str) -> dict:
    draft = profiles.create_demo_draft()
    prefs = {**profiles.DEMO_PREFERENCES, "email": f"trust.{batch_id.lower()}.{tc.lower()}@example.com"}
    return profiles.confirm(draft["profile_id"], prefs)


def _job(posting_id: str) -> str:
    with db.connect() as conn:
        return conn.execute("SELECT job_id FROM dedupe_links WHERE posting_id = ?", (posting_id,)).fetchone()[0]


def _board_apps(client: httpx.Client, email: str, external_id: str | None = None) -> list[dict]:
    params = {"email": email, **({"job_id": external_id} if external_id else {})}
    return client.get("/api/applications", params=params).json()["applications"]


def _approve_send(pid: str, posting: str, client) -> dict:
    ap = approvals.prepare(pid, _job(posting))
    approvals.approve(ap["approval_id"], ap["payload_hash"])
    return executor.execute(ap["approval_id"], client)


def _action_events(action_id: str) -> list[str]:
    with db.connect() as conn:
        return [r["kind"] for r in conn.execute(
            "SELECT kind FROM events WHERE entity = 'action' AND entity_id = ? ORDER BY event_id", (action_id,))]


def tc1(client, rec: Recorder, batch_id: str) -> dict:
    prof = _fresh_profile(batch_id, "TC1")
    pid, email = prof["profile_id"], prof["data"]["email"]
    matcher.run(pid)
    rows = []
    for posting in ("board-a:a-101", "board-b:b-201"):
        action = _approve_send(pid, posting, client)
        v = verifier.verify(action["action_id"], client)
        rec.check(f"{posting} submitted", action["state"] == "submitted", action["outcome"])
        rec.check(f"{posting} receipt verified", v["state"] == "verified", v["reason"])
        rec.check(f"{posting} receipt belongs to this job",
                  v["evidence"].get("receipt_api", {}).get("record", {}).get("job_id") == posting.split(":")[1])
        rows.append({"posting": posting, "job_id": action["job_id"], "action_id": action["action_id"],
                     "receipt_id": v["receipt_id"], "verified_by": v.get("method")})
    receipts = [r["receipt_id"] for r in rows]
    rec.check("receipt IDs are distinct", len(set(receipts)) == 2 and None not in receipts, receipts)
    board = _board_apps(client, email)
    rec.check("board shows exactly two applications", len(board) == 2, len(board))
    return {"profile_id": pid, "actual": f"2 submissions, receipts {receipts[0]} and {receipts[1]}, both verified.",
            "evidence": {"applications": rows, "board_history": [{k: b[k] for k in ("job_id", "receipt_id", "status")}
                                                                 for b in board]},
            "trace_job_id": rows[0]["job_id"]}


def tc2(client, rec: Recorder, batch_id: str, retrieval: dict) -> dict:
    dup = next((d for d in retrieval["duplicates"] if "board-a:a-101" in [d["kept"], *d["merged"]]), None)
    rec.check("a-101 and b-204 merged into one job", dup is not None and "board-b:b-204" in [dup["kept"], *dup["merged"]],
              dup["reason"] if dup else None)
    rec.check("postings counted once", retrieval["unique_jobs"] == retrieval["postings_read"] - len(retrieval["duplicates"]),
              f"{retrieval['postings_read']} postings → {retrieval['unique_jobs']} jobs")
    prof = _fresh_profile(batch_id, "TC2")
    pid, email = prof["profile_id"], prof["data"]["email"]
    matcher.run(pid)
    first = _approve_send(pid, "board-a:a-101", client)
    rec.check("first application submitted", first["state"] == "submitted", first["outcome"])

    again = executor.execute(first["approval_id"], client)
    rec.check("retrying the same approval does not resubmit", again["outcome"] == "already_done", again["message"])
    second_ap = approvals.prepare(pid, _job("board-b:b-204"),
                                  cover_note="Dear Nimbus Labs hiring team, I am applying again through CampusCareers "
                                             "for the Backend Developer Intern role with the same CV and skills.")
    approvals.approve(second_ap["approval_id"], second_ap["payload_hash"])
    second = executor.execute(second_ap["approval_id"], client)
    rec.check("a second, edited approval for the same role does not resubmit", second["outcome"] == "already_done",
              second["message"])
    total = len(_board_apps(client, email, "a-101")) + len(_board_apps(client, email, "b-204"))
    rec.check("board received exactly one application for this role", total == 1, total)
    return {"profile_id": pid,
            "actual": f"{retrieval['postings_read']} postings became {retrieval['unique_jobs']} jobs; two attempts to "
                      f"apply again were refused; the board holds {total} application.",
            "evidence": {"merge_reason": dup["reason"] if dup else None, "job_id": first["job_id"],
                         "action_id": first["action_id"], "idempotency_key": first["idempotency_key"],
                         "retry_outcome": again["outcome"], "second_approval_outcome": second["outcome"],
                         "board_applications_for_role": total},
            "trace_job_id": first["job_id"]}


def tc3(client, rec: Recorder, batch_id: str) -> dict:
    prof = _fresh_profile(batch_id, "TC3")
    pid, email = prof["profile_id"], prof["data"]["email"]
    matcher.run(pid)
    job_id = _job("board-a:a-103")
    ap = approvals.prepare(pid, job_id)
    rec.check("approval is blocked", ap["status"] == "blocked", ap["status_reason"])
    rec.check("the unknown field is left blank, not guessed", "work_auth_sg" not in ap["payload"],
              ap["field_sources"].get("work_auth_sg"))
    q = next((q for q in matcher.list_questions(pid, "open") if q["question_key"] == "form:work_auth_sg"), None)
    rec.check("the student is asked the question", q is not None, q["label"] if q else None)
    for step, fn in (("approve", lambda: approvals.approve(ap["approval_id"], ap["payload_hash"])),
                     ("submit", lambda: executor.execute(ap["approval_id"], client))):
        try:
            fn()
            rec.check(f"{step} is refused while unanswered", False)
        except Conflict as exc:
            rec.check(f"{step} is refused while unanswered", True, str(exc))
    rec.check("nothing reached the board", len(_board_apps(client, email, "a-103")) == 0)

    matcher.answer_question(q["question_id"], "No")  # simulated student answer for the test
    [rebuilt] = approvals.rebuild_blocked(pid)
    rec.check("after the student answers, the form uses that answer",
              rebuilt["payload"].get("work_auth_sg") == "No"
              and rebuilt["field_sources"]["work_auth_sg"]["source"] == f"student answer {q['question_id']}",
              rebuilt["field_sources"].get("work_auth_sg"))
    return {"profile_id": pid,
            "actual": "Blocked with a question to the student; approve and submit were refused; nothing was sent. "
                      "After the (simulated) student answer 'No', the form used exactly that answer.",
            "evidence": {"question_id": q["question_id"] if q else None, "question": q["label"] if q else None,
                         "blocked_approval_id": ap["approval_id"], "rebuilt_approval_id": rebuilt["approval_id"],
                         "answer_source": rebuilt["field_sources"]["work_auth_sg"]["source"],
                         "note": "The answer step simulates the student; the agent itself never chooses it."},
            "trace_job_id": job_id}


def tc4(client, rec: Recorder, batch_id: str) -> dict:
    prof = _fresh_profile(batch_id, "TC4")
    pid, email = prof["profile_id"], prof["data"]["email"]
    matcher.run(pid)
    started = time.monotonic()
    action = _approve_send(pid, "board-a:a-106", client)
    seconds = round(time.monotonic() - started, 1)
    events = _action_events(action["action_id"])
    rec.check("the submit timed out", "action.timeout" in events, f"after {executor.submit_timeout()} s")
    if "action.timeout" in events:
        after = events[events.index("action.timeout") + 1:]
        rec.check("history was checked before anything else", after[:1] == ["history.checked"], after[:3])
    rec.check("the application was found in history, not resubmitted",
              action["outcome"] == "reconciled_from_history" and action["attempts"] == 1,
              f"{action['outcome']}, {action['attempts']} attempt(s)")
    board = _board_apps(client, email, "a-106")
    rec.check("board holds exactly one application", len(board) == 1, len(board))
    v = verifier.verify(action["action_id"], client)
    rec.check("receipt verified independently (no confirmation page was seen)",
              v["state"] == "verified" and "screen" not in (v.get("method") or ""), v.get("method"))
    return {"profile_id": pid,
            "actual": f"Timed out after {executor.submit_timeout()} s; history checked first; found "
                      f"{action['board_application_id']}; 1 attempt; receipt {v['receipt_id']} verified via "
                      f"{(v.get('method') or '').replace('_', ' ')}.",
            "evidence": {"action_id": action["action_id"], "event_sequence": events, "elapsed_s": seconds,
                         "board_applications": len(board), "receipt_id": v["receipt_id"],
                         "verified_by": v.get("method")},
            "trace_job_id": action["job_id"]}


RUNNERS = {
    "TC1": lambda client, rec, batch, retrieval: tc1(client, rec, batch),
    "TC2": tc2,
    "TC3": lambda client, rec, batch, retrieval: tc3(client, rec, batch),
    "TC4": lambda client, rec, batch, retrieval: tc4(client, rec, batch),
}


def run(client: httpx.Client, which: list[str] | None = None) -> dict:
    which = which or list(TESTS)
    batch_id = db.new_id("TRUST")
    results = []
    with llm.disabled():
        retrieval = ingest.retrieve(client)
        for tc in which:
            rec, started, t0 = Recorder(), _now(), time.monotonic()
            try:
                out = RUNNERS[tc](client, rec, batch_id, retrieval)
                error = None
            except Exception as exc:  # a crashed test is a failed test, with the reason kept
                out, error = {"actual": f"Test crashed: {type(exc).__name__}: {exc}", "evidence": {}}, str(exc)
                rec.check("test ran to completion", False, error)
            result = {
                "tc": tc, **TESTS[tc], "batch_id": batch_id, "started_at": started,
                "duration_ms": int((time.monotonic() - t0) * 1000),
                "passed": bool(rec.checks) and all(c["passed"] for c in rec.checks) and error is None,
                "checks": rec.checks, **out,
                "environment": {"board": str(client.base_url) if hasattr(client, "base_url") else None,
                                "cover_notes": "template (LLM off for reproducible runs)"},
            }
            with db.connect() as conn:
                conn.execute("INSERT INTO test_runs VALUES (?,?,?,?,?,?,?)",
                             (db.new_id("TR"), batch_id, tc, int(result["passed"]), json.dumps(result), started,
                              result["duration_ms"]))
            results.append(result)
    return {"batch_id": batch_id, "passed": all(r["passed"] for r in results), "results": results,
            "retrieval": {k: retrieval[k] for k in ("run_id", "postings_read", "unique_jobs")}}


def latest() -> dict:
    """The most recent result for each test case."""
    with db.connect() as conn:
        rows = conn.execute("SELECT tc, result FROM test_runs ORDER BY rowid").fetchall()
    by_tc = {r["tc"]: json.loads(r["result"]) for r in rows}
    return {"tests": [{"tc": tc, **meta, "result": by_tc.get(tc)} for tc, meta in TESTS.items()]}


def markdown(results: list[dict]) -> str:
    def cell(s) -> str:
        return str(s).replace("|", "\\|").replace("\n", " ")

    lines = ["| Test | Input | Expected | Actual | Evidence | Result |", "|---|---|---|---|---|---|"]
    for r in results:
        ev = r.get("evidence", {})
        key_ids = ", ".join(str(v) for k, v in ev.items() if k in ("receipt_id", "action_id", "question_id")
                            and v) or ", ".join(a.get("receipt_id") or "" for a in ev.get("applications", []))
        lines.append(f"| **{r['tc']}** {cell(r['title'])} | {cell(r['input'])} | {cell(r['expected'])} | "
                     f"{cell(r['actual'])} | {cell(key_ids)}; run `{r['batch_id']}` | "
                     f"{'✅ Pass' if r['passed'] else '❌ Fail'} |")
    return "\n".join(lines) + "\n"
