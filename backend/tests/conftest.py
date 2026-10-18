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


@pytest.fixture()
def runner_db(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNNER_DB", str(tmp_path / "runner.db"))
    db.init()
