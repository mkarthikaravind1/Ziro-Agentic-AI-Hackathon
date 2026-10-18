import json

from fastapi.testclient import TestClient

from runner import db, ingest, jobs
from runner.dedupe import canonical
from runner.main import app, get_board_client
from runner.sources import parse_detail


def _job_of(posting_id: str) -> str:
    with db.connect() as conn:
        return conn.execute("SELECT job_id FROM dedupe_links WHERE posting_id = ?", (posting_id,)).fetchone()[0]


def test_tc2_cross_posted_role_becomes_one_job(board, runner_db):
    summary = ingest.retrieve(board)

    assert summary["postings_read"] == 14
    assert summary["unique_jobs"] == 13
    assert summary["errors"] == []
    assert _job_of("board-a:a-101") == _job_of("board-b:b-204")

    [dup] = summary["duplicates"]
    assert dup["kept"] == "board-a:a-101" and dup["merged"] == ["board-b:b-204"]
    assert "'Nimbus Labs Pvt. Ltd.' -> 'nimbus labs'" in dup["reason"]
    assert "'Bangalore' -> 'bengaluru'" in dup["reason"]

    job = jobs.get_job(dup["job_id"])
    assert [p["role"] for p in job["postings"]] == ["primary", "duplicate"]


def test_every_extracted_value_has_provenance(board, runner_db):
    ingest.retrieve(board)
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM posting_fields").fetchall()
    assert len(rows) == 14 * 14
    for r in rows:
        assert r["source_url"].startswith("http://board.test/board-")
        assert r["retrieved_at"] and r["run_id"]
        assert r["status"] in ("ok", "missing", "conflict")

    fields = jobs.get_job(_job_of("board-a:a-101"))["fields"]
    assert fields["stipend_monthly"]["value"] == 25000
    assert fields["stipend_monthly"]["method"] == "jsonld+html"
    assert fields["company"]["source_url"] == "http://board.test/board-a/jobs/a-101"


def test_screening_question_is_captured_from_form(board, runner_db):
    ingest.retrieve(board)
    form = jobs.get_job(_job_of("board-a:a-103"))["fields"]["application_form"]["value"]
    assert form["action"] == "http://board.test/board-a/jobs/a-103/apply"
    q = next(f for f in form["fields"] if f["name"] == "work_auth_sg")
    assert q["required"] and q["options"] == ["Yes", "No"] and "Singapore" in q["label"]


def test_closed_posting_is_marked_not_open(board, runner_db):
    ingest.retrieve(board)
    fields = jobs.get_job(_job_of("board-b:b-205"))["fields"]
    assert fields["is_open"]["value"] is False
    assert fields["application_form"]["value"] is None


def test_rerun_keeps_stable_ids(board, runner_db):
    first = {j["job_id"] for j in (ingest.retrieve(board), jobs.list_jobs())[1]}
    second = {j["job_id"] for j in (ingest.retrieve(board), jobs.list_jobs())[1]}
    assert first == second and len(second) == 13


def test_jsonld_and_page_disagreeing_is_a_conflict(board):
    page = board.get("/board-a/jobs/a-102").text.replace('data-amount="18000"', 'data-amount="9000"')
    stipend = parse_detail(page, "http://board.test/board-a/jobs/a-102")["stipend_monthly"]
    assert stipend.status == "conflict" and "18000" in stipend.note and "9000" in stipend.note


def test_missing_identity_field_is_not_merged(board, runner_db, monkeypatch):
    original = parse_detail

    def drop_company(html, url):
        fields = original(html, url)
        if url.endswith("b-204"):
            fields.pop("company")
        return fields

    monkeypatch.setattr(ingest, "parse_detail", drop_company)
    summary = ingest.retrieve(board)
    assert summary["unique_jobs"] == 14 and summary["duplicates"] == []
    job = jobs.get_job(_job_of("board-b:b-204"))
    assert "company is missing or conflicting" in job["postings"][0]["reason"]


def test_dedupe_rules():
    assert canonical("Nimbus Labs Pvt. Ltd.", "Backend Developer Internship", "Bangalore")[0] == \
        canonical("Nimbus Labs", "Backend Developer Intern", "Bengaluru")[0]
    assert canonical("Nimbus Labs", "Backend Developer Intern", "Pune")[0] != \
        canonical("Nimbus Labs", "Backend Developer Intern", "Bengaluru")[0]
    assert canonical("Limited Edition Co", "Designer", "Delhi")[1]["company"] == "limited edition"


def test_api_retrieve_and_jobs(board, runner_db):
    app.dependency_overrides[get_board_client] = lambda: board
    try:
        with TestClient(app) as api:
            summary = api.post("/api/retrieve").json()
            listed = api.get("/api/jobs").json()["jobs"]
            detail = api.get(f"/api/jobs/{summary['duplicates'][0]['job_id']}").json()
            run = api.get(f"/api/runs/{summary['run_id']}").json()
    finally:
        app.dependency_overrides.clear()
    assert len(listed) == 13
    assert len(detail["postings"]) == 2
    assert run["status"] == "completed" and json.dumps(run["summary"]) == json.dumps(summary)
