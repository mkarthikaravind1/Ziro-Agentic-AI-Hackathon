"""Cover-note writer with the Truth Firewall.

The LLM drafts from CV facts only. The firewall then checks every sentence:

  hard checks (deterministic, always on)
    - every skill mentioned must be one the student has evidenced
    - every number must appear in the CV
  soft check (second LLM pass, may only remove)
    - each sentence's claims must be backed by a CV quote

Failing sentences are removed and recorded. If too little survives, the note falls
back to a template built only from CV quotes. The greeting and sign-off are kept.
"""
import json
import os
import re

from pydantic import BaseModel

from . import db, jobs, llm, matcher
from . import profile as profiles
from .errors import Conflict, NotFound
from .skills import canonical_skill, find_skills, normalise_text

MIN_WORDS = 40
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
FACT_ID_RE = re.compile(r"\s*\(?\bF-[0-9A-F]{8}\b(?:,\s*F-[0-9A-F]{8})*\)?")
TYPOGRAPHY = str.maketrans({"‐": "-", "‑": "-", "‒": "-", "–": "-", "—": " - ",
                            " ": " ", "‘": "'", "’": "'", "“": '"', "”": '"'})


class _Draft(BaseModel):
    note: str
    cited_fact_ids: list[str]


class _Unsupported(BaseModel):
    sentence_index: int
    claim: str


class _ClaimCheck(BaseModel):
    unsupported: list[_Unsupported]


DRAFT_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["note", "cited_fact_ids"],
    "properties": {"note": {"type": "string"}, "cited_fact_ids": {"type": "array", "items": {"type": "string"}}},
}
CLAIM_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["unsupported"],
    "properties": {"unsupported": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["sentence_index", "claim"],
        "properties": {"sentence_index": {"type": "integer"}, "claim": {"type": "string"}},
    }}},
}

SYSTEM = """You write short internship cover notes for Indian students.
Rules:
- Use ONLY the facts provided. Every skill, project, number, achievement and status (student, year, degree)
  must come from a fact quote. Rephrase quotes; do not add details, adjectives that change meaning
  ("high-volume", "robust", "expert"), teamwork, leadership or responsibilities that are not written.
- Never mention a skill that is not in allowed_skills, even if the job asks for it.
- Do not infer anything: not the year of study, graduation status, team size or seniority.
- Do not write fact IDs in the note. List the fact_ids you relied on in cited_fact_ids instead.
- 80 to 130 words, plain and specific, no placeholders like [Company].
- Format: "Dear <company> hiring team," then a blank line, one or two short paragraphs, a blank line,
  "Regards," and the student's name on the last line."""

CLAIM_SYSTEM = """You audit a cover note, sentence by sentence, against a student's CV quotes.
A sentence is UNSUPPORTED if it states any fact about the student that no quote says: an inferred year of
study or graduation, a role or responsibility (designed, led, managed, collaborated, reviewed), a result,
scale or quality claim ("high-volume", "robust", "proficiency"), or a detail added to a project.
A sentence is FINE if it only restates quoted facts in other words, states interest or intent about the
future ("I am eager to...", "I would like to...", "I would be glad to..."), or names the job or company.
Be strict about facts and lenient about intent. Return only UNSUPPORTED sentences with the claim quoted briefly."""


def allowed_skills(prof: dict, decision: dict) -> dict[str, dict]:
    """Skills the note may mention, each with its evidence."""
    selected = set(prof["data"]["skills"])
    allowed = {f["value"]: {"fact_id": f["fact_id"], "quote": f["quote"], "source": f["source"]}
               for f in prof["cv_facts"] if f["kind"] == "skill" and f["value"] in selected}
    for s in decision["evidence"]["skills"]:
        if s["status"] == "student_confirmed":
            allowed.setdefault(s["skill"], {"fact_id": None, "source": "student_answer",
                                            "quote": f"Confirmed by the student ({s['question_id']}, {s['answered_at']})"})
    return allowed


def tidy(note: str) -> str:
    note = FACT_ID_RE.sub("", note.translate(TYPOGRAPHY)).strip()
    note = re.sub(r"[ \t]+", " ", note)
    note = re.sub(r"^(Dear [^\n]*,)\n(?!\n)", r"\1\n\n", note)
    note = re.sub(r"(?<!\n)\n(Regards,)", r"\n\n\1", note)
    return re.sub(r"\n{3,}", "\n\n", note)


def audit(note: str, allowed: dict, job_skills: list[str], cv_text: str, ignore: tuple[str, ...] = ()) -> dict:
    """`ignore` holds names (job title, company) whose words must not count as skill claims."""
    masked = note
    for name in ignore:
        masked = re.sub(re.escape(name), " ", masked, flags=re.IGNORECASE)
    mentioned = sorted({m[0] for m in find_skills(masked, extra=job_skills)}, key=str.lower)
    unsupported = [s for s in mentioned if s not in allowed]
    cv_numbers = set(NUMBER_RE.findall(cv_text))
    bad_numbers = sorted({n for n in NUMBER_RE.findall(note) if n not in cv_numbers})
    return {"skills_mentioned": mentioned, "unsupported": unsupported, "unsupported_numbers": bad_numbers,
            "passed": not unsupported and not bad_numbers, "words": len(note.split())}


def _segments(note: str) -> list[list[str]]:
    return [re.split(r"(?<=[.!?])\s+", para) if para.strip() else [""] for para in note.split("\n")]


def _protected(sentence: str, name: str) -> bool:
    s = sentence.strip()
    return s.startswith("Dear ") or s in ("Regards,", name, "")


def enforce(note: str, allowed: dict, job_skills: list[str], cv_text: str, student_name: str,
            cv_quotes: set[str] | None = None, ignore: tuple[str, ...] = ()) -> tuple[str, dict]:
    """Remove sentences that fail a check. The claim check runs only when cv_quotes are given."""
    note = tidy(note)
    first = audit(note, allowed, job_skills, cv_text, ignore)
    paras = _segments(note)
    reasons: dict[tuple[int, int], list[str]] = {}

    for pi, para in enumerate(paras):
        for si, sentence in enumerate(para):
            a = audit(sentence, allowed, job_skills, cv_text, ignore)
            if a["unsupported"]:
                reasons.setdefault((pi, si), []).append(f"skill not evidenced: {', '.join(a['unsupported'])}")
            if a["unsupported_numbers"]:
                reasons.setdefault((pi, si), []).append(f"number not in CV: {', '.join(a['unsupported_numbers'])}")

    claim_status = "not run"
    if cv_quotes:
        indexed = [(pi, si, s) for pi, para in enumerate(paras) for si, s in enumerate(para)
                   if not _protected(s, student_name) and (pi, si) not in reasons]
        try:
            result, _ = llm.complete_json("claim_check", CLAIM_SYSTEM, json.dumps({
                "cv_quotes": sorted(cv_quotes),
                "sentences": [{"index": i, "text": s} for i, (_, _, s) in enumerate(indexed)],
            }), CLAIM_SCHEMA, _ClaimCheck, model=os.getenv("GROQ_CHECK_MODEL") or "openai/gpt-oss-120b")
            claim_status = "ran"
            for u in result.unsupported:
                if 0 <= u.sentence_index < len(indexed):
                    pi, si, _ = indexed[u.sentence_index]
                    reasons.setdefault((pi, si), []).append(f"claim not backed by CV: {u.claim[:120]}")
        except llm.LLMUnavailable as exc:
            claim_status = f"unavailable: {exc}"

    removed = [{"sentence": paras[pi][si], "reasons": r} for (pi, si), r in sorted(reasons.items())]
    kept = [" ".join(s for si, s in enumerate(para) if (pi, si) not in reasons) for pi, para in enumerate(paras)]
    cleaned = tidy("\n".join(kept))
    return cleaned, {"initial": first, "action": "removed_sentences" if removed else "none",
                     "removed_sentences": removed, "claim_check": claim_status,
                     "final": audit(cleaned, allowed, job_skills, cv_text, ignore)}


def template_note(prof: dict, job: dict, allowed: dict, required: list[str]) -> str:
    f, name = job["fields"], prof["data"]["name"]
    company, title = f["company"]["value"], f["title"]["value"]
    relevant = [s for s in required if s in allowed] or list(allowed)[:4]
    skills_text = ", ".join(relevant[:-1]) + " and " + relevant[-1] if len(relevant) > 1 else relevant[0]
    candidates = {x["quote"]: {m[0] for m in find_skills(x["quote"])} & set(relevant)
                  for x in prof["cv_facts"] if x["kind"] in ("projects", "experience")}
    # Rarer skills say more: a project that is the only one using PyTorch beats one of many using Python.
    spread = {s: sum(s in hits for hits in candidates.values()) for s in relevant}
    project = max(candidates, default=None, key=lambda q: sum(1 / spread[s] for s in candidates[q]))
    if project is not None and not candidates[project]:
        project = None
    body = f"I would like to apply for the {title} internship. My CV shows hands-on work with {skills_text}."
    if project:
        body += f' One example from my CV: "{project.rstrip(".")}".'
    return (f"Dear {company} hiring team,\n\n{body} I would be glad to apply these skills at {company} "
            f"and learn from your team.\n\nRegards,\n{name}")


def draft(profile_id: str, job_id: str) -> dict:
    prof = profiles.get_profile(profile_id, confirmed_only=True)
    job = jobs.get_job(job_id)
    if job is None:
        raise NotFound(f"No job {job_id}")
    decision = next((d for d in matcher.latest_decisions(profile_id) if d["job_id"] == job_id), None)
    if decision is None or decision["outcome"] != "matched":
        raise Conflict(f"Job {job_id} is not matched for this profile "
                       f"({decision['outcome'] if decision else 'no decision yet'}); no cover note is written.")

    name, cv_text = prof["data"]["name"], normalise_text(prof["data"]["cv_text"])
    allowed = allowed_skills(prof, decision)
    required = [canonical_skill(s) for s in job["fields"]["skills_required"]["value"] or []]
    job_skills = required + [canonical_skill(s) for s in job["fields"].get("skills_nice", {}).get("value") or []]
    facts = ([{"fact_id": v["fact_id"], "skill": k, "quote": v["quote"]} for k, v in allowed.items()]
             + [{"fact_id": x["fact_id"], "kind": x["kind"], "quote": x["quote"]}
                for x in prof["cv_facts"] if x["kind"] != "skill"])

    generated_by, cited, llm_error = "template", [], None
    try:
        result, meta = llm.complete_json("cover_note", SYSTEM, json.dumps({
            "student_name": name,
            "job": {"company": job["fields"]["company"]["value"], "title": job["fields"]["title"]["value"],
                    "description": job["fields"]["description"]["value"], "required_skills": required},
            "allowed_skills": sorted(allowed),
            "facts": facts,
        }), DRAFT_SCHEMA, _Draft)
        note, cited, generated_by = result.note, result.cited_fact_ids, f"llm:{meta['model']}"
    except llm.LLMUnavailable as exc:
        note, llm_error = template_note(prof, job, allowed, required), str(exc)

    cv_quotes = {v["quote"] for v in allowed.values()} | {x["quote"] for x in prof["cv_facts"] if x["kind"] != "skill"}
    ignore = (job["fields"]["title"]["value"], job["fields"]["company"]["value"])
    note, firewall = enforce(note, allowed, job_skills, cv_text, name,
                             cv_quotes if generated_by != "template" else None, ignore)
    known_ids = {x["fact_id"] for x in facts if x["fact_id"]}
    firewall["unknown_citations"] = [c for c in cited if c not in known_ids]
    if generated_by != "template" and (not firewall["final"]["passed"] or firewall["final"]["words"] < MIN_WORDS):
        note, fallback = enforce(template_note(prof, job, allowed, required), allowed, job_skills, cv_text, name,
                                 ignore=ignore)
        firewall["action"] = "fell_back_to_template"
        firewall["removed_sentences"] += fallback["removed_sentences"]
        firewall["final"] = fallback["final"]
        generated_by = "template"
    firewall["llm_error"] = llm_error

    citations = [{"skill": s, **allowed[s]} for s in firewall["final"]["skills_mentioned"] if s in allowed]
    draft_id = db.new_id("DRF")
    with db.connect() as conn:
        conn.execute("INSERT INTO drafts VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (draft_id, profile_id, prof["version"], job_id, decision["decision_id"], note,
                      json.dumps(citations), json.dumps(firewall), generated_by, db.now()))
        db.log_event(conn, "draft", draft_id, "drafted", {
            "job_id": job_id, "generated_by": generated_by, "firewall_action": firewall["action"],
            "removed": len(firewall["removed_sentences"])})
    return get_draft(draft_id)


def get_draft(draft_id: str) -> dict:
    with db.connect() as conn:
        r = conn.execute("SELECT * FROM drafts WHERE draft_id = ?", (draft_id,)).fetchone()
    if r is None:
        raise NotFound(f"No draft {draft_id}")
    return {**dict(r), "citations": json.loads(r["citations"]), "firewall": json.loads(r["firewall"])}
