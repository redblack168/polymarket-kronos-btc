"""CLI entrypoint for the paper-trading bot.

Default behaviour is **dry-run-friendly**:
  - No live execution path exists (CLOBClient is read_only-only)
  - assert_paper_environment() runs at startup
  - --max-ticks defaults to 1 (one decision tick, then exit) so a typo doesn't
    accidentally start an infinite loop
  - --loop is required for an actual continuous run

Examples:
  uv run python scripts/run_paper_bot.py --max-ticks 1                  # smoke
  uv run python scripts/run_paper_bot.py --loop --max-ticks 60          # 60 ticks
  uv run python scripts/run_paper_bot.py --loop                         # forever (use kill switch to halt)
  KILL_SWITCH=1 uv run python scripts/run_paper_bot.py --loop           # exits immediately
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.paper.kronos_paper_bot import KronosPaperBot, ModelPredictor, PaperBotCfg, TradeLifecycleCfg
from src.risk.guards import RiskCfg, assert_paper_environment
from src.utils.config import load_config
from src.utils.env import validate_env
from src.utils.logging import get_logger

LOG = get_logger("scripts.paper_bot")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


class _KronosForBot:
    """Adapter that exposes p_up(candles, anchor_ts, horizon_minutes) for the bot."""

    def __init__(
        self,
        variant: str,
        device: str,
        sample_count: int,
        tokenizer_path: str | None,
        model_path: str | None,
    ) -> None:
        from src.kronos.adapter import KronosBTC5mPredictor
        self.predictor = KronosBTC5mPredictor(
            variant=variant, device=device,
            tokenizer_path=tokenizer_path, model_path=model_path,
        )
        self.sample_count = sample_count

    def p_up(self, candles_1m, *, anchor_ts, horizon_minutes: int) -> float:
        fc = self.predictor.predict(
            candles_1m, timestamp_col="timestamp",
            horizon_minutes=horizon_minutes, sample_count=self.sample_count,
            verbose=False,
        )
        return float(fc.p_up)


class _MeanRevForBot:
    """Deterministic mean-reversion baseline. Won the OOS comparison.

    Predicts P(up) = 0.6 if last 5 1m bars closed lower than the 5 before that,
    else 0.4. No fitted parameters; no GPU; runs in microseconds.
    """

    def p_up(self, candles_1m, *, anchor_ts, horizon_minutes: int) -> float:
        if len(candles_1m) < 11:
            return 0.5
        last = float(candles_1m["close"].iloc[-1])
        prev = float(candles_1m["close"].iloc[-6])
        return 0.6 if last < prev else 0.4


def main() -> int:
    parser = argparse.ArgumentParser(description="Paper-trading bot (paper-only, no live execution)")
    parser.add_argument("--paper-config", default=str(PROJECT_ROOT / "configs" / "paper.yaml"))
    parser.add_argument("--timeframe", default="15m", choices=["5m", "15m"])
    parser.add_argument("--model", default="mean-rev", choices=["mean-rev", "kronos"],
                        help="mean-rev (production default — won OOS) or kronos (fine-tuned predictor)")
    parser.add_argument("--decision-interval-seconds", type=int, default=60)
    parser.add_argument("--horizon-minutes", type=int, default=15,
                        help="model prediction horizon in 1m bars (15 for 15m markets)")
    parser.add_argument("--size-usd", type=float, default=10.0)
    parser.add_argument("--kronos-variant", default="kronos-small",
                        choices=["kronos-mini", "kronos-small", "kronos-base"])
    parser.add_argument("--kronos-tokenizer-path",
                        default="checkpoints/kronos_btc5m/btcusdt_1m_15m_horizon/tokenizer/best_model")
    parser.add_argument("--kronos-model-path",
                        default="checkpoints/kronos_btc5m/btcusdt_1m_15m_horizon/basemodel/best_model")
    parser.add_argument("--kronos-device", default="auto", choices=["auto", "cuda", "cpu"])
    parser.add_argument("--kronos-samples", type=int, default=2)
    parser.add_argument("--max-ticks", type=int, default=1,
                        help="default 1 (smoke). use --loop for continuous run.")
    parser.add_argument("--loop", action="store_true", help="ignore --max-ticks default; loop forever")
    args = parser.parse_args()

    validate_env(PROJECT_ROOT)
    assert_paper_environment()  # belt-and-braces

    cfg_loaded = load_config(args.paper_config)
    if cfg_loaded.paper is None:
        LOG.error("config missing 'paper' block: %s", args.paper_config)
        return 2

    paper = cfg_loaded.paper
    risk = RiskCfg(
        paper_only=cfg_loaded.risk.paper_only,
        max_trades_per_day=paper.max_trades_per_day,
        max_trades_per_window=paper.max_trades_per_window,
        max_sim_position_usd=paper.max_sim_position_usd,
        max_daily_loss_usd=paper.max_daily_loss_usd,
        min_edge=paper.min_edge,
        min_model_confidence=cfg_loaded.risk.min_model_confidence,
        stale_data_seconds=cfg_loaded.risk.stale_data_seconds,
        api_failure_block=True,
    )

    lifecycle_cfg = paper.trade_lifecycle
    bot_cfg = PaperBotCfg(
        timeframe=args.timeframe,
        series_window_seconds=900 if args.timeframe == "15m" else 300,
        decision_interval_seconds=args.decision_interval_seconds,
        horizon_minutes=args.horizon_minutes,
        no_trade_zone=cfg_loaded.cadence.decision_interval_seconds * 0 + 0.02,  # default
        slippage_bps=100,  # one-side spread (real Polymarket = ~200 bps round-trip)
        fees_bps=0,
        size_usd=args.size_usd,
        state_db=paper.state_db,
        decision_log=paper.decision_log,
        trade_log=paper.trade_log,
        risk=risk,
        lifecycle=TradeLifecycleCfg(
            tp_token_move=lifecycle_cfg.tp_token_move,    # None means TP disabled (bot honours)
            sl_token_move=lifecycle_cfg.sl_token_move,    # None means SL disabled (bot honours)
            time_stop_seconds=lifecycle_cfg.time_stop_seconds,
            edge_collapse_threshold=lifecycle_cfg.edge_collapse_threshold,
            min_hold_seconds=lifecycle_cfg.min_hold_seconds,
            re_entry_blocked=lifecycle_cfg.re_entry_blocked,
        ),
    )

    LOG.info("starting paper bot", extra={
        "model": args.model,
        "timeframe": args.timeframe, "horizon_minutes": args.horizon_minutes,
        "decision_interval_seconds": args.decision_interval_seconds,
        "size_usd": args.size_usd, "max_ticks": None if args.loop else args.max_ticks,
        "kronos_model_path": args.kronos_model_path if args.model == "kronos" else None,
    })

    model: ModelPredictor
    if args.model == "mean-rev":
        model = _MeanRevForBot()
    else:
        model = _KronosForBot(
            variant=args.kronos_variant,
            device=args.kronos_device,
            sample_count=args.kronos_samples,
            tokenizer_path=args.kronos_tokenizer_path,
            model_path=args.kronos_model_path,
        )

    bot = KronosPaperBot(bot_cfg, model)
    try:
        n = bot.run(max_ticks=None if args.loop else args.max_ticks)
        LOG.info("paper bot exit", extra={"ticks": n})
    finally:
        bot.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
