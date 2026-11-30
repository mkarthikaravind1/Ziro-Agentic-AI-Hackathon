import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()

from . import approvals, db, executor, ingest, jobs, matcher, report, trust, verifier, writer  # noqa: E402
from . import profile as profiles  # noqa: E402
from .config import get_settings  # noqa: E402
from .errors import Conflict, Invalid, NotFound  # noqa: E402


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    yield


app = FastAPI(title="Internship Application Runner", lifespan=lifespan)


@app.exception_handler(NotFound)
def _not_found(_: Request, exc: NotFound):
    return JSONResponse({"detail": str(exc)}, status_code=404)


@app.exception_handler(Conflict)
def _conflict(_: Request, exc: Conflict):
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.exception_handler(Invalid)
def _invalid(_: Request, exc: Invalid):
    return JSONResponse({"detail": exc.errors}, status_code=422)


def get_board_client():
    s = get_settings()
    with httpx.Client(base_url=s.board_base_url, timeout=s.http_timeout, follow_redirects=True) as client:
        yield client


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/config")
def api_config():
    return {"demo_only": get_settings().demo_only}


@app.post("/api/retrieve")
def api_retrieve(client: httpx.Client = Depends(get_board_client)):
    return ingest.retrieve(client)


@app.get("/api/jobs")
def api_jobs():
    return {"jobs": jobs.list_jobs()}


@app.get("/api/jobs/{job_id}")
def api_job(job_id: str):
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    return job


@app.get("/api/runs/{run_id}")
def api_run(run_id: str):
    run = jobs.get_run(run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    return run


# ---- Profile ----

class ProfileConfirm(BaseModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    cv_url: str | None = None
    skills: list[str] | None = None
    extra_skills: list[str] = []
    locations: list[str] | None = None
    stipend_floor: int | None = None
    weekly_cap: int | None = None


@app.post("/api/profiles/demo")
def api_profile_demo():
    return profiles.public(profiles.create_demo_draft())


@app.post("/api/profiles")
async def api_profile_upload(cv: UploadFile = File(...)):
    if get_settings().demo_only:
        raise HTTPException(403, "This public demo only works with the synthetic demo student. CV upload is off.")
    data = await cv.read()
    if not data.startswith(b"%PDF"):
        raise Invalid(["Upload the CV as a PDF file"])
    return profiles.public(profiles.create_draft(profiles.pdf_text(data), cv.filename or "cv.pdf"))


@app.get("/api/profiles/{profile_id}")
def api_profile(profile_id: str):
    return profiles.public(profiles.get_profile(profile_id))


@app.post("/api/profiles/{profile_id}/confirm")
def api_profile_confirm(profile_id: str, body: ProfileConfirm):
    changes = body.model_dump(exclude_none=True)
    if get_settings().demo_only:
        for key in ("name", "email", "phone", "cv_url"):
            changes.pop(key, None)
        changes.setdefault("cv_url", profiles.DEMO_PREFERENCES["cv_url"])
    return profiles.public(profiles.confirm(profile_id, changes))


# ---- Matching and questions ----

class MatchRequest(BaseModel):
    profile_id: str


class Answer(BaseModel):
    answer: str


@app.post("/api/match")
def api_match(body: MatchRequest):
    return matcher.run(body.profile_id)


@app.get("/api/decisions")
def api_decisions(profile_id: str):
    return {"decisions": matcher.latest_decisions(profile_id)}


@app.get("/api/decisions/{decision_id}")
def api_decision(decision_id: str):
    decision = matcher.get_decision(decision_id)
    if decision is None:
        raise NotFound(f"No decision {decision_id}")
    return decision


@app.get("/api/questions")
def api_questions(profile_id: str, status: str | None = None):
    return {"questions": matcher.list_questions(profile_id, status)}


@app.post("/api/questions/{question_id}/answer")
def api_answer(question_id: str, body: Answer):
    result = matcher.answer_question(question_id, body.answer)
    if result["question_key"].startswith("form:"):
        result["approvals"] = approvals.rebuild_blocked(result["profile_id"])
    return result


# ---- Cover notes ----

class DraftRequest(BaseModel):
    profile_id: str
    job_id: str


@app.post("/api/drafts")
def api_draft(body: DraftRequest):
    return writer.draft(body.profile_id, body.job_id)


@app.get("/api/drafts/{draft_id}")
def api_get_draft(draft_id: str):
    return writer.get_draft(draft_id)


# ---- Approval and execution ----

class PrepareRequest(BaseModel):
    profile_id: str
    job_id: str


class ApproveRequest(BaseModel):
    payload_hash: str


class EditRequest(BaseModel):
    cover_note: str


@app.post("/api/approvals")
def api_prepare(body: PrepareRequest):
    return approvals.prepare(body.profile_id, body.job_id)


@app.get("/api/approvals")
def api_approvals(profile_id: str, status: str | None = None):
    return {"approvals": approvals.list_for(profile_id, status)}


@app.get("/api/approvals/{approval_id}")
def api_approval(approval_id: str):
    return approvals.get(approval_id)


@app.post("/api/approvals/{approval_id}/approve")
def api_approve(approval_id: str, body: ApproveRequest):
    return approvals.approve(approval_id, body.payload_hash)


@app.post("/api/approvals/{approval_id}/edit")
def api_edit(approval_id: str, body: EditRequest):
    return approvals.edit(approval_id, body.cover_note)


@app.post("/api/approvals/{approval_id}/reject")
def api_reject(approval_id: str):
    return approvals.reject(approval_id)


@app.post("/api/approvals/{approval_id}/execute")
def api_execute(approval_id: str, client: httpx.Client = Depends(get_board_client)):
    return executor.execute(approval_id, client)


@app.get("/api/actions/{action_id}")
def api_action(action_id: str):
    return executor.get_action(action_id)


@app.post("/api/actions/{action_id}/reconcile")
def api_reconcile(action_id: str, client: httpx.Client = Depends(get_board_client)):
    return executor.reconcile(action_id, client)


# ---- Verification, report, trace ----

@app.post("/api/actions/{action_id}/verify")
def api_verify(action_id: str, client: httpx.Client = Depends(get_board_client)):
    return verifier.verify(action_id, client)


@app.post("/api/verify")
def api_verify_all(body: MatchRequest, client: httpx.Client = Depends(get_board_client)):
    return {"verifications": verifier.verify_pending(body.profile_id, client)}


@app.get("/api/report")
def api_report(profile_id: str):
    return report.report(profile_id)


@app.get("/api/trace/{job_id}")
def api_trace(job_id: str, profile_id: str):
    if jobs.get_job(job_id) is None:
        raise NotFound(f"No job {job_id}")
    return report.trace(profile_id, job_id)


# ---- Trust Challenge (official test cases) ----

class TrustRun(BaseModel):
    tests: list[str] | None = None


@app.post("/api/trust/run")
def api_trust_run(body: TrustRun, client: httpx.Client = Depends(get_board_client)):
    unknown = [t for t in (body.tests or []) if t not in trust.TESTS]
    if unknown:
        raise Invalid([f"unknown test case(s): {', '.join(unknown)}"])
    return trust.run(client, body.tests)


@app.get("/api/trust")
def api_trust_latest():
    return trust.latest()


@app.get("/api/trust/summary.md", response_class=PlainTextResponse)
def api_trust_markdown():
    return trust.markdown([t["result"] for t in trust.latest()["tests"] if t["result"]])


# ---- Web app (built frontend), mounted last so /api and /health take precedence ----

_frontend = Path(os.getenv("FRONTEND_DIST", Path(__file__).resolve().parents[2] / "frontend" / "dist"))
if _frontend.is_dir():
    app.mount("/", StaticFiles(directory=_frontend, html=True), name="frontend")
