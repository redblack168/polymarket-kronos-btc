"""CLI: pull Binance BTC/USDT klines (1m + 5m by default) and write parquet.

Usage:
  uv run python scripts/fetch_binance_btc_5m.py --lookback-days 7
  uv run python scripts/fetch_binance_btc_5m.py --lookback-days 180 --intervals 1m,5m
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.data.binance import (
    BinanceClient,
    make_plan,
    validate,
    write_partitioned,
)
from src.utils.config import load_config
from src.utils.env import validate_env
from src.utils.logging import get_logger

LOG = get_logger("scripts.fetch_binance")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch Binance BTC/USDT klines")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "configs" / "default.yaml"))
    parser.add_argument("--symbol", default=None, help="override symbol (default: from config)")
    parser.add_argument(
        "--intervals",
        default=None,
        help="comma-separated intervals (default: from config, e.g. 1m,5m)",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=None,
        help="override lookback days (default: from config)",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help="override output dir (default: paths.data_raw + 'binance')",
    )
    args = parser.parse_args()

    validate_env(PROJECT_ROOT)
    cfg = load_config(args.config)

    symbol = args.symbol or cfg.binance.symbol
    intervals = (
        [s.strip() for s in args.intervals.split(",") if s.strip()]
        if args.intervals
        else list(cfg.binance.intervals)
    )
    lookback_days = args.lookback_days or cfg.binance.lookback_days
    out_dir = Path(args.out_dir) if args.out_dir else PROJECT_ROOT / cfg.paths.data_raw / "binance"
    gap_dir = PROJECT_ROOT / cfg.paths.reports / "binance_gaps"

    LOG.info(
        "binance fetch start",
        extra={"symbol": symbol, "intervals": intervals, "lookback_days": lookback_days, "out_dir": str(out_dir)},
    )

    import os
    binance_base = os.environ.get("BINANCE_BASE_URL", "https://api.binance.com")

    failures: list[str] = []
    with BinanceClient(base_url=binance_base) as client:
        for interval in intervals:
            plan = make_plan(symbol, interval, lookback_days)
            df = client.fetch_plan(plan)
            report = validate(df, symbol=symbol, interval=interval, gap_csv_dir=gap_dir)
            written = write_partitioned(df, out_dir, symbol=symbol, interval=interval)
            LOG.info(
                "binance fetch result",
                extra={
                    "symbol": symbol,
                    "interval": interval,
                    "rows": report.rows,
                    "duplicates": report.duplicates,
                    "gaps": report.gaps,
                    "ohlc_violations": report.ohlc_violations,
                    "negative_volume": report.negative_volume,
                    "first_ts": str(report.first_ts) if report.first_ts is not None else None,
                    "last_ts": str(report.last_ts) if report.last_ts is not None else None,
                    "files_written": [str(p) for p in written],
                },
            )
            if not report.ok:
                failures.append(f"{symbol} {interval}: {report}")

    if failures:
        for line in failures:
            LOG.error("binance validator failure: %s", line)
        return 1
    LOG.info("binance fetch complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
