"""Phase 0 unit tests — scaffold sanity, config, env, paper-only guard, logging."""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

import pytest

from src.risk.guards import (
    PAPER_ONLY,
    PaperOnlyViolation,
    KillSwitch,
    assert_paper_only,
    is_kill_switch_set,
)
from src.utils.config import AppConfig, load_config
from src.utils.env import EnvValidationError, validate_env
from src.utils.logging import get_logger


PROJECT_ROOT = Path(__file__).resolve().parent.parent
EXPECTED_DIRS = [
    "data/raw",
    "data/processed",
    "data/features",
    "data/labels",
    "models",
    "checkpoints",
    "notebooks",
    "scripts",
    "src",
    "src/data",
    "src/kronos",
    "src/polymarket",
    "src/backtest",
    "src/paper",
    "src/risk",
    "src/monitoring",
    "src/utils",
    "reports",
    "logs",
    "configs",
    "tests",
    "vendor",
]


def test_directory_layout_exists() -> None:
    for rel in EXPECTED_DIRS:
        assert (PROJECT_ROOT / rel).is_dir(), f"missing: {rel}"


def test_load_default_config() -> None:
    cfg = load_config(PROJECT_ROOT / "configs" / "default.yaml")
    assert isinstance(cfg, AppConfig)
    assert cfg.project_name == "polymarket-kronos-btc"
    assert cfg.risk.paper_only is True
    assert cfg.cadence.decision_interval_seconds == 60
    assert "1m" in cfg.binance.intervals
    assert "5m" in cfg.binance.intervals


def test_load_paper_config_extends_default() -> None:
    cfg = load_config(PROJECT_ROOT / "configs" / "paper.yaml")
    assert cfg.paper is not None
    assert cfg.paper.min_edge == 0.08    # production cell from OOS sweep
    assert cfg.paper.max_trades_per_window == 1
    # Inherited from default
    assert cfg.cadence.decision_interval_seconds == 60
    assert cfg.risk.paper_only is True


def test_load_backtest_config_extends_default() -> None:
    cfg = load_config(PROJECT_ROOT / "configs" / "backtest.yaml")
    assert cfg.backtest is not None
    assert cfg.backtest.intra_window.enabled is True
    assert cfg.backtest.intra_window.decision_interval_seconds == 60


def test_paper_only_constant() -> None:
    assert PAPER_ONLY is True


def test_assert_paper_only_passes_with_default_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPER_ONLY", "true")
    assert_paper_only()  # must not raise


def test_assert_paper_only_raises_when_env_false(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPER_ONLY", "false")
    with pytest.raises(PaperOnlyViolation):
        assert_paper_only()


def test_kill_switch_default_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KILL_SWITCH", raising=False)
    assert is_kill_switch_set() is False
    assert KillSwitch().is_set() is False


def test_kill_switch_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KILL_SWITCH", "1")
    assert is_kill_switch_set() is True


def test_validate_env_with_example_copied(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Build a minimal project root in tmp with the required dirs and an .env file.
    for rel in ("data/raw", "data/processed", "logs", "reports", "configs"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    shutil.copy(PROJECT_ROOT / ".env.example", tmp_path / ".env")
    # Strip env vars that might bleed in from the parent shell so we exercise dotenv loading.
    for key in ("PAPER_ONLY", "BINANCE_BASE_URL", "POLYMARKET_GAMMA_URL", "POLYMARKET_CLOB_URL"):
        monkeypatch.delenv(key, raising=False)
    validate_env(tmp_path)
    assert os.environ["PAPER_ONLY"].lower() == "true"


def test_validate_env_raises_when_paper_only_disabled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for rel in ("data/raw", "data/processed", "logs", "reports", "configs"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("PAPER_ONLY", "false")
    monkeypatch.setenv("BINANCE_BASE_URL", "https://api.binance.com")
    monkeypatch.setenv("POLYMARKET_GAMMA_URL", "https://gamma-api.polymarket.com")
    monkeypatch.setenv("POLYMARKET_CLOB_URL", "https://clob.polymarket.com")
    with pytest.raises(EnvValidationError, match="PAPER_ONLY"):
        validate_env(tmp_path, load_dotfile=False)


def test_logger_factory_returns_usable_logger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_DIR", str(tmp_path))
    log = get_logger("test_phase0_logger")
    assert isinstance(log, logging.Logger)
    log.info("hello", extra={"smoke": True})
    log_file = tmp_path / "test_phase0_logger.log"
    assert log_file.exists()
    assert "hello" in log_file.read_text(encoding="utf-8")
