"""Environment validation. Run before fetcher/bot/backtest entry points."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

REQUIRED_KEYS = (
    "PAPER_ONLY",
    "BINANCE_BASE_URL",
    "POLYMARKET_GAMMA_URL",
    "POLYMARKET_CLOB_URL",
)
REQUIRED_DIRS = (
    "data/raw",
    "data/processed",
    "logs",
    "reports",
    "configs",
)


class EnvValidationError(RuntimeError):
    """Raised when env or filesystem state is unsuitable for running the system."""


def validate_env(project_root: str | Path | None = None, *, load_dotfile: bool = True) -> dict[str, str]:
    """Validate runtime env. Returns the resolved env dict on success."""
    if project_root is None:
        project_root = Path.cwd()
    project_root = Path(project_root).resolve()

    if load_dotfile:
        env_file = project_root / ".env"
        if env_file.exists():
            load_dotenv(env_file, override=False)

    if sys.version_info < (3, 12):
        raise EnvValidationError(
            f"Python 3.12+ required (got {sys.version.split()[0]}). Run `uv sync` to use the project venv."
        )

    missing = [k for k in REQUIRED_KEYS if not os.environ.get(k)]
    if missing:
        raise EnvValidationError(
            f"Missing required env vars: {', '.join(missing)}. "
            f"Copy .env.example to .env and try again."
        )

    if os.environ.get("PAPER_ONLY", "").lower() not in {"true", "1", "yes"}:
        raise EnvValidationError(
            "PAPER_ONLY must be true. Live execution is not implemented; "
            "remove this assertion only when production controls exist."
        )

    missing_dirs = [d for d in REQUIRED_DIRS if not (project_root / d).is_dir()]
    if missing_dirs:
        raise EnvValidationError(
            f"Required project directories missing: {', '.join(missing_dirs)}. "
            f"Run `make setup` or recreate the scaffold."
        )

    return dict(os.environ)
