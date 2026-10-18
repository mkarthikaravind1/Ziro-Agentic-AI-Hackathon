"""Match a confirmed profile against every job and record a decision with evidence.

Hard constraints (open, deadline, stipend, location) are plain rules. Skills are
matched against CV facts. The LLM may only *suggest* that a CV fact covers a
missing skill; a suggestion makes the job 'uncertain' and asks the student, it
never turns a job into 'matched' by itself.
"""
import json
from datetime import date

from pydantic import BaseModel

from . import db, jobs, llm
from . import profile as profiles
from .dedupe import norm_city
from .errors import Conflict, Invalid, NotFound
from .skills import canonical_skill

HARD_FAIL = {"CLOSED", "DEADLINE_PASSED", "STIPEND_BELOW_FLOOR", "LOCATION_NOT_PREFERRED"}


# ---- LLM suggestion schema ------------------------------------------------

class _Suggestion(BaseModel):
    skill: str
    fact_id: str
    explanation: str


class _Suggestions(BaseModel):
    suggestions: list[_Suggestion]


SUGGEST_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["suggestions"],
    "properties": {"suggestions": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["skill", "fact_id", "explanation"],
        "properties": {"skill": {"type": "string"}, "fact_id": {"type": "string"}, "explanation": {"type": "string"}},
    }}},
}


def _llm_suggestions(missing: list[str], facts: list[dict], job: dict) -> tuple[dict[str, dict], str | None]:
    system = ("You check whether a student's CV evidence plausibly covers a job requirement. Only use the facts "
              "given. Return a suggestion ONLY when one listed fact clearly relates to the skill (for example a "
              "closely related tool). Never assume experience that is not written. If unsure, return nothing.")
    user = json.dumps({
        "job": {"title": job["fields"]["title"]["value"], "company": job["fields"]["company"]["value"]},
        "missing_skills": missing,
        "facts": [{"fact_id": f["fact_id"], "skill": f["value"], "quote": f["quote"]} for f in facts],
    })
    try:
        result, meta = llm.complete_json("skill_suggestions", system, user, SUGGEST_SCHEMA, _Suggestions)
    except llm.LLMUnavailable:
        return {}, None
    by_id = {f["fact_id"]: f for f in facts}
    accepted = {}
    for s in result.suggestions:
        skill = canonical_skill(s.skill)
        if skill in missing and s.fact_id in by_id and skill not in accepted:
            accepted[skill] = {"fact_id": s.fact_id, "fact": by_id[s.fact_id]["value"],
                               "quote": by_id[s.fact_id]["quote"], "explanation": s.explanation[:240]}
    return accepted, f"llm:{meta['model']}"


# ---- Evaluation -------------------------------------------------------------

def _prov(field: dict) -> dict:
    return {k: field.get(k) for k in ("value", "status", "source_url", "retrieved_at")}


def evaluate(prof: dict, job: dict, use_llm: bool = True) -> dict:
    data, f = prof["data"], job["fields"]
    checks, reasons, uncertain = [], [], []

    def check(name, passed, expected, field, code=None, note=None):
        checks.append({"check": name, "passed": passed, "expected": expected, "actual": _prov(field), "note": note})
        if passed is False and code:
            reasons.append(code)
        if passed is None:
            uncertain.append(name)

    def known(field) -> bool:
        return field.get("status") == "ok" and field.get("value") is not None

    is_open = f.get("is_open", {})
    check("posting is open", is_open.get("value") if known(is_open) else None, True, is_open, "CLOSED")

    apply_by = f.get("apply_by", {})
    ok = date.fromisoformat(apply_by["value"]) >= date.today() if known(apply_by) else None
    check("deadline not passed", ok, f">= {date.today().isoformat()}", apply_by, "DEADLINE_PASSED")

    stipend = f.get("stipend_monthly", {})
    check("stipend meets floor", stipend["value"] >= data["stipend_floor"] if known(stipend) else None,
          f">= {data['stipend_floor']} INR/month", stipend, "STIPEND_BELOW_FLOOR")

    loc, mode = f.get("location", {}), f.get("work_mode", {})
    prefs = {norm_city(p) for p in data["locations"]}
    if known(loc):
        remote = (mode.get("value") or "").lower() == "remote" or norm_city(loc["value"]) == "remote"
        ok = norm_city(loc["value"]) in prefs or (remote and "remote" in prefs)
    else:
        ok = None
    check("location preferred", ok, data["locations"], loc, "LOCATION_NOT_PREFERRED")

    # Skills
    required_field = f.get("skills_required", {})
    required = [canonical_skill(s) for s in (required_field.get("value") or [])]
    selected = set(data["skills"])
    facts = {x["value"]: x for x in prof["cv_facts"] if x["kind"] == "skill" and x["value"] in selected}
    answers = prof["answers"]
    skills, missing = [], []
    for skill in required:
        answer = answers.get(f"skill:{skill.lower()}")
        if skill in facts:
            fact = facts[skill]
            skills.append({"skill": skill, "status": "supported", "fact_id": fact["fact_id"], "quote": fact["quote"],
                           "source": fact["source"]})
        elif answer and answer["answer"] == "Yes":
            skills.append({"skill": skill, "status": "student_confirmed", "question_id": answer["question_id"],
                           "answered_at": answer["answered_at"]})
        elif answer and answer["answer"] == "No":
            skills.append({"skill": skill, "status": "student_declined", "question_id": answer["question_id"]})
        else:
            missing.append(skill)
            skills.append({"skill": skill, "status": "missing"})

    decided_by = "rules"
    hard_failed = any(r in HARD_FAIL for r in reasons)
    if missing and use_llm and not hard_failed and not uncertain and len(missing) <= 2:
        suggestions, by = _llm_suggestions(missing, list(facts.values()), job)
        if by:
            decided_by = f"rules+{by}"
        for s in skills:
            if s["skill"] in suggestions:
                s.update(status="possible", **suggestions[s["skill"]])

    supported = sum(s["status"] in ("supported", "student_confirmed") for s in skills)
    unresolved = [s for s in skills if s["status"] in ("missing", "possible")]
    declined = [s["skill"] for s in skills if s["status"] == "student_declined"]
    nice = [canonical_skill(s) for s in (f.get("skills_nice", {}).get("value") or [])]
    nice_hits = [s for s in nice if s in facts]

    if not known(required_field):
        uncertain.append("required skills")
    if hard_failed:
        outcome, code = "skipped", reasons[0]
        reason = "; ".join(_explain(c, data, f) for c in reasons)
    elif uncertain:
        outcome, code = "uncertain", "MISSING_DATA"
        reason = f"Not enough evidence to decide: {', '.join(uncertain)} could not be read reliably from the posting."
    elif declined:
        outcome, code = "skipped", "SKILL_DECLINED"
        reason = f"Requires {', '.join(declined)}, which you told us you haven't used."
    elif not unresolved:
        outcome, code = "matched", "ALL_REQUIREMENTS_MET"
        reason = f"Meets all {len(required)} required skills ({', '.join(required)}), stipend, location and deadline."
    elif (len(unresolved) == 1 and supported >= 1) or \
            (any(s["status"] == "possible" for s in unresolved) and len(unresolved) <= 2):
        outcome, code = "uncertain", "SKILL_UNCONFIRMED"
        reason = (f"Your CV supports {supported} of {len(required)} required skills; "
                  f"{', '.join(s['skill'] for s in unresolved)} is not in your CV. Asking you instead of guessing.")
    else:
        outcome, code = "skipped", "SKILL_GAP"
        reason = (f"Your CV supports {supported} of {len(required)} required skills; missing "
                  f"{', '.join(s['skill'] for s in unresolved)}.")

    coverage = supported / len(required) if required else 0
    score = round(70 * coverage + 20 * (len(nice_hits) / len(nice) if nice else 0)
                  + 10 * (known(stipend) and stipend["value"] >= 1.5 * data["stipend_floor"]))
    return {
        "outcome": outcome, "reason_code": code, "reason": reason, "decided_by": decided_by, "score": score,
        "evidence": {"checks": checks, "skills": skills, "nice_to_have_hits": nice_hits,
                     "sources": [{"posting_id": p["posting_id"], "url": p["url"], "retrieved_at": p["retrieved_at"]}
                                 for p in job["postings"]]},
        "questions": [_skill_question(s, f) for s in unresolved] if code == "SKILL_UNCONFIRMED" else [],
    }


def _explain(code: str, data: dict, f: dict) -> str:
    v = lambda k: f.get(k, {}).get("value")  # noqa: E731
    return {
        "CLOSED": "The posting is closed",
        "DEADLINE_PASSED": f"The deadline ({v('apply_by')}) has passed",
        "STIPEND_BELOW_FLOOR": f"Stipend ₹{v('stipend_monthly'):,} is below your floor of ₹{data['stipend_floor']:,}"
        if v("stipend_monthly") is not None else "Stipend below floor",
        "LOCATION_NOT_PREFERRED": f"{v('location')} ({v('work_mode')}) is not in your preferred locations",
    }[code]


def _skill_question(s: dict, f: dict) -> dict:
    title, company = f["title"]["value"], f["company"]["value"]
    label = f"{company}'s {title} role requires {s['skill']}, which isn't in your CV. Have you used {s['skill']}?"
    if s["status"] == "possible":
        label += f" (Your CV mentions {s['fact']}: \"{s['quote']}\")"
    return {"question_key": f"skill:{s['skill'].lower()}", "label": label, "options": ["Yes", "No"]}


# ---- Runs, persistence, questions ---------------------------------------------

def run(profile_id: str, use_llm: bool = True) -> dict:
    prof = profiles.get_profile(profile_id, confirmed_only=True)
    job_list = jobs.list_jobs()
    if not job_list:
        raise Conflict("No jobs retrieved yet. Run retrieval first.")
    run_id = db.new_id("RUN")
    with db.connect() as conn:
        conn.execute("INSERT INTO runs (run_id, kind, status, started_at) VALUES (?, 'match', 'running', ?)",
                     (run_id, db.now()))
    results = [(_decide(prof, jobs.get_job(j["job_id"]), run_id, use_llm)) for j in job_list]
    summary = summarise(prof, results, run_id)
    with db.connect() as conn:
        conn.execute("UPDATE runs SET status='completed', finished_at=?, summary=? WHERE run_id=?",
                     (db.now(), json.dumps(summary), run_id))
    return summary


def _decide(prof: dict, job: dict, run_id: str, use_llm: bool) -> dict:
    result = evaluate(prof, job, use_llm)
    decision_id = db.new_id("DEC")
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO decisions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (decision_id, prof["profile_id"], prof["version"], job["job_id"], run_id, result["outcome"],
             result["reason_code"], result["reason"], json.dumps({**result["evidence"], "score": result["score"]}),
             result["decided_by"], db.now()),
        )
        for q in result["questions"]:
            exists = conn.execute("SELECT 1 FROM questions WHERE profile_id=? AND question_key=? AND status='open'",
                                  (prof["profile_id"], q["question_key"])).fetchone()
            if not exists:
                conn.execute("INSERT INTO questions VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (db.new_id("Q"), prof["profile_id"], job["job_id"], q["question_key"], q["label"],
                              json.dumps(q["options"]), "open", None, db.now(), None))
        db.log_event(conn, "job", job["job_id"], f"decision.{result['outcome']}",
                     {"decision_id": decision_id, "reason_code": result["reason_code"]}, run_id)
    return {"decision_id": decision_id, "job_id": job["job_id"], **{k: result[k] for k in
                                                                    ("outcome", "reason_code", "reason", "score")},
            "title": job["fields"]["title"]["value"], "company": job["fields"]["company"]["value"]}


def applications_this_week(profile_id: str) -> int:
    with db.connect() as conn:
        return conn.execute(
            """SELECT COUNT(DISTINCT a.job_id) FROM actions a JOIN approvals p USING (approval_id)
               WHERE p.profile_id = ? AND a.state = 'submitted' AND a.created_at >= datetime('now', '-7 days')""",
            (profile_id,),
        ).fetchone()[0]


def summarise(prof: dict, results: list[dict], run_id: str | None = None) -> dict:
    matched = sorted((r for r in results if r["outcome"] == "matched"), key=lambda r: -r["score"])
    cap = prof["data"]["weekly_cap"]
    remaining = max(cap - applications_this_week(prof["profile_id"]), 0)
    if len(matched) < remaining:
        cap_note = (f"Found {len(matched)} roles that genuinely fit. Your weekly cap allows {remaining} more; "
                    f"I won't lower the bar to fill the rest.")
    elif len(matched) > remaining:
        cap_note = f"Top {remaining} by fit can go this week; {len(matched) - remaining} wait for next week's cap."
    else:
        cap_note = f"{len(matched)} matches fill your remaining weekly cap exactly."
    return {
        "run_id": run_id,
        "profile_id": prof["profile_id"],
        "profile_version": prof["version"],
        "counts": {o: sum(r["outcome"] == o for r in results) for o in ("matched", "uncertain", "skipped")},
        "weekly_cap": cap,
        "remaining_this_week": remaining,
        "cap_note": cap_note,
        "matched": matched,
        "uncertain": [r for r in results if r["outcome"] == "uncertain"],
        "skipped": [r for r in results if r["outcome"] == "skipped"],
    }


def latest_decisions(profile_id: str) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT * FROM decisions d WHERE profile_id = ? AND rowid = (
                   SELECT MAX(rowid) FROM decisions WHERE profile_id = d.profile_id AND job_id = d.job_id)
               ORDER BY outcome, job_id""",
            (profile_id,),
        ).fetchall()
    return [{**dict(r), "evidence": json.loads(r["evidence"])} for r in rows]


def get_decision(decision_id: str) -> dict | None:
    with db.connect() as conn:
        r = conn.execute("SELECT * FROM decisions WHERE decision_id = ?", (decision_id,)).fetchone()
    return {**dict(r), "evidence": json.loads(r["evidence"])} if r else None


def list_questions(profile_id: str, status: str | None = None) -> list[dict]:
    sql, args = "SELECT * FROM questions WHERE profile_id = ?", [profile_id]
    if status:
        sql += " AND status = ?"
        args.append(status)
    with db.connect() as conn:
        rows = conn.execute(sql + " ORDER BY created_at", args).fetchall()
    return [{**dict(r), "options": json.loads(r["options"]) if r["options"] else None} for r in rows]


def answer_question(question_id: str, answer: str, use_llm: bool = True) -> dict:
    with db.connect() as conn:
        q = conn.execute("SELECT * FROM questions WHERE question_id = ?", (question_id,)).fetchone()
    if q is None:
        raise NotFound(f"No question {question_id}")
    if q["status"] != "open":
        raise Conflict(f"Question {question_id} is already {q['status']}")
    options = json.loads(q["options"]) if q["options"] else None
    if options and answer not in options:
        raise Invalid([f"answer must be one of {options}"])
    ts = db.now()
    with db.connect() as conn:
        conn.execute("UPDATE questions SET status='answered', answer=?, answered_at=? WHERE question_id=?",
                     (answer, ts, question_id))
        conn.execute("INSERT OR REPLACE INTO profile_answers VALUES (?,?,?,?,?)",
                     (q["profile_id"], q["question_key"], answer, question_id, ts))
        db.log_event(conn, "question", question_id, "answered", {"key": q["question_key"], "answer": answer})
        affected = [r["job_id"] for r in conn.execute(
            "SELECT DISTINCT job_id FROM decisions WHERE profile_id = ? AND reason_code = 'SKILL_UNCONFIRMED'",
            (q["profile_id"],))]

    # Re-decide every job that was waiting on this kind of answer.
    prof = profiles.get_profile(q["profile_id"], confirmed_only=True)
    current = {d["job_id"]: d for d in latest_decisions(q["profile_id"])}
    run_id = db.new_id("RUN")
    with db.connect() as conn:
        conn.execute("INSERT INTO runs (run_id, kind, status, started_at, finished_at) "
                     "VALUES (?, 'rematch', 'completed', ?, ?)", (run_id, ts, ts))
    redecided = [_decide(prof, jobs.get_job(job_id), run_id, use_llm) for job_id in affected
                 if current.get(job_id, {}).get("reason_code") == "SKILL_UNCONFIRMED"]
    return {"question_id": question_id, "answer": answer, "redecided": redecided}
