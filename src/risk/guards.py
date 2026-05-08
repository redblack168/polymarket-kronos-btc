"""Hard safety guards for the paper bot. Phase 0 shipped paper-only assertion +
kill switch; this update adds the full risk-guard suite the brief requires.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone

# Compile-time invariant. Flipping this requires a code change AND env change.
PAPER_ONLY: bool = True


class PaperOnlyViolation(RuntimeError):
    """Raised when a code path that could place a real order is reached."""


class RiskGuardViolation(RuntimeError):
    """Raised when a structured risk guard prevents an action."""


def assert_paper_only() -> None:
    """Call at every order-adjacent entry point."""
    if not PAPER_ONLY:
        raise PaperOnlyViolation(
            "PAPER_ONLY constant is False. Real-money execution is not implemented "
            "and must not be enabled without explicit production controls."
        )
    env_value = os.environ.get("PAPER_ONLY", "true").lower()
    if env_value not in {"true", "1", "yes"}:
        raise PaperOnlyViolation(
            f"PAPER_ONLY env var is '{env_value}'. Set PAPER_ONLY=true."
        )


class KillSwitch:
    """Soft-kill signal for long-running loops. Two ways to set it:

    1. **Sentinel file** (preferred for live bots): `touch logs/KILL`. The bot
       checks file existence each tick — no env reload needed. `make kill`
       writes this. Hardest to bypass accidentally.
    2. **Env var** `KILL_SWITCH=1` — only useful for child processes started
       AFTER the env is set; running processes won't see the change without
       a re-exec.

    Cheap to call every loop iteration (a stat() syscall).
    """

    DEFAULT_SENTINEL = "logs/KILL"

    def __init__(self, env_var: str = "KILL_SWITCH", sentinel_path: str | None = None) -> None:
        self.env_var = env_var
        self.sentinel_path = sentinel_path or self.DEFAULT_SENTINEL

    def is_set(self) -> bool:
        from pathlib import Path
        if Path(self.sentinel_path).exists():
            return True
        return os.environ.get(self.env_var, "0").lower() in {"1", "true", "yes"}


def is_kill_switch_set(env_var: str = "KILL_SWITCH") -> bool:
    return KillSwitch(env_var).is_set()


# ---------------------------------------------------------------------------
# Structured risk guards (P10)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RiskCfg:
    """Knobs for the structured guards. Mirror configs/paper.yaml::paper.*."""

    paper_only: bool = True
    max_trades_per_day: int = 50
    max_trades_per_window: int = 1
    max_sim_position_usd: float = 100.0
    max_daily_loss_usd: float = 50.0          # halt for the day if realized PnL < -this
    min_edge: float = 0.05                    # don't enter below this
    min_model_confidence: float = 0.55        # |p_up - 0.5| must exceed this
    stale_data_seconds: int = 120              # if last candle older than this, no trade
    api_failure_block: bool = True            # block trades when an API call has failed recently


@dataclass
class GuardContext:
    """Per-decision-tick state passed to evaluate_guards()."""

    now_utc: datetime
    last_data_ts: datetime | None
    daily_realized_pnl_usd: float
    daily_trade_count: int
    open_position_count: int
    open_position_usd: float
    p_up_model: float
    edge: float
    api_recent_failure: bool = False


@dataclass(frozen=True)
class GuardResult:
    allow: bool
    reason: str = ""


def assert_paper_environment() -> None:
    """Cheap startup check — should be called once before any decision tick."""
    assert_paper_only()


def evaluate_guards(cfg: RiskCfg, ctx: GuardContext) -> GuardResult:
    """Decide whether the bot may ENTER a new trade right now.

    Returns the FIRST failing guard so logs are readable. Order is intentional:
    cheapest checks first, most expensive last.
    """
    if not cfg.paper_only or not PAPER_ONLY:
        return GuardResult(False, "paper_only constraint")

    if is_kill_switch_set():
        return GuardResult(False, "KILL_SWITCH set")

    if cfg.api_failure_block and ctx.api_recent_failure:
        return GuardResult(False, "recent API failure")

    if ctx.last_data_ts is None:
        return GuardResult(False, "no data timestamp")
    age = (ctx.now_utc - ctx.last_data_ts).total_seconds()
    if age > cfg.stale_data_seconds:
        return GuardResult(False, f"data stale ({age:.0f}s > {cfg.stale_data_seconds}s)")

    if ctx.daily_trade_count >= cfg.max_trades_per_day:
        return GuardResult(False, f"max_trades_per_day reached ({ctx.daily_trade_count})")

    if ctx.daily_realized_pnl_usd <= -cfg.max_daily_loss_usd:
        return GuardResult(False, f"daily loss circuit breaker tripped (realized=${ctx.daily_realized_pnl_usd:.2f})")

    if ctx.open_position_usd + cfg.max_sim_position_usd > cfg.max_sim_position_usd * (cfg.max_trades_per_window + 1):
        return GuardResult(False, f"max_sim_position_usd reached (open=${ctx.open_position_usd:.2f})")

    if abs(ctx.p_up_model - 0.5) < cfg.min_model_confidence - 0.5:
        return GuardResult(False, f"model_confidence below threshold (|{ctx.p_up_model}-0.5|<{cfg.min_model_confidence-0.5})")

    if ctx.edge < cfg.min_edge:
        return GuardResult(False, f"edge {ctx.edge:.4f} < min_edge {cfg.min_edge}")

    return GuardResult(True, "ok")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
