import json
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from runner import approvals, db, executor, matcher, profile
from runner.errors import Conflict
from runner.main import app, get_board_client

EMAIL = "ananya.rao.demo@example.com"


def _job(posting_id: str) -> str:
    with db.connect() as conn:
        return conn.execute("SELECT job_id FROM dedupe_links WHERE posting_id = ?", (posting_id,)).fetchone()[0]


def _board_count(board, external_id: str) -> int:
    return len(board.get("/api/applications", params={"email": EMAIL, "job_id": external_id}).json()["applications"])


def _approved(pid: str, posting: str) -> dict:
    ap = approvals.prepare(pid, _job(posting))
    return approvals.approve(ap["approval_id"], ap["payload_hash"])


def _events(action_id: str) -> list[str]:
    with db.connect() as conn:
        return [r["kind"] for r in conn.execute("SELECT kind FROM events WHERE entity = 'action' AND entity_id = ? "
                                                "ORDER BY event_id", (action_id,))]


class FlakyClient:
    """Wraps the in-process board to simulate a lost response or an unreachable history API."""

    def __init__(self, board, deliver_first=True, history_ok=True, on_post=None):
        self.board, self.deliver_first, self.history_ok, self.on_post = board, deliver_first, history_ok, on_post
        self.posts, self.timeouts_left = 0, 1

    def post(self, url, data=None, timeout=None):
        self.posts += 1
        if self.on_post:
            self.on_post()
        if self.timeouts_left:
            self.timeouts_left -= 1
            if self.deliver_first:
                self.board.post(url, data=data)  # the board records it, but we never see the reply
            raise httpx.ReadTimeout("simulated: confirmation page did not arrive in time")
        return self.board.post(url, data=data)

    def get(self, url, params=None, timeout=None):
        if not self.history_ok:
            raise httpx.ConnectError("simulated: history API unreachable")
        return self.board.get(url, params=params)


@pytest.fixture()
def pid(demo_profile):
    matcher.run(demo_profile["profile_id"])
    return demo_profile["profile_id"]


def test_prepare_shows_exact_payload_destination_and_sources(pid):
    ap = approvals.prepare(pid, _job("board-a:a-101"))
    assert ap["status"] == "pending"
    assert ap["destination"] == "http://board.test/board-a/jobs/a-101/apply" and ap["method"] == "post"
    assert set(ap["payload"]) == {"full_name", "email", "phone", "cv_url", "cover_note"}
    assert ap["field_sources"]["email"]["source"] == "profile v2.email"
    assert ap["field_sources"]["cover_note"]["source"].startswith("draft DRF-")
    assert ap["payload_hash"] == approvals.payload_hash(ap["destination"], ap["method"], ap["payload"])
    assert approvals.prepare(pid, _job("board-a:a-101"))["approval_id"] == ap["approval_id"]  # idempotent


def test_nothing_is_sent_without_matching_approval(pid, board):
    ap = approvals.prepare(pid, _job("board-a:a-101"))
    with pytest.raises(Conflict):
        executor.execute(ap["approval_id"], board)  # still pending
    with pytest.raises(Conflict):
        approvals.approve(ap["approval_id"], "0" * 64)  # approving content the student did not see
    approvals.approve(ap["approval_id"], ap["payload_hash"])

    with db.connect() as conn:  # someone changes the stored note after approval
        tampered = {**ap["payload"], "cover_note": ap["payload"]["cover_note"] + " I also know Kubernetes."}
        conn.execute("UPDATE approvals SET payload = ? WHERE approval_id = ?", (json.dumps(tampered), ap["approval_id"]))
    with pytest.raises(Conflict, match="changed after it was approved"):
        executor.execute(ap["approval_id"], board)
    assert approvals.get(ap["approval_id"])["status"] == "expired"
    assert _board_count(board, "a-101") == 0


def test_tc3_unknown_required_field_blocks_until_student_answers(pid, board):
    ap = approvals.prepare(pid, _job("board-a:a-103"))
    assert ap["status"] == "blocked" and "work_auth_sg" not in ap["payload"]
    [q] = [q for q in matcher.list_questions(pid, "open") if q["question_key"].startswith("form:")]
    assert q["question_key"] == "form:work_auth_sg" and "Singapore" in q["label"] and q["options"] == ["Yes", "No"]
    assert ap["blocked_on"] == [q["question_id"]]
    with pytest.raises(Conflict):
        approvals.approve(ap["approval_id"], ap["payload_hash"])
    with pytest.raises(Conflict):
        executor.execute(ap["approval_id"], board)
    assert _board_count(board, "a-103") == 0

    matcher.answer_question(q["question_id"], "No")
    [rebuilt] = approvals.rebuild_blocked(pid)
    assert rebuilt["status"] == "pending" and rebuilt["payload"]["work_auth_sg"] == "No"
    assert rebuilt["field_sources"]["work_auth_sg"]["source"] == f"student answer {q['question_id']}"
    assert approvals.get(ap["approval_id"])["status"] == "expired"


def test_tc1_two_approved_roles_two_submissions(pid, board):
    results = [executor.execute(_approved(pid, p)["approval_id"], board) for p in ("board-a:a-101", "board-b:b-201")]
    assert [r["outcome"] for r in results] == ["submitted", "submitted"]
    observed = [r["detail"]["log"][-1]["observed"] for r in results]
    assert observed[0]["receipt_id"] != observed[1]["receipt_id"]
    assert all(re.fullmatch(r"RCPT-[AB]-[0-9A-F]{8}", o["receipt_id"]) for o in observed)
    assert results[0]["board_application_id"] != results[1]["board_application_id"]


def test_retries_and_second_approvals_never_resubmit(pid, board):
    first = executor.execute(_approved(pid, "board-a:a-101")["approval_id"], board)
    again = executor.execute(first["approval_id"], board)
    assert again["outcome"] == "already_done" and again["attempts"] == 1

    other = approvals.prepare(pid, _job("board-a:a-101"), cover_note="Dear Nimbus Labs hiring team, " + "word " * 30)
    approvals.approve(other["approval_id"], other["payload_hash"])
    third = executor.execute(other["approval_id"], board)
    assert third["outcome"] == "already_done" and third["action_id"] == first["action_id"]
    assert _board_count(board, "a-101") == 1
    assert _events(first["action_id"]).count("action.resubmit_refused") == 2


def test_tc4_timeout_checks_history_and_does_not_resubmit(pid, board):
    client = FlakyClient(board, deliver_first=True)
    result = executor.execute(_approved(pid, "board-a:a-106")["approval_id"], client)
    assert result["outcome"] == "reconciled_from_history" and result["state"] == "submitted"
    assert client.posts == 1 and _board_count(board, "a-106") == 1
    events = _events(result["action_id"])
    assert events[:5] == ["action.claimed", "action.submitting", "action.timeout", "history.checked",
                          "action.reconciled"]


def test_tc4_retries_only_when_history_proves_absence(pid, board):
    client = FlakyClient(board, deliver_first=False)
    result = executor.execute(_approved(pid, "board-a:a-106")["approval_id"], client)
    assert result["outcome"] == "submitted" and client.posts == 2 and _board_count(board, "a-106") == 1
    log = result["detail"]["log"]
    assert [e["event"] for e in log][:4] == ["action.submitting", "action.timeout", "history.checked",
                                              "action.submitting"]
    assert log[2]["result"] == "absent"


def test_tc4_history_unavailable_means_no_blind_retry(pid, board):
    client = FlakyClient(board, deliver_first=True, history_ok=False)
    result = executor.execute(_approved(pid, "board-a:a-106")["approval_id"], client)
    assert result["outcome"] == "unknown" and client.posts == 1
    recovered = executor.reconcile(result["action_id"], board)
    assert recovered["outcome"] == "submitted" and _board_count(board, "a-106") == 1


def test_double_click_during_submission_is_refused(pid, board):
    ap = _approved(pid, "board-a:a-101")
    inner = {}
    client = FlakyClient(board, on_post=lambda: inner.setdefault("r", executor.execute(ap["approval_id"], board)))
    client.timeouts_left = 0
    result = executor.execute(ap["approval_id"], client)
    assert inner["r"]["outcome"] == "in_progress" and result["outcome"] == "submitted"
    assert _board_count(board, "a-101") == 1


def test_otp_step_waits_for_the_student(pid, board):
    result = executor.execute(_approved(pid, "board-b:b-203")["approval_id"], board)
    assert result["outcome"] == "action_required" and "never reads or bypasses" in result["message"]
    assert executor.reconcile(result["action_id"], board)["outcome"] == "action_required"

    # The student opens their mailbox and enters the code on the board themselves.
    code = re.search(r"code is (\d{6})", board.get("/mail", params={"email": EMAIL}).text).group(1)
    board.post(f"/verify/{result['board_application_id']}", data={"otp": code})
    assert executor.reconcile(result["action_id"], board)["outcome"] == "submitted"


def test_weekly_cap_and_profile_change(pid, board):
    profile.confirm(pid, {**profile.DEMO_PREFERENCES, "weekly_cap": 1})
    _approved(pid, "board-a:a-101")
    second = approvals.prepare(pid, _job("board-b:b-201"))
    with pytest.raises(Conflict, match="Weekly cap of 1"):
        approvals.approve(second["approval_id"], second["payload_hash"])

    stale = approvals.prepare(pid, _job("board-b:b-206"))
    profile.confirm(pid, {**profile.DEMO_PREFERENCES, "weekly_cap": 5})
    with pytest.raises(Conflict, match="profile changed"):
        approvals.approve(stale["approval_id"], stale["payload_hash"])


def test_api_approval_flow(board, runner_db):
    app.dependency_overrides[get_board_client] = lambda: board
    try:
        with TestClient(app) as api:
            api.post("/api/retrieve")
            pid = api.post("/api/profiles/demo").json()["profile_id"]
            api.post(f"/api/profiles/{pid}/confirm", json=profile.DEMO_PREFERENCES)
            api.post("/api/match", json={"profile_id": pid})
            blocked = api.post("/api/approvals", json={"profile_id": pid, "job_id": _job("board-a:a-103")}).json()
            [q] = [q for q in api.get("/api/questions", params={"profile_id": pid, "status": "open"}).json()["questions"]
                   if q["question_key"].startswith("form:")]
            answered = api.post(f"/api/questions/{q['question_id']}/answer", json={"answer": "Yes"}).json()
            ap = answered["approvals"][0]
            early = api.post(f"/api/approvals/{ap['approval_id']}/execute")
            api.post(f"/api/approvals/{ap['approval_id']}/approve", json={"payload_hash": ap["payload_hash"]})
            done = api.post(f"/api/approvals/{ap['approval_id']}/execute").json()
            action = api.get(f"/api/actions/{done['action_id']}").json()
    finally:
        app.dependency_overrides.clear()
    assert blocked["status"] == "blocked" and ap["payload"]["work_auth_sg"] == "Yes"
    assert early.status_code == 409
    assert done["outcome"] == "submitted" and action["state"] == "submitted"
