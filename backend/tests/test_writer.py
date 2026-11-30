import pytest
from fastapi.testclient import TestClient

from runner import db, matcher, profile, writer
from runner.errors import Conflict
from runner.main import app, get_board_client


def _job(posting_id: str) -> str:
    with db.connect() as conn:
        return conn.execute("SELECT job_id FROM dedupe_links WHERE posting_id = ?", (posting_id,)).fetchone()[0]


LLM_NOTE = (
    "Dear Nimbus Labs hiring team,\n\n"
    "I am applying for the Backend Developer Intern role. I built a campus canteen ordering REST API with Python, "
    "FastAPI and SQL that handles more than 300 orders a day, and I containerised it with Docker. "
    "I also deployed services on Kubernetes clusters in production. "
    "I use Git every day and I enjoy writing clean, tested code that other people can maintain easily. "
    "I would be glad to learn from your platform team and contribute to your analytics APIs.\n\n"
    "Regards,\nAnanya Rao"
)


def test_template_note_when_llm_unavailable(demo_profile):
    pid = demo_profile["profile_id"]
    matcher.run(pid)
    d = writer.draft(pid, _job("board-a:a-101"))
    assert d["generated_by"] == "template"
    assert d["note"].startswith("Dear Nimbus Labs hiring team,")
    assert d["firewall"]["final"]["passed"] and d["firewall"]["llm_error"]
    allowed = set(demo_profile["data"]["skills"])
    assert {c["skill"] for c in d["citations"]} <= allowed
    assert all(c["quote"] for c in d["citations"])

    # "Machine Learning" in the job title is not a skill claim; the template picks the PyTorch project.
    ml = writer.draft(pid, _job("board-a:a-103"))
    assert ml["firewall"]["removed_sentences"] == [] and ml["firewall"]["final"]["passed"]
    assert "Machine Learning Engineering Intern" in ml["note"] and "Review Sentiment Classifier" in ml["note"]


def test_firewall_removes_invented_skill(demo_profile, fake_llm):
    fake_llm["cover_note"] = lambda req: {"note": LLM_NOTE, "cited_fact_ids": ["F-NOT-REAL"]}
    pid = demo_profile["profile_id"]
    matcher.run(pid)
    d = writer.draft(pid, _job("board-a:a-101"))

    fw = d["firewall"]
    assert fw["initial"]["unsupported"] == ["Kubernetes"]
    assert fw["action"] == "removed_sentences"
    assert fw["removed_sentences"] == [{"sentence": "I also deployed services on Kubernetes clusters in production.",
                                        "reasons": ["skill not evidenced: Kubernetes"]}]
    assert fw["claim_check"].startswith("unavailable")  # no claim_check responder in this test
    assert fw["final"]["passed"] and "Kubernetes" not in d["note"]
    assert fw["unknown_citations"] == ["F-NOT-REAL"]
    assert d["generated_by"] == "llm:fake-model"
    assert {c["skill"] for c in d["citations"]} == {"Docker", "FastAPI", "Git", "Python", "SQL"}


def test_numbers_fact_ids_and_unbacked_claims_are_removed(demo_profile, fake_llm):
    note = (
        "Dear Nimbus Labs hiring team,\n"
        "I built a campus canteen ordering REST API with Python, FastAPI and SQL (F-1234ABCD). "
        "It handles 5000 orders every day. "
        "I led a team of developers and reviewed their pull requests every week. "
        "I also fixed bugs in an open-source Python CLI tool on GitHub using Git and Linux, which taught me to read "
        "unfamiliar code carefully and write small, focused changes. I would be glad to learn from your platform "
        "team and contribute to the analytics APIs you are building.\n"
        "Regards,\nAnanya Rao"
    )
    fake_llm["cover_note"] = lambda req: {"note": note, "cited_fact_ids": []}

    def claims(req):
        idx = next(s["index"] for s in req["sentences"] if s["text"].startswith("I led a team"))
        assert not any(s["text"].startswith("Dear") for s in req["sentences"])  # greeting is protected
        return {"unsupported": [{"sentence_index": idx, "claim": "led a team"}]}
    fake_llm["claim_check"] = claims

    pid = demo_profile["profile_id"]
    matcher.run(pid)
    d = writer.draft(pid, _job("board-a:a-101"))
    fw = d["firewall"]
    assert fw["claim_check"] == "ran" and d["generated_by"] == "llm:fake-model"
    assert [r["reasons"] for r in fw["removed_sentences"]] == [
        ["number not in CV: 5000"], ["claim not backed by CV: led a team"]]
    assert "F-1234ABCD" not in d["note"] and "5000" not in d["note"] and "led a team" not in d["note"]
    assert d["note"].startswith("Dear Nimbus Labs hiring team,\n\nI built")
    assert d["note"].endswith("\n\nRegards,\nAnanya Rao")


def test_firewall_falls_back_when_too_little_survives(demo_profile, fake_llm):
    fake_llm["cover_note"] = lambda req: {
        "note": "Dear team, I am an expert in Kubernetes, Java and AWS. Regards, Ananya", "cited_fact_ids": []}
    pid = demo_profile["profile_id"]
    matcher.run(pid)
    d = writer.draft(pid, _job("board-a:a-101"))
    assert d["firewall"]["action"] == "fell_back_to_template" and d["generated_by"] == "template"
    assert set(d["firewall"]["initial"]["unsupported"]) == {"AWS", "Java", "Kubernetes"}
    assert d["firewall"]["final"]["passed"]


def test_no_note_for_unmatched_job(demo_profile):
    pid = demo_profile["profile_id"]
    matcher.run(pid)
    with pytest.raises(Conflict):
        writer.draft(pid, _job("board-b:b-202"))


def test_api_flow(board, runner_db):
    app.dependency_overrides[get_board_client] = lambda: board
    try:
        with TestClient(app) as api:
            api.post("/api/retrieve")
            draft = api.post("/api/profiles/demo").json()
            assert "cv_text" not in draft["data"]
            bad = api.post(f"/api/profiles/{draft['profile_id']}/confirm", json={"weekly_cap": 0})
            assert bad.status_code == 422
            prof = api.post(f"/api/profiles/{draft['profile_id']}/confirm", json=profile.DEMO_PREFERENCES).json()
            summary = api.post("/api/match", json={"profile_id": prof["profile_id"]}).json()
            [q] = api.get("/api/questions", params={"profile_id": prof["profile_id"], "status": "open"}).json()["questions"]
            answered = api.post(f"/api/questions/{q['question_id']}/answer", json={"answer": "Yes"}).json()
            top = summary["matched"][0]
            note = api.post("/api/drafts", json={"profile_id": prof["profile_id"], "job_id": top["job_id"]}).json()
            refused = api.post("/api/drafts", json={"profile_id": prof["profile_id"], "job_id": summary["skipped"][0]["job_id"]})
            with open(profile.FIXTURES / "demo_cv.pdf", "rb") as fh:
                uploaded = api.post("/api/profiles", files={"cv": ("cv.pdf", fh, "application/pdf")})
            not_pdf = api.post("/api/profiles", files={"cv": ("cv.txt", b"hello", "text/plain")})
    finally:
        app.dependency_overrides.clear()
    assert summary["counts"]["matched"] == 7
    assert answered["redecided"][0]["outcome"] == "matched"
    assert note["firewall"]["final"]["passed"]
    assert refused.status_code == 409
    assert uploaded.status_code == 200 and not_pdf.status_code == 422


def test_demo_only_mode_keeps_real_personal_data_out(runner_db, monkeypatch):
    monkeypatch.setenv("DEMO_ONLY", "1")
    with TestClient(app) as api:
        assert api.get("/api/config").json() == {"demo_only": True}
        with open(profile.FIXTURES / "demo_cv.pdf", "rb") as fh:
            upload = api.post("/api/profiles", files={"cv": ("cv.pdf", fh, "application/pdf")})
        draft = api.post("/api/profiles/demo").json()
        confirmed = api.post(f"/api/profiles/{draft['profile_id']}/confirm", json={
            **profile.DEMO_PREFERENCES, "name": "Real Person", "email": "real.person@gmail.com"}).json()
    assert upload.status_code == 403
    assert confirmed["data"]["name"] == "Ananya Rao"
    assert confirmed["data"]["email"] == "ananya.rao.demo@example.com"

