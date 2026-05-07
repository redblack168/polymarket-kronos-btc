"""CLI: build the BTC 5m aligned table from Binance + Polymarket inputs."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.data.align import AlignmentPaths, align
from src.utils.env import validate_env
from src.utils.logging import get_logger

LOG = get_logger("scripts.align")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser(description="Align Binance + Polymarket BTC up/down markets (any timeframe)")
    parser.add_argument("--timeframe", default="5m", choices=["5m", "15m"])
    parser.add_argument("--binance-1m-dir", default=str(PROJECT_ROOT / "data" / "raw" / "binance" / "btcusdt_1m"))
    parser.add_argument("--binance-window-dir", default=None,
                        help="dir of Binance bars matching the Polymarket window length (default: btcusdt_<timeframe>)")
    parser.add_argument("--polymarket-jsonl", default=None,
                        help="default: data/raw/polymarket/btc<timeframe>_markets.jsonl")
    parser.add_argument("--output", default=None,
                        help="default: data/processed/btc<timeframe>_polymarket_aligned.parquet")
    args = parser.parse_args()

    validate_env(PROJECT_ROOT)
    tf = args.timeframe
    bar_dir = Path(args.binance_window_dir or PROJECT_ROOT / "data" / "raw" / "binance" / f"btcusdt_{tf}")
    pm_jsonl = Path(args.polymarket_jsonl or PROJECT_ROOT / "data" / "raw" / "polymarket" / f"btc{tf}_markets.jsonl")
    out_parquet = Path(args.output or PROJECT_ROOT / "data" / "processed" / f"btc{tf}_polymarket_aligned.parquet")

    paths = AlignmentPaths(
        binance_1m_dir=Path(args.binance_1m_dir),
        binance_5m_dir=bar_dir,                # legacy field; bar_dir for this timeframe
        polymarket_jsonl=pm_jsonl,
        output_parquet=out_parquet,
        window_bar_dir=bar_dir,
    )
    aligned = align(paths)
    LOG.info("done", extra={"rows": len(aligned), "output": args.output})
    return 0 if not aligned.empty else 1


if __name__ == "__main__":
    sys.exit(main())
