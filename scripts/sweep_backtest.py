"""Hyperparameter sweep over the backtest engine.

Sweeps a 3D grid (min_edge × sl_token_move × tp_token_move) for one or more
models. Same aligned data + 1m candles for all cells, so results are
directly comparable. Used to:

  - Find the most profitable strategy parameters for our current weights.
  - Sanity-check that the optimal cell isn't extreme (overfitting risk
    on a small backtest sample).
  - Compare model-vs-baseline at matched settings.

Outputs:
  reports/sweep_results.md     — pivot tables, top cells, comments
  reports/sweep_results.csv    — raw grid for scripting downstream

This script runs the backtest in-process per cell to avoid python startup
overhead — much faster than 36 subprocess invocations.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from src.backtest.engine import ModelPredictor, run_backtest
from src.utils.config import (
    BacktestIntraWindowCfg,
    load_config,
)
from src.utils.env import validate_env
from src.utils.logging import get_logger

LOG = get_logger("scripts.sweep")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _build_intra(base: BacktestIntraWindowCfg, *, tp: float, sl: float) -> BacktestIntraWindowCfg:
    return base.model_copy(update={"tp_token_move": tp, "sl_token_move": sl})


def _make_model(name: str, *, candles_1m: pd.DataFrame, kronos_kwargs: dict) -> ModelPredictor:
    # Local import so the script doesn't pull in torch unless --models includes kronos.
    # Use importlib to avoid mypy seeing scripts/ as a package on top of itself.
    import importlib
    rb = importlib.import_module("run_backtest") if "scripts" not in __name__ else importlib.import_module("scripts.run_backtest")
    CoinFlipModel = rb.CoinFlipModel
    MeanRevModel = rb.MeanRevModel
    MomentumModel = rb.MomentumModel
    PerfectForesightModel = rb.PerfectForesightModel
    KronosBacktestModel = rb.KronosBacktestModel
    if name == "coin-flip":
        return CoinFlipModel()
    if name == "momentum":
        return MomentumModel()
    if name == "mean-rev":
        return MeanRevModel()
    if name == "perfect-foresight":
        return PerfectForesightModel(candles_1m)
    if name == "kronos":
        return KronosBacktestModel(**kronos_kwargs)
    raise ValueError(f"unknown model {name!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Hyperparameter sweep on the backtest engine")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "configs" / "backtest.yaml"))
    parser.add_argument("--aligned", default=str(PROJECT_ROOT / "data" / "processed" / "btc5m_polymarket_aligned.parquet"))
    parser.add_argument("--candles-dir", default=str(PROJECT_ROOT / "data" / "raw" / "binance" / "btcusdt_1m"))
    parser.add_argument("--token-history-dir", default=str(PROJECT_ROOT / "data" / "raw" / "polymarket" / "btc5m_token_history"))
    parser.add_argument("--models", default="mean-rev,kronos",
                        help="comma-sep list — coin-flip, momentum, mean-rev, perfect-foresight, kronos")
    parser.add_argument("--min-edge", default="0.05,0.08,0.10")
    parser.add_argument("--tp", default="0.05,0.08")
    parser.add_argument("--sl", default="0.10,0.15,0.20")
    parser.add_argument("--size-usd", type=float, default=10.0)
    parser.add_argument("--start-balance", type=float, default=1000.0)
    parser.add_argument("--kronos-tokenizer-path", default="checkpoints/kronos_btc5m/btcusdt_1m_5m_horizon/tokenizer/best_model")
    parser.add_argument("--kronos-model-path", default="checkpoints/kronos_btc5m/btcusdt_1m_5m_horizon/basemodel/best_model")
    parser.add_argument("--kronos-variant", default="kronos-small")
    parser.add_argument("--kronos-samples", type=int, default=4)
    parser.add_argument("--kronos-device", default="auto")
    parser.add_argument("--kronos-horizon", type=int, default=5)
    parser.add_argument("--report-suffix", default="",
                        help="suffix appended to reports/sweep_results{,.csv,.md}")
    args = parser.parse_args()

    validate_env(PROJECT_ROOT)
    cfg = load_config(args.config)
    if cfg.backtest is None:
        LOG.error("config missing 'backtest' block")
        return 2

    aligned_path = Path(args.aligned)
    if not aligned_path.exists():
        LOG.error("aligned parquet missing — run `make align` first: %s", aligned_path)
        return 3

    aligned = pd.read_parquet(aligned_path)
    candles_1m = pd.concat([pd.read_parquet(p) for p in sorted(Path(args.candles_dir).glob("*.parquet"))], ignore_index=True)
    candles_1m = candles_1m.sort_values("timestamp").reset_index(drop=True)
    LOG.info("sweep start", extra={"aligned": int(len(aligned)), "1m_rows": int(len(candles_1m))})

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    edges = [float(x) for x in args.min_edge.split(",")]
    tps = [float(x) for x in args.tp.split(",")]
    sls = [float(x) for x in args.sl.split(",")]

    kronos_kwargs = dict(
        variant=args.kronos_variant,
        sample_count=args.kronos_samples,
        device=args.kronos_device,
        tokenizer_path=args.kronos_tokenizer_path,
        model_path=args.kronos_model_path,
        horizon_minutes=args.kronos_horizon,
    )

    rows = []
    for model_name in models:
        LOG.info("model", extra={"model_name": model_name})
        model = _make_model(model_name, candles_1m=candles_1m, kronos_kwargs=kronos_kwargs)
        for edge in edges:
            for tp in tps:
                for sl in sls:
                    intra = _build_intra(cfg.backtest.intra_window, tp=tp, sl=sl)
                    res = run_backtest(
                        aligned=aligned,
                        candles_1m_dir=Path(args.candles_dir),
                        token_history_dir=Path(args.token_history_dir),
                        model=model,
                        intra=intra,
                        min_edge=edge,
                        no_trade_zone=cfg.backtest.no_trade_zone,
                        slippage_bps=cfg.backtest.slippage_bps,
                        fees_bps=cfg.backtest.fees.polymarket_taker_bps,
                        size_usd=args.size_usd,
                        start_balance=args.start_balance,
                        only_closed=True,
                    )
                    rows.append({
                        "model": model_name,
                        "min_edge": edge,
                        "tp": tp,
                        "sl": sl,
                        "n_trades": res.summary["n_trades"],
                        "win_rate": res.summary["win_rate"],
                        "total_pnl_usd": res.summary["total_pnl_usd"],
                        "avg_pnl_usd": res.summary["avg_pnl_usd"],
                        "max_dd_usd": res.summary["max_drawdown_usd"],
                        "sharpe_like": res.summary["sharpe_like"],
                        "exit_reason_breakdown": res.summary["exit_reason_breakdown"],
                    })

    df = pd.DataFrame(rows).sort_values(["model", "total_pnl_usd"], ascending=[True, False])
    suf = args.report_suffix
    csv_path = PROJECT_ROOT / "reports" / f"sweep_results{suf}.csv"
    df.to_csv(csv_path, index=False)

    md = []
    md.append("# Hyperparameter sweep — backtest results")
    md.append("")
    md.append(f"- Aligned windows: {int(len(aligned))} ({int(aligned['closed'].sum())} closed)")
    md.append(f"- Models: `{', '.join(models)}`")
    md.append(f"- min_edge × tp × sl = {len(edges)} × {len(tps)} × {len(sls)} = {len(edges)*len(tps)*len(sls)} cells per model")
    md.append("")
    for model_name in models:
        sub = df[df["model"] == model_name]
        md.append(f"## {model_name}")
        md.append("")
        md.append("Top-5 cells by total PnL:")
        md.append("")
        md.append("| min_edge | tp | sl | trades | win | pnl | dd | exits |")
        md.append("|---:|---:|---:|---:|---:|---:|---:|---|")
        for _, r in sub.head(5).iterrows():
            md.append(f"| {r['min_edge']:.3f} | {r['tp']:.3f} | {r['sl']:.3f} | {int(r['n_trades'])} | {r['win_rate']:.3f} | ${r['total_pnl_usd']:.2f} | ${r['max_dd_usd']:.2f} | {r['exit_reason_breakdown']} |")
        md.append("")
        md.append("Bottom-3 cells:")
        md.append("")
        md.append("| min_edge | tp | sl | trades | win | pnl | dd |")
        md.append("|---:|---:|---:|---:|---:|---:|---:|")
        for _, r in sub.tail(3).iterrows():
            md.append(f"| {r['min_edge']:.3f} | {r['tp']:.3f} | {r['sl']:.3f} | {int(r['n_trades'])} | {r['win_rate']:.3f} | ${r['total_pnl_usd']:.2f} | ${r['max_dd_usd']:.2f} |")
        md.append("")
        # Quick stats
        md.append(f"- Cells profitable (PnL > 0): {int((sub['total_pnl_usd'] > 0).sum())} / {len(sub)}")
        md.append(f"- Median PnL across grid: ${sub['total_pnl_usd'].median():.2f}")
        md.append(f"- Median trades per cell: {int(sub['n_trades'].median())}")
        md.append("")
    md.append("## Senior-quant notes")
    md.append("")
    md.append("- A cell that wins big with N=2 trades is overfit, not signal. Look at trades count alongside PnL.")
    md.append("- If the same (tp, sl) ranking shows up across BOTH models, that's a strategy-level finding (not model-specific).")
    md.append("- The sample is 30 closed windows on the smoke fetch — re-run after a richer Polymarket pull.")
    md.append("")

    md_path = PROJECT_ROOT / "reports" / f"sweep_results{suf}.md"
    md_path.write_text("\n".join(md), encoding="utf-8")
    LOG.info("sweep done", extra={"csv": str(csv_path), "md": str(md_path), "cells": len(rows)})
    print(f"wrote {csv_path}")
    print(f"wrote {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
