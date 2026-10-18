import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# The mock board is a separate app; tests drive it in-process instead of over the network.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mock-board"))
from app.main import app as board_app  # noqa: E402

from runner import db  # noqa: E402


@pytest.fixture()
def board(tmp_path, monkeypatch):
    monkeypatch.setenv("MOCK_BOARD_DB", str(tmp_path / "board.db"))
    monkeypatch.setenv("SLOW_SUBMIT_SECONDS", "0")
    with TestClient(board_app, base_url="http://board.test") as client:
        yield client


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch):
    monkeypatch.setenv("LLM_DISABLED", "1")
    monkeypatch.setenv("VERIFY_DELAY_SECONDS", "0")


@pytest.fixture()
def runner_db(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNNER_DB", str(tmp_path / "runner.db"))
    db.init()


@pytest.fixture()
def demo_profile(board, runner_db):
    """Retrieved jobs + the synthetic demo CV confirmed with demo preferences."""
    from runner import ingest, profile

    ingest.retrieve(board)
    draft = profile.create_demo_draft()
    return profile.confirm(draft["profile_id"], dict(profile.DEMO_PREFERENCES))


@pytest.fixture()
def fake_llm(monkeypatch):
    """Route LLM calls to per-task fake responders: fake_llm[task] = lambda user_json: dict."""
    import json

    from runner import llm

    responders = {}

    def complete_json(task, system, user, schema, out, model=None):
        if task not in responders:
            raise llm.LLMUnavailable("fake: no responder")
        return out.model_validate(responders[task](json.loads(user))), {"model": "fake-model", "cached": False}

    monkeypatch.setattr(llm, "complete_json", complete_json)
    return responders
