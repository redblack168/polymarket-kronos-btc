"""Structured logging factory used by all modules.

Console output is human-readable via rich; file output is JSON Lines so logs/
files are machine-parseable for the dashboard and post-hoc analysis.
"""

from __future__ import annotations

import json
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from rich.logging import RichHandler

_LOG_DIR_ENV = "LOG_DIR"
_DEFAULT_LOG_DIR = "logs"
_MAX_BYTES = 10 * 1024 * 1024
_BACKUP_COUNT = 5


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        # Allow arbitrary structured fields via extra={"...": ...}
        for key, value in record.__dict__.items():
            if key in payload or key.startswith("_"):
                continue
            if key in {
                "args", "msg", "levelname", "levelno", "pathname", "filename",
                "module", "exc_info", "exc_text", "stack_info", "lineno",
                "funcName", "created", "msecs", "relativeCreated", "thread",
                "threadName", "processName", "process", "name", "taskName",
            }:
                continue
            try:
                json.dumps(value)
                payload[key] = value
            except (TypeError, ValueError):
                payload[key] = repr(value)
        return json.dumps(payload, ensure_ascii=False)


def _resolve_log_dir() -> Path:
    log_dir = Path(os.environ.get(_LOG_DIR_ENV, _DEFAULT_LOG_DIR))
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir


def get_logger(name: str, level: str | int | None = None) -> logging.Logger:
    """Return a configured logger. Idempotent — safe to call repeatedly."""
    logger = logging.getLogger(name)
    if getattr(logger, "_polymarket_configured", False):
        return logger

    resolved_level = level or os.environ.get("LOG_LEVEL", "INFO")
    logger.setLevel(resolved_level)
    logger.propagate = False

    log_dir = _resolve_log_dir()
    file_handler = RotatingFileHandler(
        log_dir / f"{name.replace('.', '_')}.log",
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setFormatter(JsonFormatter())
    logger.addHandler(file_handler)

    console_handler = RichHandler(
        rich_tracebacks=True,
        markup=False,
        show_path=False,
        show_time=True,
    )
    console_handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(console_handler)

    logger._polymarket_configured = True  # type: ignore[attr-defined]
    return logger
