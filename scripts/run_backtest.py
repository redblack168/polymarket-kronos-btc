"""CLI entrypoint for the BTC 5m Polymarket backtest.

Default model: zero-shot Kronos via the project adapter. Override with
`--model coin-flip` (constant 0.5), `--model perfect-foresight`, or `--model momentum`
for sanity baselines.

Outputs:
  reports/backtest_summary.md
  reports/backtest_trades.csv
  reports/backtest_equity.csv
  reports/backtest_summary.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from src.backtest.engine import ModelPredictor, run_backtest
from src.utils.config import load_config
from src.utils.env import validate_env
from src.utils.logging import get_logger

LOG = get_logger("scripts.backtest")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Lightweight baseline models for engine sanity (no external deps)
# ---------------------------------------------------------------------------


class CoinFlipModel:
    def p_up(self, candles_1m: pd.DataFrame, *, anchor_ts: pd.Timestamp) -> float:  # noqa: D401
        return 0.5


class MomentumModel:
    """Predict P(up) = 0.5 + 0.1 if last 5m close > prior 5m close, else - 0.1."""

    def p_up(self, candles_1m: pd.DataFrame, *, anchor_ts: pd.Timestamp) -> float:
        if len(candles_1m) < 6:
            return 0.5
        last = float(candles_1m["close"].iloc[-1])
        prev = float(candles_1m["close"].iloc[-6])
        return 0.6 if last > prev else 0.4


class MeanRevModel:
    def p_up(self, candles_1m: pd.DataFrame, *, anchor_ts: pd.Timestamp) -> float:
        if len(candles_1m) < 6:
            return 0.5
        last = float(candles_1m["close"].iloc[-1])
        prev = float(candles_1m["close"].iloc[-6])
        return 0.4 if last > prev else 0.6


class PerfectForesightModel:
    """Cheats: looks 5 minutes into the future. Useful as an upper bound only."""

    def __init__(self, candles_1m: pd.DataFrame) -> None:
        self._df = candles_1m.set_index("timestamp")["close"]

    def p_up(self, candles_1m: pd.DataFrame, *, anchor_ts: pd.Timestamp) -> float:
        anchor = pd.Timestamp(anchor_ts).tz_convert("UTC")
        future = anchor + pd.Timedelta(minutes=5)
        # find last index <= anchor and <= future
        try:
            now_close = float(self._df.loc[:anchor].iloc[-1])
            future_close = float(self._df.loc[:future].iloc[-1])
        except (KeyError, IndexError):
            return 0.5
        return 1.0 if future_close > now_close else 0.0


class KronosBacktestModel:
    """Adapter from the Kronos predictor to the engine's ModelPredictor protocol."""

    def __init__(
        self,
        variant: str,
        sample_count: int = 8,
        device: str = "auto",
        tokenizer_path: str | None = None,
        model_path: str | None = None,
        horizon_minutes: int = 5,
    ) -> None:
        from src.kronos.adapter import KronosBTC5mPredictor
        self.predictor = KronosBTC5mPredictor(
            variant=variant,
            device=device,
            tokenizer_path=tokenizer_path,
            model_path=model_path,
        )
        self.sample_count = sample_count
        self.horizon_minutes = horizon_minutes

    def p_up(self, candles_1m: pd.DataFrame, *, anchor_ts: pd.Timestamp) -> float:
        fc = self.predictor.predict(
            candles_1m,
            timestamp_col="timestamp",
            horizon_minutes=self.horizon_minutes,
            sample_count=self.sample_count,
            verbose=False,
        )
        return float(fc.p_up)


def _build_model(
    name: str,
    candles_1m: pd.DataFrame,
    *,
    kronos_variant: str,
    kronos_samples: int,
    kronos_device: str,
    kronos_tokenizer_path: str | None,
    kronos_model_path: str | None,
    kronos_horizon: int,
) -> ModelPredictor:
    if name == "coin-flip":
        return CoinFlipModel()
    if name == "momentum":
        return MomentumModel()
    if name == "mean-rev":
        return MeanRevModel()
    if name == "perfect-foresight":
        return PerfectForesightModel(candles_1m)
    if name == "kronos":
        return KronosBacktestModel(
            kronos_variant,
            sample_count=kronos_samples,
            device=kronos_device,
            tokenizer_path=kronos_tokenizer_path,
            model_path=kronos_model_path,
            horizon_minutes=kronos_horizon,
        )
    raise ValueError(f"unknown --model {name!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the BTC 5m Polymarket backtest")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "configs" / "backtest.yaml"))
    parser.add_argument("--aligned", default=str(PROJECT_ROOT / "data" / "processed" / "btc5m_polymarket_aligned.parquet"))
    parser.add_argument("--candles-dir", default=str(PROJECT_ROOT / "data" / "raw" / "binance" / "btcusdt_1m"))
    parser.add_argument("--token-history-dir", default=str(PROJECT_ROOT / "data" / "raw" / "polymarket" / "btc5m_token_history"))
    parser.add_argument("--model", default="coin-flip",
                        choices=["coin-flip", "momentum", "mean-rev", "perfect-foresight", "kronos"])
    parser.add_argument("--kronos-variant", default="kronos-small",
                        choices=["kronos-mini", "kronos-small", "kronos-base"])
    parser.add_argument("--kronos-samples", type=int, default=8)
    parser.add_argument("--kronos-device", default="auto", choices=["auto", "cuda", "cpu"])
    parser.add_argument("--kronos-tokenizer-path", default=None,
                        help="local fine-tuned tokenizer dir (omit to use HF Hub variant)")
    parser.add_argument("--kronos-model-path", default=None,
                        help="local fine-tuned predictor dir (omit to use HF Hub variant)")
    parser.add_argument("--kronos-horizon", type=int, default=5,
                        help="prediction horizon in 1m bars (5 for 5m markets, 15 for 15m)")
    parser.add_argument("--report-suffix", default="",
                        help="suffix appended to report filenames (e.g. '_finetuned')")
    parser.add_argument("--size-usd", type=float, default=10.0)
    parser.add_argument("--start-balance", type=float, default=1000.0)
    parser.add_argument("--include-open", action="store_true",
                        help="also backtest open (unresolved) windows; default closed-only")
    parser.add_argument("--override-min-edge", type=float, default=None)
    parser.add_argument("--override-tp", type=float, default=None,
                        help="override intra_window.tp_token_move")
    parser.add_argument("--override-sl", type=float, default=None,
                        help="override intra_window.sl_token_move")
    parser.add_argument("--override-time-stop", type=int, default=None,
                        help="override intra_window.time_stop_seconds (e.g. 99999 to disable)")
    parser.add_argument("--override-edge-collapse", type=float, default=None,
                        help="override intra_window.edge_collapse_threshold (e.g. -1 to disable)")
    parser.add_argument("--override-slippage-bps", type=int, default=None,
                        help="override backtest.slippage_bps (real Polymarket spread is ~200 bps)")
    args = parser.parse_args()

    validate_env(PROJECT_ROOT)
    cfg = load_config(args.config)
    if cfg.backtest is None:
        LOG.error("config missing 'backtest' block: %s", args.config)
        return 2

    aligned_path = Path(args.aligned)
    if not aligned_path.exists():
        LOG.error("aligned parquet missing: %s — run `make align` first", aligned_path)
        return 3

    aligned = pd.read_parquet(aligned_path)
    LOG.info("aligned loaded", extra={"rows": len(aligned), "closed": int(aligned["closed"].sum())})

    candles_1m = pd.concat([pd.read_parquet(p) for p in sorted(Path(args.candles_dir).glob("*.parquet"))],
                           ignore_index=True).sort_values("timestamp").reset_index(drop=True)

    model = _build_model(
        args.model,
        candles_1m,
        kronos_variant=args.kronos_variant,
        kronos_samples=args.kronos_samples,
        kronos_device=args.kronos_device,
        kronos_tokenizer_path=args.kronos_tokenizer_path,
        kronos_model_path=args.kronos_model_path,
        kronos_horizon=args.kronos_horizon,
    )

    intra = cfg.backtest.intra_window
    intra_overrides: dict[str, object] = {}
    if args.override_tp is not None:
        intra_overrides["tp_token_move"] = args.override_tp
    if args.override_sl is not None:
        intra_overrides["sl_token_move"] = args.override_sl
    if args.override_time_stop is not None:
        intra_overrides["time_stop_seconds"] = args.override_time_stop
    if args.override_edge_collapse is not None:
        intra_overrides["edge_collapse_threshold"] = args.override_edge_collapse
    if intra_overrides:
        intra = intra.model_copy(update=intra_overrides)
    min_edge = args.override_min_edge if args.override_min_edge is not None else cfg.backtest.min_edge

    result = run_backtest(
        aligned=aligned,
        candles_1m_dir=Path(args.candles_dir),
        token_history_dir=Path(args.token_history_dir),
        model=model,
        intra=intra,
        min_edge=min_edge,
        no_trade_zone=cfg.backtest.no_trade_zone,
        slippage_bps=args.override_slippage_bps if args.override_slippage_bps is not None else cfg.backtest.slippage_bps,
        fees_bps=cfg.backtest.fees.polymarket_taker_bps,
        size_usd=args.size_usd,
        start_balance=args.start_balance,
        only_closed=not args.include_open,
    )

    reports_dir = PROJECT_ROOT / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    suf = args.report_suffix
    trades_csv = reports_dir / f"backtest_trades{suf}.csv"
    equity_csv = reports_dir / f"backtest_equity{suf}.csv"
    summary_json = reports_dir / f"backtest_summary{suf}.json"
    summary_md = reports_dir / f"backtest_summary{suf}.md"

    result.trades.to_csv(trades_csv, index=False)
    result.equity.to_csv(equity_csv, index=False)
    summary_json.write_text(json.dumps({**result.summary, "model": args.model}, default=str, indent=2))

    md = []
    md.append("# Backtest summary")
    md.append("")
    md.append(f"- Model: `{args.model}`" + (f" (variant={args.kronos_variant}, samples={args.kronos_samples})" if args.model == "kronos" else ""))
    md.append(f"- Aligned windows used: {result.summary['n_windows']} (only_closed={not args.include_open})")
    md.append(f"- Trades: **{result.summary['n_trades']}**")
    md.append(f"- Win rate: **{result.summary['win_rate']:.4f}** (NaN if 0 trades)")
    md.append(f"- Total PnL: **${result.summary['total_pnl_usd']:.4f}**")
    md.append(f"- Avg PnL / trade: ${result.summary['avg_pnl_usd']:.4f}")
    md.append(f"- Sharpe-like (mean/std): {result.summary['sharpe_like']:.4f}")
    md.append(f"- Max drawdown: ${result.summary['max_drawdown_usd']:.4f} ({result.summary['max_drawdown_pct']*100 if isinstance(result.summary['max_drawdown_pct'], (int, float)) else float('nan'):.2f}%)")
    md.append(f"- Ending equity: ${result.summary['ending_equity_usd']:.4f} (start ${args.start_balance:.2f})")
    md.append(f"- Exit reasons: {result.summary['exit_reason_breakdown'] or '(none)'}")
    md.append("")
    md.append("## Strategy parameters")
    md.append("")
    md.append(f"- min_edge: {cfg.backtest.min_edge}")
    md.append(f"- no_trade_zone: {cfg.backtest.no_trade_zone}")
    md.append(f"- slippage_bps: {cfg.backtest.slippage_bps}")
    md.append(f"- fees_bps: {cfg.backtest.fees.polymarket_taker_bps}")
    md.append(f"- TP / SL token move: {cfg.backtest.intra_window.tp_token_move} / {cfg.backtest.intra_window.sl_token_move}")
    md.append(f"- time_stop_seconds: {cfg.backtest.intra_window.time_stop_seconds}")
    md.append(f"- decision_interval_seconds: {cfg.backtest.intra_window.decision_interval_seconds}")
    md.append(f"- max_trades_per_window: {cfg.backtest.intra_window.max_trades_per_window}")
    md.append("")
    md.append("## Outputs")
    md.append("")
    md.append(f"- Trades CSV: `{trades_csv.relative_to(PROJECT_ROOT)}`")
    md.append(f"- Equity CSV: `{equity_csv.relative_to(PROJECT_ROOT)}`")
    md.append(f"- Summary JSON: `{summary_json.relative_to(PROJECT_ROOT)}`")
    summary_md.write_text("\n".join(md), encoding="utf-8")

    LOG.info("backtest reports written", extra={"summary_md": str(summary_md)})
    return 0


if __name__ == "__main__":
    sys.exit(main())
