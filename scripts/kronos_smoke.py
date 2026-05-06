"""Smoke test for the Kronos adapter.

Loads the last 512 1m BTCUSDT candles from data/raw/binance/btcusdt_1m/, runs a
single forecast for the next 5 minutes with sample_count=8, and prints the
resulting P(up), expected terminal, and per-sample summary.

This is a research/QA script — does not place any trade.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from src.kronos.adapter import KronosBTC5mPredictor, load_btc1m_window
from src.utils.env import validate_env
from src.utils.logging import get_logger

LOG = get_logger("scripts.kronos_smoke")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser(description="Kronos adapter smoke test")
    parser.add_argument("--variant", default="kronos-small", choices=["kronos-mini", "kronos-small", "kronos-base"])
    parser.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    parser.add_argument("--horizon", type=int, default=5)
    parser.add_argument("--samples", type=int, default=8)
    parser.add_argument("--temperature", type=float, default=1.0)
    parser.add_argument("--top-p", type=float, default=0.9)
    parser.add_argument("--lookback", type=int, default=512)
    parser.add_argument("--candles-dir", default=str(PROJECT_ROOT / "data" / "raw" / "binance" / "btcusdt_1m"))
    args = parser.parse_args()

    validate_env(PROJECT_ROOT)

    LOG.info("loading 1m candles", extra={"dir": args.candles_dir, "last_n": args.lookback})
    candles = load_btc1m_window(args.candles_dir, last_n=args.lookback)
    LOG.info(
        "candle window",
        extra={
            "rows": len(candles),
            "first_ts": str(candles["timestamp"].iloc[0]),
            "last_ts": str(candles["timestamp"].iloc[-1]),
            "last_close": float(candles["close"].iloc[-1]),
        },
    )

    LOG.info("instantiating predictor", extra={"variant": args.variant, "device": args.device})
    t0 = time.perf_counter()
    predictor = KronosBTC5mPredictor(variant=args.variant, device=args.device)
    LOG.info("predictor ready", extra={"setup_seconds": round(time.perf_counter() - t0, 2)})

    t0 = time.perf_counter()
    forecast = predictor.predict(
        candles,
        horizon_minutes=args.horizon,
        sample_count=args.samples,
        temperature=args.temperature,
        top_p=args.top_p,
        verbose=False,
    )
    elapsed = time.perf_counter() - t0

    print()
    print(f"  variant: {args.variant}")
    print(f"  device:  {predictor.device}")
    print(f"  horizon: {args.horizon} min   samples: {forecast.sample_count}")
    print(f"  start close:        ${forecast.start_close:,.2f}")
    print(f"  expected terminal:  ${forecast.expected_terminal:,.2f}")
    print(f"  predicted return:   {(forecast.expected_terminal/forecast.start_close - 1) * 1e4:+.2f} bps")
    print(f"  P(up):              {forecast.p_up:.3f}")
    print(f"  terminal std:       ${forecast.terminal_std:,.2f}")
    print(f"  sample range:       ${forecast.sample_terminals.min():,.2f} – ${forecast.sample_terminals.max():,.2f}")
    print(f"  inference time:     {elapsed:.2f}s ({elapsed/forecast.sample_count*1000:.0f} ms/sample)")
    print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
