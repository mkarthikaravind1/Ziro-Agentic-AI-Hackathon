"""Student profile: CV -> grounded facts -> student-confirmed, versioned profile.

Every skill the agent may use is a "fact" with a quote from the CV (or, if the
student adds it themselves, marked as student-declared). Matching and cover notes
only ever read confirmed versions.
"""
import hashlib
import io
import json
import re
from pathlib import Path

from pypdf import PdfReader

from . import db
from .errors import Invalid, NotFound
from .skills import canonical_skill, find_skills, normalise_text, quote_around

FIXTURES = Path(__file__).parent / "fixtures"
SECTION_RE = re.compile(r"\b(EDUCATION|SKILLS|PROJECTS|EXPERIENCE|INTERNSHIPS|CERTIFICATIONS|ACHIEVEMENTS)\b")
EVIDENCE_PRIORITY = {"PROJECTS": 0, "EXPERIENCE": 0, "INTERNSHIPS": 0, "CERTIFICATIONS": 1, "SKILLS": 2}
URL_RE = re.compile(r"^https?://[^\s/$.?#].[^\s]*$")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")

DEMO_PREFERENCES = {
    "cv_url": "https://example.com/cv/ananya-rao-demo.pdf",
    "locations": ["Bengaluru", "Hyderabad", "Mumbai", "Remote", "Singapore"],
    "stipend_floor": 15000,
    "weekly_cap": 15,
}


def fact_id(kind: str, value: str) -> str:
    return "F-" + hashlib.sha1(f"{kind}:{value.lower()}".encode()).hexdigest()[:8].upper()


def pdf_text(data: bytes) -> str:
    return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)


def extract_facts(cv_text: str) -> list[dict]:
    text = normalise_text(cv_text)
    sections = [(m.start(), m.end(), m.group(1)) for m in SECTION_RE.finditer(text)]

    def section_at(pos: int) -> tuple[str, int, int]:
        """(section name, body start, body end) for a position; quotes never cross a section header."""
        for i in range(len(sections) - 1, -1, -1):
            if sections[i][0] <= pos:
                body_end = sections[i + 1][0] if i + 1 < len(sections) else len(text)
                return sections[i][2], sections[i][1], body_end
        return "OTHER", 0, sections[0][0] if sections else len(text)

    best: dict[str, dict] = {}
    for canon, start, end in find_skills(text):
        section, lo, hi = section_at(start)
        candidate = {"quote": quote_around(text, start, end, lo, hi), "section": section,
                     "rank": EVIDENCE_PRIORITY.get(section, 1)}
        cur = best.get(canon)
        if cur is None:
            best[canon] = {**candidate, "mentions": 1}
        else:
            cur["mentions"] += 1
            if candidate["rank"] < cur["rank"]:
                cur.update(candidate)
    skills = [
        {"fact_id": fact_id("skill", canon), "kind": "skill", "value": canon, "quote": v["quote"],
         "section": v["section"], "mentions": v["mentions"], "source": "cv"}
        for canon, v in sorted(best.items(), key=lambda kv: kv[0].lower())
    ]
    # Whole sentences from these sections become context facts the cover note may paraphrase.
    context = []
    for i, (_, body_start, section) in enumerate(sections):
        if section not in ("EDUCATION", "PROJECTS", "EXPERIENCE", "INTERNSHIPS"):
            continue
        body_end = sections[i + 1][0] if i + 1 < len(sections) else len(text)
        for sentence in re.split(r"(?<=\.)\s+", text[body_start:body_end].strip()):
            if len(sentence) >= 25:
                context.append({"fact_id": fact_id(section, sentence), "kind": section.lower(),
                                "value": sentence[:60], "quote": sentence, "section": section,
                                "mentions": 1, "source": "cv"})
    return skills + context


def _contact(cv_text: str) -> dict:
    first_line = next((line.strip() for line in cv_text.splitlines() if line.strip()), "")
    email, phone = EMAIL_RE.search(cv_text), PHONE_RE.search(cv_text)
    return {"name": first_line[:80], "email": email.group(0) if email else "", "phone": phone.group(0) if phone else ""}


def create_draft(cv_text: str, cv_filename: str) -> dict:
    if len(normalise_text(cv_text)) < 50:
        raise Invalid(["Could not read enough text from the CV. Is it a scanned image?"])
    facts = extract_facts(cv_text)
    data = {
        **_contact(cv_text),
        "cv_url": "",
        "cv_filename": cv_filename,
        "cv_sha256": hashlib.sha256(cv_text.encode()).hexdigest(),
        "cv_text": cv_text,
        "skills": [f["value"] for f in facts if f["kind"] == "skill"],
        "locations": [],
        "stipend_floor": None,
        "weekly_cap": 15,
    }
    profile_id = db.new_id("PRF")
    _insert(profile_id, 1, data, facts, confirmed=False)
    return get_profile(profile_id)


def create_demo_draft() -> dict:
    return create_draft(pdf_text((FIXTURES / "demo_cv.pdf").read_bytes()), "demo_cv.pdf")


def confirm(profile_id: str, payload: dict) -> dict:
    """Validate the student's edits and store them as a new confirmed version."""
    current = get_profile(profile_id)
    data, facts = dict(current["data"]), list(current["cv_facts"])
    cv_skills = {f["value"] for f in facts if f["source"] == "cv" and f["kind"] == "skill"}
    errors = []

    for key in ("name", "email", "phone", "cv_url"):
        if key in payload:
            data[key] = str(payload[key] or "").strip()
    if not data["name"]:
        errors.append("name is required")
    if not EMAIL_RE.fullmatch(data["email"]):
        errors.append("email is not valid")
    if not URL_RE.match(data["cv_url"]):
        errors.append("cv_url must be an http(s) link to the approved CV")

    student_facts = {f["value"]: f for f in facts if f["source"] == "student"}
    extra = [canonical_skill(s) for s in payload.get("extra_skills", []) if str(s).strip()]
    for s in extra:
        if s not in cv_skills and s not in student_facts:
            student_facts[s] = {"fact_id": fact_id("skill", s), "kind": "skill", "value": s,
                                "quote": f"Declared by the student on {db.now()[:10]} (not in CV)",
                                "section": "STUDENT", "mentions": 0, "source": "student"}
    skills = list(dict.fromkeys([canonical_skill(s) for s in payload.get("skills", data["skills"])] + extra))
    unbacked = [s for s in skills if s not in cv_skills and s not in student_facts]
    if unbacked:
        errors.append(f"skills not found in the CV: {', '.join(unbacked)} (add them as extra_skills if you have them)")
    data["skills"] = skills
    facts = [f for f in facts if f["source"] == "cv"] + [student_facts[s] for s in skills if s in student_facts]

    locations = [str(x).strip() for x in payload.get("locations", data["locations"]) if str(x).strip()]
    if not 1 <= len(locations) <= 10:
        errors.append("give between 1 and 10 preferred locations (use 'Remote' for remote roles)")
    data["locations"] = locations

    for key, lo, hi in (("stipend_floor", 0, 500000), ("weekly_cap", 1, 50)):
        value = payload.get(key, data[key])
        if not isinstance(value, int) or isinstance(value, bool) or not lo <= value <= hi:
            errors.append(f"{key} must be a whole number between {lo} and {hi}")
        else:
            data[key] = value

    if errors:
        raise Invalid(errors)
    _insert(profile_id, current["version"] + 1, data, facts, confirmed=True)
    return get_profile(profile_id)


def _insert(profile_id: str, version: int, data: dict, facts: list[dict], confirmed: bool) -> None:
    ts = db.now()
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO profiles (profile_id, version, data, cv_facts, confirmed_at, created_at) VALUES (?,?,?,?,?,?)",
            (profile_id, version, json.dumps(data), json.dumps(facts), ts if confirmed else None, ts),
        )
        db.log_event(conn, "profile", profile_id, "confirmed" if confirmed else "drafted",
                     {"version": version, "skills": data["skills"]})


def get_profile(profile_id: str, confirmed_only: bool = False) -> dict:
    sql = "SELECT * FROM profiles WHERE profile_id = ?" + (" AND confirmed_at IS NOT NULL" if confirmed_only else "")
    with db.connect() as conn:
        row = conn.execute(sql + " ORDER BY version DESC LIMIT 1", (profile_id,)).fetchone()
        answers = conn.execute("SELECT question_key, answer, question_id, answered_at FROM profile_answers "
                               "WHERE profile_id = ?", (profile_id,)).fetchall()
    if row is None:
        raise NotFound(f"No {'confirmed ' if confirmed_only else ''}profile {profile_id}")
    return {
        "profile_id": row["profile_id"],
        "version": row["version"],
        "confirmed": row["confirmed_at"] is not None,
        "confirmed_at": row["confirmed_at"],
        "data": json.loads(row["data"]),
        "cv_facts": json.loads(row["cv_facts"]),
        "answers": {a["question_key"]: dict(a) for a in answers},
    }


def public(profile: dict) -> dict:
    """Profile without the raw CV text, for API responses."""
    return {**profile, "data": {k: v for k, v in profile["data"].items() if k != "cv_text"}}
