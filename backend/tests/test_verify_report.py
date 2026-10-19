import json

import httpx
import pytest
from fastapi.testclient import TestClient

from runner import approvals, db, executor, matcher, profile, report, verifier
from runner.errors import Conflict
from runner.main import app, get_board_client

EMAIL = "ananya.rao.demo@example.com"


def _job(posting_id: str) -> str:
    with db.connect() as conn:
        return conn.execute("SELECT job_id FROM dedupe_links WHERE posting_id = ?", (posting_id,)).fetchone()[0]


def _submit(pid: str, posting: str, client) -> dict:
    ap = approvals.prepare(pid, _job(posting))
    approvals.approve(ap["approval_id"], ap["payload_hash"])
    return executor.execute(ap["approval_id"], client)


class LostReply:
    """The board records the POST but the reply never arrives (TC4)."""

    def __init__(self, board):
        self.board = board

    def post(self, url, data=None, timeout=None):
        self.board.post(url, data=data)
        raise httpx.ReadTimeout("simulated")

    def get(self, url, params=None, timeout=None):
        return self.board.get(url, params=params)


class NoInbox:
    def __init__(self, board):
        self.board = board

    def get(self, url, params=None, timeout=None):
        if url.endswith("/api/inbox"):
            return httpx.Response(200, json={"messages": []}, request=httpx.Request("GET", url))
        return self.board.get(url, params=params)


@pytest.fixture()
def pid(demo_profile):
    matcher.run(demo_profile["profile_id"])
    return demo_profile["profile_id"]


def test_tc1_two_submissions_verified_with_distinct_receipts(pid, board):
    actions = [_submit(pid, p, board) for p in ("board-a:a-101", "board-b:b-201")]
    results = [verifier.verify(a["action_id"], board) for a in actions]
    assert [r["state"] for r in results] == ["verified", "verified"]
    assert results[0]["receipt_id"] != results[1]["receipt_id"]
    for r in results:
        assert r["method"] == "receipt_api+inbox+screen"
        assert r["evidence"]["receipt_api"]["mismatches"] == []
        assert r["evidence"]["inbox"]["subject"].startswith("Application received")


def test_tc4_reconciled_application_is_verified_from_board_not_screen(pid, board):
    action = _submit(pid, "board-a:a-106", LostReply(board))
    assert action["outcome"] == "reconciled_from_history"
    result = verifier.verify(action["action_id"], board)
    assert result["state"] == "verified" and result["method"] == "receipt_api+inbox"
    assert result["evidence"]["claimed_from"] == "history"


def test_receipt_for_another_job_fails_verification(pid, board):
    a = _submit(pid, "board-a:a-101", board)
    b = _submit(pid, "board-b:b-201", board)
    other_receipt = verifier.verify(b["action_id"], board)["receipt_id"]
    detail = executor.get_action(a["action_id"])["detail"]
    detail["log"][-1]["observed"]["receipt_id"] = other_receipt  # executor saw the wrong receipt somehow
    with db.connect() as conn:
        conn.execute("UPDATE actions SET detail = ? WHERE action_id = ?", (json.dumps(detail), a["action_id"]))
    result = verifier.verify(a["action_id"], board)
    assert result["state"] == "failed" and "job" in result["evidence"]["receipt_api"]["mismatches"]


def test_missing_confirmation_stays_pending_and_visible(pid, board):
    action = _submit(pid, "board-a:a-106", LostReply(board))  # no confirmation screen either
    result = verifier.verify(action["action_id"], NoInbox(board), attempts=2)
    assert result["state"] == "pending" and "no confirmation email" in result["reason"]
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM verifications WHERE action_id = ?",
                            (action["action_id"],)).fetchone()[0] == 2
    row = next(r for r in report.report(pid)["rows"] if r["job_id"] == _job("board-a:a-106"))
    assert row["bucket"] == "attention" and row["status"] == "Submitted, not verified (pending)"


def test_only_submitted_actions_are_verified(pid, board):
    otp = _submit(pid, "board-b:b-203", board)
    with pytest.raises(Conflict):
        verifier.verify(otp["action_id"], board)


def test_report_buckets_and_traceability(pid, board):
    _submit(pid, "board-a:a-101", board)
    verifier.verify_pending(pid, board)
    approvals.prepare(pid, _job("board-a:a-103"))           # blocked on the work-authorisation question
    _submit(pid, "board-b:b-203", board)                     # waiting for the student's OTP
    approvals.prepare(pid, _job("board-b:b-206"))           # pending approval
    rep = report.report(pid)

    assert rep["counts"] == {"applied": 1, "awaiting": 7, "attention": 0, "skipped": 5}
    by_job = {r["job_id"]: r for r in rep["rows"]}
    applied = by_job[_job("board-a:a-101")]
    assert applied["status"] == "Applied" and applied["receipt_id"].startswith("RCPT-A-")
    assert applied["sources"] == ["board-a:a-101", "board-b:b-204"]
    assert by_job[_job("board-a:a-103")]["status"] == "Waiting for your answer"
    assert "Singapore" in by_job[_job("board-a:a-103")]["reason"]
    assert by_job[_job("board-b:b-203")]["status"] == "Waiting for you: enter the OTP"
    assert by_job[_job("board-b:b-206")]["status"] == "Awaiting your approval"
    assert by_job[_job("board-a:a-108")]["status"] == "Waiting for your answer"
    assert "₹8,000" in by_job[_job("board-a:a-105")]["reason"]
    assert all(r["decision_id"] and r["trace"] for r in rep["rows"])

    t = report.trace(pid, applied["job_id"])
    assert [p["posting_id"] for p in t["job"]["postings"]] == ["board-a:a-101", "board-b:b-204"]
    assert t["job"]["fields"]["stipend_monthly"]["source_url"].endswith("/board-a/jobs/a-101")
    assert t["decisions"][-1]["outcome"] == "matched"
    assert t["drafts"][0]["firewall"]["final"]["passed"]
    assert t["approvals"][0]["payload_hash"] == t["action"]["payload_hash"]
    assert t["verifications"][-1]["receipt_id"] == applied["receipt_id"]
    kinds = [e["kind"] for e in t["timeline"]]
    for k in ("retrieved", "deduped", "decision.matched", "drafted", "approval.pending", "approval.approved",
              "action.claimed", "action.submitted", "verification.verified"):
        assert k in kinds, k

    # Another student and a fresh retrieval must not leak into this profile's trace.
    other = profile.confirm(profile.create_demo_draft()["profile_id"], dict(profile.DEMO_PREFERENCES))
    from runner import ingest
    ingest.retrieve(board)
    matcher.run(other["profile_id"])
    again = report.trace(pid, applied["job_id"])["timeline"]
    assert [e["kind"] for e in again].count("decision.matched") == 1
    assert [e["kind"] for e in again].count("retrieved") == 2 and [e["kind"] for e in again].count("deduped") == 1


def test_api_verify_report_trace(board, runner_db):
    app.dependency_overrides[get_board_client] = lambda: board
    try:
        with TestClient(app) as api:
            api.post("/api/retrieve")
            pid = api.post("/api/profiles/demo").json()["profile_id"]
            api.post(f"/api/profiles/{pid}/confirm", json=profile.DEMO_PREFERENCES)
            api.post("/api/match", json={"profile_id": pid})
            ap = api.post("/api/approvals", json={"profile_id": pid, "job_id": _job("board-a:a-101")}).json()
            api.post(f"/api/approvals/{ap['approval_id']}/approve", json={"payload_hash": ap["payload_hash"]})
            action = api.post(f"/api/approvals/{ap['approval_id']}/execute").json()
            verified = api.post("/api/verify", json={"profile_id": pid}).json()["verifications"]
            rep = api.get("/api/report", params={"profile_id": pid}).json()
            trace = api.get(rep["rows"][0]["trace"]).json()
            missing = api.get("/api/trace/JOB-NOPE", params={"profile_id": pid})
    finally:
        app.dependency_overrides.clear()
    assert verified[0]["state"] == "verified" and verified[0]["action_id"] == action["action_id"]
    assert rep["rows"][0]["bucket"] == "applied"
    assert trace["action"]["action_id"] == action["action_id"]
    assert missing.status_code == 404
