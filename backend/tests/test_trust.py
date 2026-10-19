import httpx
from fastapi.testclient import TestClient

from runner import trust
from runner.main import app, get_board_client


class SlowA106:
    """In-process board where a-106's confirmation page never arrives in time (like the real 30 s delay)."""

    def __init__(self, board):
        self.board, self.base_url = board, board.base_url

    def post(self, url, data=None, timeout=None):
        resp = self.board.post(url, data=data)
        if url.endswith("/a-106/apply"):
            raise httpx.ReadTimeout("simulated: confirmation page took longer than the submit timeout")
        return resp

    def get(self, url, params=None, timeout=None):
        return self.board.get(url, params=params)


def test_all_four_official_cases_pass(board, runner_db):
    batch = trust.run(SlowA106(board))
    by_tc = {r["tc"]: r for r in batch["results"]}
    failed = {tc: [c for c in r["checks"] if not c["passed"]] for tc, r in by_tc.items() if not r["passed"]}
    assert batch["passed"], failed
    assert set(by_tc) == {"TC1", "TC2", "TC3", "TC4"}

    receipts = [a["receipt_id"] for a in by_tc["TC1"]["evidence"]["applications"]]
    assert len(set(receipts)) == 2
    assert by_tc["TC2"]["evidence"]["board_applications_for_role"] == 1
    assert by_tc["TC3"]["evidence"]["answer_source"].startswith("student answer Q-")
    seq = by_tc["TC4"]["evidence"]["event_sequence"]
    assert seq.index("history.checked") == seq.index("action.timeout") + 1
    assert all(r["trace_job_id"] and r["profile_id"] for r in batch["results"])


def test_runs_are_isolated_from_each_other(board, runner_db):
    a = trust.run(SlowA106(board), ["TC1"])
    b = trust.run(SlowA106(board), ["TC1"])
    assert a["passed"] and b["passed"]
    assert a["results"][0]["profile_id"] != b["results"][0]["profile_id"]


def test_failure_is_reported_not_hidden(board, runner_db):
    batch = trust.run(board, ["TC4"])  # no simulated delay: the timeout never happens
    [r] = batch["results"]
    assert not r["passed"] and not batch["passed"]
    assert any(c["check"] == "the submit timed out" and not c["passed"] for c in r["checks"])


def test_api_and_markdown(board, runner_db):
    app.dependency_overrides[get_board_client] = lambda: SlowA106(board)
    try:
        with TestClient(app) as api:
            bad = api.post("/api/trust/run", json={"tests": ["TC9"]})
            run = api.post("/api/trust/run", json={"tests": ["TC3"]}).json()
            latest = api.get("/api/trust").json()
            md = api.get("/api/trust/summary.md").text
    finally:
        app.dependency_overrides.clear()
    assert bad.status_code == 422
    assert run["passed"]
    assert [t["tc"] for t in latest["tests"]] == ["TC1", "TC2", "TC3", "TC4"]
    assert latest["tests"][2]["result"]["passed"] and latest["tests"][0]["result"] is None
    assert md.startswith("| Test | Input | Expected | Actual | Evidence | Result |") and "✅ Pass" in md
