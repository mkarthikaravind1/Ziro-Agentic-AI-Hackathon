import pytest

from runner import db, matcher, profile
from runner.errors import Invalid
from runner.skills import normalise_text


def _job(posting_id: str) -> str:
    with db.connect() as conn:
        return conn.execute("SELECT job_id FROM dedupe_links WHERE posting_id = ?", (posting_id,)).fetchone()[0]


def _decision(profile_id: str, posting_id: str) -> dict:
    return next(d for d in matcher.latest_decisions(profile_id) if d["job_id"] == _job(posting_id))


def test_cv_facts_are_quoted_from_the_cv(runner_db):
    draft = profile.create_demo_draft()
    text = normalise_text(draft["data"]["cv_text"])
    skills = {f["value"] for f in draft["cv_facts"]}
    assert {"Python", "FastAPI", "Docker", "PyTorch", "Transformers", "NLP", "CI/CD", "Statistics"} <= skills
    assert "Kubernetes" not in skills and "Java" not in skills
    for f in draft["cv_facts"]:
        assert f["quote"] in text and f["source"] == "cv"
    fastapi = next(f for f in draft["cv_facts"] if f["value"] == "FastAPI")
    assert fastapi["section"] == "PROJECTS"  # project evidence preferred over the skills list
    assert draft["confirmed"] is False and draft["data"]["email"] == "ananya.rao.demo@example.com"


def test_confirm_validates_and_versions(runner_db):
    draft = profile.create_demo_draft()
    with pytest.raises(Invalid) as err:
        profile.confirm(draft["profile_id"], {"email": "nope", "cv_url": "x", "skills": ["Python", "Kubernetes"],
                                              "locations": [], "stipend_floor": -1, "weekly_cap": 0})
    assert len(err.value.errors) == 6

    ok = profile.confirm(draft["profile_id"], {**profile.DEMO_PREFERENCES, "extra_skills": ["Terraform"]})
    assert ok["version"] == 2 and ok["confirmed"]
    terraform = next(f for f in ok["cv_facts"] if f["value"] == "Terraform")
    assert terraform["source"] == "student" and "not in CV" in terraform["quote"]


def test_match_outcomes_with_reasons_and_evidence(demo_profile):
    summary = matcher.run(demo_profile["profile_id"])
    assert summary["counts"] == {"matched": 7, "uncertain": 1, "skipped": 5}
    assert "Found 7 roles that genuinely fit" in summary["cap_note"] and "won't lower the bar" in summary["cap_note"]

    pid = demo_profile["profile_id"]
    expected = {
        "board-a:a-101": ("matched", "ALL_REQUIREMENTS_MET"),
        "board-a:a-103": ("matched", "ALL_REQUIREMENTS_MET"),
        "board-a:a-106": ("matched", "ALL_REQUIREMENTS_MET"),
        "board-a:a-108": ("uncertain", "SKILL_UNCONFIRMED"),
        "board-a:a-102": ("skipped", "LOCATION_NOT_PREFERRED"),
        "board-a:a-105": ("skipped", "STIPEND_BELOW_FLOOR"),
        "board-b:b-202": ("skipped", "SKILL_GAP"),
        "board-b:b-205": ("skipped", "CLOSED"),
    }
    for posting, (outcome, code) in expected.items():
        d = _decision(pid, posting)
        assert (d["outcome"], d["reason_code"]) == (outcome, code), posting

    d = _decision(pid, "board-a:a-101")
    assert {s["status"] for s in d["evidence"]["skills"]} == {"supported"}
    assert all(c["actual"]["source_url"].startswith("http://board.test/") for c in d["evidence"]["checks"])
    assert len(d["evidence"]["sources"]) == 2  # the cross-posted duplicate keeps both sources
    assert "₹8,000" in _decision(pid, "board-a:a-105")["reason"]


def test_missing_skill_asks_and_yes_confirms(demo_profile):
    pid = demo_profile["profile_id"]
    matcher.run(pid)
    [q] = matcher.list_questions(pid, "open")
    assert q["question_key"] == "skill:kubernetes" and q["options"] == ["Yes", "No"]

    result = matcher.answer_question(q["question_id"], "Yes")
    assert [r["outcome"] for r in result["redecided"]] == ["matched"]
    k8s = next(s for s in _decision(pid, "board-a:a-108")["evidence"]["skills"] if s["skill"] == "Kubernetes")
    assert k8s["status"] == "student_confirmed" and k8s["question_id"] == q["question_id"]


def test_missing_skill_no_skips(demo_profile):
    pid = demo_profile["profile_id"]
    matcher.run(pid)
    [q] = matcher.list_questions(pid, "open")
    with pytest.raises(Invalid):
        matcher.answer_question(q["question_id"], "Maybe")
    matcher.answer_question(q["question_id"], "No")
    assert _decision(pid, "board-a:a-108")["reason_code"] == "SKILL_DECLINED"
    matcher.run(pid)  # a fresh run reuses the stored answer instead of asking again
    assert matcher.list_questions(pid, "open") == []


def test_llm_suggestion_can_only_ask_never_match(demo_profile, fake_llm):
    def suggest(req):
        docker = next(f for f in req["facts"] if f["skill"] == "Docker")
        return {"suggestions": [
            {"skill": "Kubernetes", "fact_id": docker["fact_id"], "explanation": "Docker is container tooling"},
            {"skill": "Kubernetes", "fact_id": "F-BOGUS", "explanation": "ignored"},
        ]}
    fake_llm["skill_suggestions"] = suggest

    pid = demo_profile["profile_id"]
    matcher.run(pid)
    d = _decision(pid, "board-a:a-108")
    assert d["outcome"] == "uncertain" and d["decided_by"] == "rules+llm:fake-model"
    k8s = next(s for s in d["evidence"]["skills"] if s["skill"] == "Kubernetes")
    assert k8s["status"] == "possible" and k8s["fact"] == "Docker"
    [q] = matcher.list_questions(pid, "open")
    assert "Your CV mentions Docker" in q["label"]
