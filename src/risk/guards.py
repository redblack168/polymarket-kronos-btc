"""Hard safety guards. Phase 0 ships paper-only assertion + kill switch.
The full guard suite (max position, daily loss, stale-data, etc.) lands in P10.
"""

from __future__ import annotations

import os

# Compile-time invariant. Flipping this requires a code change AND env change.
PAPER_ONLY: bool = True


class PaperOnlyViolation(RuntimeError):
    """Raised when a code path that could place a real order is reached."""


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
    """Reads the kill-switch env var on demand. Cheap to call every loop iteration."""

    def __init__(self, env_var: str = "KILL_SWITCH") -> None:
        self.env_var = env_var

    def is_set(self) -> bool:
        return os.environ.get(self.env_var, "0").lower() in {"1", "true", "yes"}


def is_kill_switch_set(env_var: str = "KILL_SWITCH") -> bool:
    return KillSwitch(env_var).is_set()
