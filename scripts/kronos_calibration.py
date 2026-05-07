"""Walk-forward calibration of the Kronos adapter on saved Binance 1m candles.

For each anchor 5m window in a sample range:
  - Use the 512 1-minute closes ending at the window's *start* as context.
  - Predict the next 5 minutes; compute model P(up) from sample paths.
  - Compare against the actual 5m direction (close at window end vs window start).
  - Score against three naive baselines: majority class, last-direction
    continuation (momentum), mean reversion.

Outputs:
  reports/kronos_calibration.md
  reports/kronos_calibration.json
  reports/kronos_calibration_per_window.csv

This is research/QA — does not place any trade. May take a while on CPU; on
GPU expect ~1s per window with sample_count=8.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from src.kronos.adapter import KronosBTC5mPredictor
from src.utils.env import validate_env
from src.utils.logging import get_logger

LOG = get_logger("scripts.kronos_calibration")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class WindowEval:
    window_start: pd.Timestamp
    window_end: pd.Timestamp
    start_close: float
    end_close: float
    actual_up: int            # 1 if end > start else 0
    p_up_kronos: float
    expected_terminal: float
    terminal_std: float
    p_up_majority: float      # 0.5 + tiny push by sign(prior up rate)
    p_up_momentum: float      # last 5m direction = up?
    p_up_meanrev: float       # 1 - p_up_momentum


def _load_1m(parquet_dir: Path) -> pd.DataFrame:
    files = sorted(parquet_dir.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"no parquet under {parquet_dir}")
    df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    return df.sort_values("timestamp").reset_index(drop=True)


def _build_anchors(df_1m: pd.DataFrame, *, n_windows: int, lookback: int) -> list[pd.Timestamp]:
    """Return the start-of-window timestamps to evaluate. Windows are spaced 5m apart;
    we evaluate the most recent N where we still have `lookback` candles preceding."""
    starts = df_1m[df_1m["timestamp"].dt.minute % 5 == 0]["timestamp"].tolist()
    eligible = [t for t in starts if (df_1m["timestamp"] <= t).sum() >= lookback]
    # we need 5 minutes after t for the actual outcome
    last_ok = df_1m["timestamp"].iloc[-1] - pd.Timedelta(minutes=5)
    eligible = [t for t in eligible if t <= last_ok]
    return eligible[-n_windows:] if n_windows > 0 else eligible


def evaluate_window(
    df_1m: pd.DataFrame,
    *,
    anchor: pd.Timestamp,
    lookback: int,
    predictor: KronosBTC5mPredictor,
    sample_count: int,
    temperature: float,
    top_p: float,
) -> WindowEval:
    """Run Kronos for a single 5m window anchored at `anchor`."""
    ctx_mask = df_1m["timestamp"] <= anchor
    ctx = df_1m.loc[ctx_mask].tail(lookback).copy()
    if len(ctx) < 32:
        raise RuntimeError(f"not enough context for {anchor} (got {len(ctx)})")
    fc = predictor.predict(
        ctx,
        timestamp_col="timestamp",
        horizon_minutes=5,
        sample_count=sample_count,
        temperature=temperature,
        top_p=top_p,
        verbose=False,
    )

    # Outcome: 5m return on the actual data
    end_ts = anchor + pd.Timedelta(minutes=5)
    start_close = float(ctx["close"].iloc[-1])
    out_row = df_1m.loc[df_1m["timestamp"] == end_ts]
    if out_row.empty:
        # Snap to nearest candle within +/- 1 minute (occasional minor gap)
        out_row = df_1m.loc[(df_1m["timestamp"] >= end_ts - pd.Timedelta(minutes=1))
                            & (df_1m["timestamp"] <= end_ts + pd.Timedelta(minutes=1))].head(1)
    if out_row.empty:
        raise RuntimeError(f"no candle at {end_ts} or near it")
    end_close = float(out_row["close"].iloc[0])

    # Naive baselines using only data <= anchor
    last_5m_start = ctx[ctx["timestamp"] == anchor - pd.Timedelta(minutes=5)]
    if last_5m_start.empty:
        last_5m_dir_up = None
    else:
        prev_close = float(last_5m_start["close"].iloc[0])
        last_5m_dir_up = 1 if start_close > prev_close else 0
    p_up_momentum = float(last_5m_dir_up) if last_5m_dir_up is not None else 0.5
    p_up_meanrev = 1.0 - p_up_momentum
    p_up_majority = 0.5

    return WindowEval(
        window_start=anchor,
        window_end=end_ts,
        start_close=start_close,
        end_close=end_close,
        actual_up=int(end_close > start_close),
        p_up_kronos=fc.p_up,
        expected_terminal=fc.expected_terminal,
        terminal_std=fc.terminal_std,
        p_up_majority=p_up_majority,
        p_up_momentum=p_up_momentum,
        p_up_meanrev=p_up_meanrev,
    )


def _accuracy(p: pd.Series, y: pd.Series) -> float:
    return float(((p > 0.5).astype(int) == y).mean())


def _brier(p: pd.Series, y: pd.Series) -> float:
    return float(((p - y) ** 2).mean())


def main() -> int:
    parser = argparse.ArgumentParser(description="Walk-forward Kronos calibration")
    parser.add_argument("--variant", default="kronos-small", choices=["kronos-mini", "kronos-small", "kronos-base"])
    parser.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    parser.add_argument("--samples", type=int, default=8)
    parser.add_argument("--n-windows", type=int, default=50)
    parser.add_argument("--lookback", type=int, default=512)
    parser.add_argument("--temperature", type=float, default=1.0)
    parser.add_argument("--top-p", type=float, default=0.9)
    parser.add_argument("--candles-dir", default=str(PROJECT_ROOT / "data" / "raw" / "binance" / "btcusdt_1m"))
    parser.add_argument("--tokenizer-path", default=None,
                        help="local fine-tuned tokenizer dir (with model.safetensors + config.json)")
    parser.add_argument("--model-path", default=None,
                        help="local fine-tuned predictor dir (with model.safetensors + config.json)")
    parser.add_argument("--test-slice-only", action="store_true",
                        help="restrict the calibration window to the last 15%% of the candles "
                             "(matches configs/kronos_finetune.yaml::data.test_ratio so the model "
                             "never trained or early-stopped on it)")
    parser.add_argument("--report-suffix", default="",
                        help="suffix appended to the report filenames (e.g. '_finetuned')")
    args = parser.parse_args()

    validate_env(PROJECT_ROOT)
    candles_dir = Path(args.candles_dir)
    df_1m = _load_1m(candles_dir)
    if args.test_slice_only:
        n = len(df_1m)
        cut = int(n * 0.85)
        df_1m = df_1m.iloc[cut:].reset_index(drop=True)
        LOG.info("test-slice-only", extra={"trimmed_to": len(df_1m), "cut_at": cut, "from": str(df_1m['timestamp'].iloc[0])})
    LOG.info("calibration data", extra={"rows": len(df_1m), "first": str(df_1m["timestamp"].iloc[0]), "last": str(df_1m["timestamp"].iloc[-1])})

    anchors = _build_anchors(df_1m, n_windows=args.n_windows, lookback=args.lookback)
    LOG.info("calibration anchors", extra={"n": len(anchors), "first": str(anchors[0]) if anchors else None, "last": str(anchors[-1]) if anchors else None})

    LOG.info(
        "instantiating predictor",
        extra={
            "variant": args.variant, "device": args.device,
            "tokenizer_path": args.tokenizer_path, "model_path": args.model_path,
        },
    )
    predictor = KronosBTC5mPredictor(
        variant=args.variant,
        device=args.device,
        tokenizer_path=args.tokenizer_path,
        model_path=args.model_path,
    )

    rows: list[WindowEval] = []
    t0 = time.perf_counter()
    for i, a in enumerate(anchors, 1):
        try:
            row = evaluate_window(
                df_1m,
                anchor=a,
                lookback=args.lookback,
                predictor=predictor,
                sample_count=args.samples,
                temperature=args.temperature,
                top_p=args.top_p,
            )
        except Exception as exc:  # noqa: BLE001
            LOG.warning("window failed", extra={"anchor": str(a), "error": repr(exc)})
            continue
        rows.append(row)
        if i % 10 == 0:
            LOG.info("calibration progress", extra={"done": i, "total": len(anchors), "elapsed_s": round(time.perf_counter() - t0, 1)})

    if not rows:
        LOG.error("no calibration rows produced")
        return 1

    df = pd.DataFrame([
        {
            "window_start": r.window_start,
            "window_end": r.window_end,
            "start_close": r.start_close,
            "end_close": r.end_close,
            "actual_up": r.actual_up,
            "p_up_kronos": r.p_up_kronos,
            "expected_terminal": r.expected_terminal,
            "terminal_std": r.terminal_std,
            "p_up_majority": r.p_up_majority,
            "p_up_momentum": r.p_up_momentum,
            "p_up_meanrev": r.p_up_meanrev,
        }
        for r in rows
    ])
    suffix = args.report_suffix
    csv_path = PROJECT_ROOT / "reports" / f"kronos_calibration_per_window{suffix}.csv"
    df.to_csv(csv_path, index=False)

    summary: dict[str, Any] = {
        "n_windows": int(len(df)),
        "actual_up_rate": float(df["actual_up"].mean()),
        "kronos": {
            "accuracy": _accuracy(df["p_up_kronos"], df["actual_up"]),
            "brier": _brier(df["p_up_kronos"], df["actual_up"]),
            "p_up_mean": float(df["p_up_kronos"].mean()),
            "p_up_std": float(df["p_up_kronos"].std(ddof=0)),
        },
        "majority": {
            "accuracy": _accuracy(df["p_up_majority"], df["actual_up"]),
            "brier": _brier(df["p_up_majority"], df["actual_up"]),
        },
        "momentum": {
            "accuracy": _accuracy(df["p_up_momentum"], df["actual_up"]),
            "brier": _brier(df["p_up_momentum"], df["actual_up"]),
        },
        "mean_reversion": {
            "accuracy": _accuracy(df["p_up_meanrev"], df["actual_up"]),
            "brier": _brier(df["p_up_meanrev"], df["actual_up"]),
        },
        "config": {
            "variant": args.variant,
            "samples": args.samples,
            "lookback": args.lookback,
            "temperature": args.temperature,
            "top_p": args.top_p,
            "candles_first": str(df_1m["timestamp"].iloc[0]),
            "candles_last": str(df_1m["timestamp"].iloc[-1]),
        },
    }
    json_path = PROJECT_ROOT / "reports" / f"kronos_calibration{suffix}.json"
    json_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

    md = []
    md.append("# Kronos walk-forward calibration")
    md.append("")
    md.append(f"- Variant: `{args.variant}` (samples={args.samples}, lookback={args.lookback})")
    md.append(f"- Windows: **{summary['n_windows']}** | actual up-rate: **{summary['actual_up_rate']:.3f}**")
    md.append(f"- Data range: {summary['config']['candles_first']} → {summary['config']['candles_last']}")
    md.append("")
    md.append("## Accuracy & Brier (lower Brier = better)")
    md.append("")
    md.append("| Predictor | Accuracy | Brier |")
    md.append("|---|---:|---:|")
    md.append(f"| **Kronos** | {summary['kronos']['accuracy']:.4f} | {summary['kronos']['brier']:.4f} |")
    md.append(f"| Majority (0.5) | {summary['majority']['accuracy']:.4f} | {summary['majority']['brier']:.4f} |")
    md.append(f"| Momentum (last 5m) | {summary['momentum']['accuracy']:.4f} | {summary['momentum']['brier']:.4f} |")
    md.append(f"| Mean-reversion | {summary['mean_reversion']['accuracy']:.4f} | {summary['mean_reversion']['brier']:.4f} |")
    md.append("")
    md.append("## Kronos P(up) distribution")
    md.append("")
    md.append(f"- mean: {summary['kronos']['p_up_mean']:.3f}")
    md.append(f"- std: {summary['kronos']['p_up_std']:.3f}")
    md.append("")
    md.append("## Reading the result")
    md.append("")
    md.append("- A senior-quant rule of thumb: **a model that doesn't beat the best naive baseline by a clear margin (≥1pp accuracy and lower Brier) is not adding value** — fine-tuning effort should focus on closing that gap.")
    md.append("- Brier score is more robust than accuracy here because the model predicts probabilities, not just direction. Lower is better; 0.25 is the trivial 0.5-everywhere score.")
    md.append("- Sample size is small at {n}; do NOT take a 1-2pp accuracy difference as significant. Re-run on the 180-day fetch once it lands.".format(n=summary['n_windows']))
    md.append("")

    md_path = PROJECT_ROOT / "reports" / f"kronos_calibration{suffix}.md"
    md_path.write_text("\n".join(md), encoding="utf-8")
    print(f"wrote {csv_path}")
    print(f"wrote {json_path}")
    print(f"wrote {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
