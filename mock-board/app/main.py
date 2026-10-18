import asyncio
import os
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from fastapi import FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import data, store

HERE = Path(__file__).parent
REQUIRED_CORE = {"full_name": "Full name", "email": "Email", "cv_url": "CV link"}

templates = Jinja2Templates(directory=HERE / "templates")
templates.env.filters["inr"] = lambda n: f"₹{n:,}"
templates.env.filters["pretty_date"] = lambda d: (d if isinstance(d, date) else date.fromisoformat(d)).strftime("%d %b %Y")
templates.env.globals.update(boards=data.BOARDS, detail_path=data.detail_path, is_closed=data.is_closed)


def slow_submit_seconds() -> float:
    return float(os.getenv("SLOW_SUBMIT_SECONDS", "30"))


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.init()
    yield


app = FastAPI(title="Mock Internship Boards", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


def render(request: Request, name: str, status_code: int = 200, **ctx) -> HTMLResponse:
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


def job_or_404(board: str, job_id: str) -> dict:
    job = data.get_job(board, job_id)
    if job is None:
        raise HTTPException(404, "Posting not found")
    return job


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return render(request, "home.html", counts={k: len(data.jobs_for(k)) for k in data.BOARDS})


@app.get("/health")
def health():
    return {"status": "ok"}


# ---- Board pages ----

@app.get("/board-a", response_class=HTMLResponse)
def board_a(request: Request):
    return render(request, "board_a.html", jobs=data.jobs_for("a"))


@app.get("/board-b", response_class=HTMLResponse)
def board_b(request: Request):
    return render(request, "board_b.html", jobs=data.jobs_for("b"))


@app.get("/board-a/jobs/{job_id}", response_class=HTMLResponse)
def board_a_job(request: Request, job_id: str):
    return job_page(request, "a", job_id)


@app.get("/board-b/postings/{job_id}", response_class=HTMLResponse)
def board_b_job(request: Request, job_id: str):
    return job_page(request, "b", job_id)


@app.post("/board-a/jobs/{job_id}/apply", response_class=HTMLResponse)
async def board_a_apply(request: Request, job_id: str):
    return await submit(request, "a", job_id)


@app.post("/board-b/postings/{job_id}/submit", response_class=HTMLResponse)
async def board_b_submit(request: Request, job_id: str):
    return await submit(request, "b", job_id)


def job_page(request: Request, board: str, job_id: str) -> HTMLResponse:
    job = job_or_404(board, job_id)
    return render(
        request, "job_detail.html", job=job, board=data.BOARDS[board],
        apply_url=data.apply_path(job), jsonld=data.json_ld(job, str(request.base_url)),
    )


async def submit(request: Request, board: str, job_id: str) -> HTMLResponse:
    job = job_or_404(board, job_id)
    if data.is_closed(job):
        return render(request, "closed.html", 410, job=job)

    form = await request.form()
    fields = {k: str(v).strip() for k, v in form.items()}

    missing = [{"field": k, "label": label} for k, label in REQUIRED_CORE.items() if not fields.get(k)]
    for q in job["questions"]:
        value = fields.get(q["id"], "")
        if (q["required"] and not value) or (value and q.get("options") and value not in q["options"]):
            missing.append({"field": q["id"], "label": q["label"]})
    if missing:
        return render(request, "form_error.html", 422, job=job, missing=missing)

    answers = {q["id"]: fields[q["id"]] for q in job["questions"] if fields.get(q["id"])}
    application = store.create_application(job, fields, answers, pending_otp=job["otp_required"])

    if job["otp_required"]:
        return render(request, "otp.html", 202, job=job, application=application, error=None)
    if job["slow_submit"]:
        # The application is already stored; only the confirmation page is late.
        await asyncio.sleep(slow_submit_seconds())
    return render(request, "received.html", job=job, application=application)


@app.post("/verify/{application_id}", response_class=HTMLResponse)
def verify_otp(request: Request, application_id: str, otp: str = Form("")):
    pending = store.get_application(application_id)
    if pending is None:
        raise HTTPException(404, "Application not found")
    job = job_or_404(pending["board"], pending["job_id"])
    try:
        application = store.confirm_otp(application_id, otp)
    except store.InvalidOtp:
        return render(request, "otp.html", 400, job=job, application=pending, error="That code is not correct.")
    return render(request, "received.html", job=job, application=application)


# ---- Applicant views ----

@app.get("/applications", response_class=HTMLResponse)
def applications_page(request: Request, email: str = ""):
    rows = store.list_applications(email) if email else []
    return render(request, "applications.html", email=email, rows=rows)


@app.get("/mail", response_class=HTMLResponse)
def mailbox_page(request: Request, email: str = ""):
    messages = store.inbox(email, reveal_otp=True) if email else []
    return render(request, "inbox.html", email=email, messages=messages)


# ---- JSON API (used by the agent's verifier and retry logic) ----

@app.get("/api/applications")
def api_applications(email: str, job_id: str | None = None):
    return {"email": email.lower(), "job_id": job_id, "applications": store.list_applications(email, job_id)}


@app.get("/api/receipts/{receipt_id}")
def api_receipt(receipt_id: str):
    app_row = store.get_by_receipt(receipt_id)
    if app_row is None:
        raise HTTPException(404, "Receipt not found")
    return app_row


@app.get("/api/inbox")
def api_inbox(email: str):
    return {"email": email.lower(), "messages": store.inbox(email, reveal_otp=False)}


@app.post("/api/admin/reset")
def api_reset(x_admin_token: str | None = Header(default=None)):
    expected = os.getenv("MOCK_BOARD_ADMIN_TOKEN")
    if expected and x_admin_token != expected:
        raise HTTPException(403, "Bad admin token")
    store.reset()
    return {"reset": True}
