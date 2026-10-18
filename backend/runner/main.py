from contextlib import asynccontextmanager

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException

load_dotenv()

from . import db, ingest, jobs  # noqa: E402  (settings read env at call time, after load_dotenv)
from .config import get_settings  # noqa: E402


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    yield


app = FastAPI(title="Internship Application Runner", lifespan=lifespan)


def get_board_client():
    s = get_settings()
    with httpx.Client(base_url=s.board_base_url, timeout=s.http_timeout, follow_redirects=True) as client:
        yield client


@app.get("/health")
def health():
    return {"status": "ok"}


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
