import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    db_path: str
    board_base_url: str
    http_timeout: float
    demo_only: bool


def get_settings() -> Settings:
    return Settings(
        db_path=os.getenv("RUNNER_DB", "runner.db"),
        board_base_url=os.getenv("BOARD_BASE_URL", "http://localhost:8001"),
        http_timeout=float(os.getenv("HTTP_TIMEOUT_SECONDS", "10")),
        demo_only=os.getenv("DEMO_ONLY") == "1",
    )
