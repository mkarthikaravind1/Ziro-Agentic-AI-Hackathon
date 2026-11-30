import json
from datetime import date

# Posting dates are written relative to this day and moved forward to today, so the demo never expires.
SEEDED_ON = date(2026, 10, 18)

BOARDS = {
    "a": {"key": "a", "name": "InternHub", "path": "/board-a", "detail": "jobs", "action": "apply"},
    "b": {"key": "b", "name": "CampusCareers", "path": "/board-b", "detail": "postings", "action": "submit"},
}

WORK_AUTH_SG = {
    "id": "work_auth_sg",
    "label": "Are you legally authorised to work in Singapore without visa sponsorship?",
    "type": "select",
    "options": ["Yes", "No"],
    "required": True,
}


def _job(**kw):
    kw.setdefault("nice_to_have", [])
    kw.setdefault("questions", [])
    kw.setdefault("slow_submit", False)
    kw.setdefault("otp_required", False)
    for key in ("posted_on", "apply_by"):
        kw[key] += date.today() - SEEDED_ON
    return kw


# Scenario notes (not shown on the boards):
#   a-101 / b-204  same role cross-posted on both boards (TC2)
#   a-103          screening question on work authorisation (TC3)
#   a-106          confirmation page is slow, application is still recorded (TC4)
#   b-203          email OTP step that must be done by the student
#   a-108          requires Kubernetes, which the demo CV lacks (agent must ask, not assume)
#   a-105          stipend below a typical floor; a-107, b-202 skill mismatch; b-205 closed
JOBS = [
    _job(
        id="a-101", board="a", company="Nimbus Labs", title="Backend Developer Intern",
        location="Bengaluru", work_mode="Hybrid", stipend_monthly=25000, duration_months=6,
        skills=["Python", "FastAPI", "SQL", "Git"], nice_to_have=["Docker"],
        posted_on=date(2026, 10, 6), apply_by=date(2026, 11, 15),
        description="Build and test REST APIs for our logistics analytics platform. You will write Python services, "
                    "design SQL schemas and review pull requests with senior engineers.",
    ),
    _job(
        id="a-102", board="a", company="Kestrel Fintech", title="Data Analyst Intern",
        location="Chennai", work_mode="On-site", stipend_monthly=18000, duration_months=3,
        skills=["Python", "SQL", "Excel"], nice_to_have=["Power BI"],
        posted_on=date(2026, 10, 9), apply_by=date(2026, 11, 5),
        description="Analyse payment transaction data, build weekly dashboards and write short findings reports "
                    "for the risk team.",
    ),
    _job(
        id="a-103", board="a", company="Orbitra Systems", title="Machine Learning Engineering Intern",
        location="Singapore", work_mode="On-site", stipend_monthly=40000, duration_months=6,
        skills=["Python", "PyTorch", "scikit-learn"], nice_to_have=["MLOps"],
        posted_on=date(2026, 10, 10), apply_by=date(2026, 11, 20),
        description="Train and evaluate computer-vision models for satellite imagery. The role is based in our "
                    "Singapore office.",
        questions=[WORK_AUTH_SG],
    ),
    _job(
        id="a-104", board="a", company="Lumen Health", title="Frontend Developer Intern",
        location="Hyderabad", work_mode="On-site", stipend_monthly=20000, duration_months=4,
        skills=["React", "JavaScript", "CSS"], nice_to_have=["TypeScript"],
        posted_on=date(2026, 10, 11), apply_by=date(2026, 11, 10),
        description="Build accessible patient-facing screens in React and work with designers on a component library.",
    ),
    _job(
        id="a-105", board="a", company="Quarry Logistics", title="Software Engineer Intern",
        location="Pune", work_mode="Hybrid", stipend_monthly=8000, duration_months=6,
        skills=["Java", "SQL"], posted_on=date(2026, 10, 12), apply_by=date(2026, 11, 12),
        description="Maintain internal warehouse tools written in Java and help migrate reports to a new database.",
    ),
    _job(
        id="a-106", board="a", company="Tessellate AI", title="NLP Research Intern",
        location="Bengaluru", work_mode="On-site", stipend_monthly=35000, duration_months=6,
        skills=["Python", "NLP", "Transformers"], nice_to_have=["PyTorch"],
        posted_on=date(2026, 10, 13), apply_by=date(2026, 11, 25),
        description="Run experiments on retrieval-augmented generation for Indian-language documents and write up results.",
        slow_submit=True,
    ),
    _job(
        id="a-107", board="a", company="Brightpath EdTech", title="Content Writing Intern",
        location="Remote", work_mode="Remote", stipend_monthly=10000, duration_months=3,
        skills=["Content Writing", "SEO", "Copy Editing"], posted_on=date(2026, 10, 14), apply_by=date(2026, 11, 8),
        description="Write and edit blog posts and course descriptions for school students.",
    ),
    _job(
        id="a-108", board="a", company="Stratus Grid", title="Cloud Infrastructure Intern",
        location="Bengaluru", work_mode="Hybrid", stipend_monthly=24000, duration_months=6,
        skills=["Docker", "Kubernetes", "Linux"], nice_to_have=["Terraform"],
        posted_on=date(2026, 10, 16), apply_by=date(2026, 11, 22),
        description="Help run our container platform: write deployment manifests, monitor clusters and fix failing builds.",
    ),
    _job(
        id="b-201", board="b", company="Verdant Energy", title="Data Science Intern",
        location="Mumbai", work_mode="Hybrid", stipend_monthly=30000, duration_months=6,
        skills=["Python", "pandas", "Statistics"], nice_to_have=["scikit-learn"],
        posted_on=date(2026, 10, 7), apply_by=date(2026, 11, 18),
        description="Forecast solar generation from weather data and build notebooks the operations team can rerun.",
    ),
    _job(
        id="b-202", board="b", company="Helix Robotics", title="Embedded Systems Intern",
        location="Bengaluru", work_mode="On-site", stipend_monthly=22000, duration_months=6,
        skills=["C", "C++", "RTOS"], posted_on=date(2026, 10, 8), apply_by=date(2026, 11, 14),
        description="Write firmware for motor controllers and test it on real hardware in our lab.",
    ),
    _job(
        id="b-203", board="b", company="Cobalt Cloud", title="DevOps Intern",
        location="Remote", work_mode="Remote", stipend_monthly=28000, duration_months=6,
        skills=["Docker", "Linux", "CI/CD", "Python"], posted_on=date(2026, 10, 9), apply_by=date(2026, 11, 16),
        description="Automate build pipelines, containerise services and improve our deployment runbooks.",
        otp_required=True,
    ),
    _job(
        id="b-204", board="b", company="Nimbus Labs Pvt. Ltd.", title="Backend Developer Intern",
        location="Bangalore", work_mode="Hybrid", stipend_monthly=25000, duration_months=6,
        skills=["Python", "FastAPI", "SQL", "Git"], nice_to_have=["Docker"],
        posted_on=date(2026, 10, 8), apply_by=date(2026, 11, 15),
        description="Join the platform team to build and test REST APIs for logistics analytics using Python, "
                    "SQL and FastAPI.",
    ),
    _job(
        id="b-205", board="b", company="Saffron Retail", title="Business Analyst Intern",
        location="Delhi", work_mode="On-site", stipend_monthly=15000, duration_months=3,
        skills=["Excel", "SQL", "Communication"], posted_on=date(2026, 9, 20), apply_by=date(2026, 10, 10),
        description="Support the category team with sales analysis and weekly reports.",
    ),
    _job(
        id="b-206", board="b", company="Pixel Forge Studios", title="Full Stack Developer Intern",
        location="Hyderabad", work_mode="Hybrid", stipend_monthly=26000, duration_months=6,
        skills=["React", "Node.js", "Python", "SQL"], posted_on=date(2026, 10, 15), apply_by=date(2026, 11, 30),
        description="Ship features end to end on our game analytics portal, from React screens to API endpoints.",
    ),
]


def jobs_for(board: str) -> list[dict]:
    return [j for j in JOBS if j["board"] == board]


def get_job(board: str, job_id: str) -> dict | None:
    return next((j for j in JOBS if j["board"] == board and j["id"] == job_id), None)


def detail_path(job: dict) -> str:
    b = BOARDS[job["board"]]
    return f"{b['path']}/{b['detail']}/{job['id']}"


def apply_path(job: dict) -> str:
    return f"{detail_path(job)}/{BOARDS[job['board']]['action']}"


def is_closed(job: dict, today: date | None = None) -> bool:
    return (today or date.today()) > job["apply_by"]


def json_ld(job: dict, base_url: str) -> str:
    doc = {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "identifier": {"@type": "PropertyValue", "name": BOARDS[job["board"]]["name"], "value": job["id"]},
        "title": job["title"],
        "description": job["description"],
        "hiringOrganization": {"@type": "Organization", "name": job["company"]},
        "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": job["location"]}},
        "employmentType": "INTERN",
        "datePosted": job["posted_on"].isoformat(),
        "validThrough": job["apply_by"].isoformat(),
        "baseSalary": {
            "@type": "MonetaryAmount", "currency": "INR",
            "value": {"@type": "QuantitativeValue", "value": job["stipend_monthly"], "unitText": "MONTH"},
        },
        "skills": ", ".join(job["skills"]),
        "url": base_url.rstrip("/") + detail_path(job),
    }
    return json.dumps(doc, indent=2).replace("</", "<\\/")
