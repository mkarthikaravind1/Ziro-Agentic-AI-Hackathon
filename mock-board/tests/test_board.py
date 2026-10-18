import re

import pytest
from fastapi.testclient import TestClient

from app import data
from app.main import app

EMAIL = "aarav.test@example.com"
BASE_FORM = {"full_name": "Aarav Test", "email": EMAIL, "cv_url": "https://example.com/cv.pdf", "cover_note": "Hi"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MOCK_BOARD_DB", str(tmp_path / "board.db"))
    monkeypatch.setenv("SLOW_SUBMIT_SECONDS", "0")
    monkeypatch.delenv("MOCK_BOARD_ADMIN_TOKEN", raising=False)
    with TestClient(app) as c:
        yield c


def receipt_of(html: str) -> str:
    return re.search(r'data-receipt-id="(RCPT-[A-Z]-[0-9A-F]{8})"', html).group(1)


def test_boards_list_all_postings(client):
    a, b = client.get("/board-a").text, client.get("/board-b").text
    assert a.count('class="job-card"') == 8
    assert b.count('class="posting"') == 6


def test_detail_has_jsonld_and_form(client):
    html = client.get("/board-a/jobs/a-101").text
    assert '"@type": "JobPosting"' in html
    assert 'action="/board-a/jobs/a-101/apply"' in html


def test_tc1_two_applications_get_distinct_receipts(client):
    r1 = client.post("/board-a/jobs/a-101/apply", data=BASE_FORM)
    r2 = client.post("/board-b/postings/b-201/submit", data=BASE_FORM)
    assert r1.status_code == r2.status_code == 200
    rc1, rc2 = receipt_of(r1.text), receipt_of(r2.text)
    assert rc1 != rc2
    assert client.get(f"/api/receipts/{rc1}").json()["job_id"] == "a-101"
    inbox = client.get("/api/inbox", params={"email": EMAIL}).json()["messages"]
    assert {m["receipt_id"] for m in inbox} == {rc1, rc2}


def test_tc2_same_role_cross_posted(client):
    a, b = data.get_job("a", "a-101"), data.get_job("b", "b-204")
    assert a["title"] == b["title"] and a["skills"] == b["skills"]
    assert a["company"] != b["company"] and a["location"] != b["location"]


def test_tc3_work_auth_question_required(client):
    r = client.post("/board-a/jobs/a-103/apply", data=BASE_FORM)
    assert r.status_code == 422 and 'data-field="work_auth_sg"' in r.text
    assert client.get("/api/applications", params={"email": EMAIL}).json()["applications"] == []
    r = client.post("/board-a/jobs/a-103/apply", data={**BASE_FORM, "work_auth_sg": "Maybe"})
    assert r.status_code == 422
    r = client.post("/board-a/jobs/a-103/apply", data={**BASE_FORM, "work_auth_sg": "Yes"})
    assert r.status_code == 200
    hist = client.get("/api/applications", params={"email": EMAIL, "job_id": "a-103"}).json()["applications"]
    assert hist[0]["answers"] == {"work_auth_sg": "Yes"}


def test_tc4_slow_job_is_recorded_in_history(client):
    r = client.post("/board-a/jobs/a-106/apply", data=BASE_FORM)
    assert r.status_code == 200
    hist = client.get("/api/applications", params={"email": EMAIL, "job_id": "a-106"}).json()["applications"]
    assert len(hist) == 1 and hist[0]["status"] == "received" and hist[0]["receipt_id"]


def test_otp_job_needs_student_code(client):
    r = client.post("/board-b/postings/b-203/submit", data=BASE_FORM)
    assert r.status_code == 202 and 'data-status="pending_verification"' in r.text
    app_id = re.search(r'data-application-id="(APP-[0-9A-F]+)"', r.text).group(1)

    api_inbox = client.get("/api/inbox", params={"email": EMAIL}).json()["messages"]
    assert "[hidden" in api_inbox[0]["body"]
    assert client.post(f"/verify/{app_id}", data={"otp": "000000x"}).status_code == 400

    code = re.search(r"code is (\d{6})", client.get("/mail", params={"email": EMAIL}).text).group(1)
    r = client.post(f"/verify/{app_id}", data={"otp": code})
    assert r.status_code == 200 and receipt_of(r.text).startswith("RCPT-B-")


def test_closed_posting_rejects(client):
    assert client.post("/board-b/postings/b-205/submit", data=BASE_FORM).status_code == 410


def test_missing_core_fields_not_recorded(client):
    r = client.post("/board-a/jobs/a-101/apply", data={"email": EMAIL})
    assert r.status_code == 422
    assert client.get("/api/applications", params={"email": EMAIL}).json()["applications"] == []


def test_reset(client, monkeypatch):
    client.post("/board-a/jobs/a-101/apply", data=BASE_FORM)
    monkeypatch.setenv("MOCK_BOARD_ADMIN_TOKEN", "t")
    assert client.post("/api/admin/reset").status_code == 403
    assert client.post("/api/admin/reset", headers={"X-Admin-Token": "t"}).status_code == 200
    assert client.get("/api/applications", params={"email": EMAIL}).json()["applications"] == []
