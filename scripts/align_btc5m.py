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
    parser = argparse.ArgumentParser(description="Align Binance + Polymarket BTC 5m markets")
    parser.add_argument("--binance-1m-dir", default=str(PROJECT_ROOT / "data" / "raw" / "binance" / "btcusdt_1m"))
    parser.add_argument("--binance-5m-dir", default=str(PROJECT_ROOT / "data" / "raw" / "binance" / "btcusdt_5m"))
    parser.add_argument("--polymarket-jsonl", default=str(PROJECT_ROOT / "data" / "raw" / "polymarket" / "btc5m_markets.jsonl"))
    parser.add_argument("--output", default=str(PROJECT_ROOT / "data" / "processed" / "btc5m_polymarket_aligned.parquet"))
    args = parser.parse_args()

    validate_env(PROJECT_ROOT)
    paths = AlignmentPaths(
        binance_1m_dir=Path(args.binance_1m_dir),
        binance_5m_dir=Path(args.binance_5m_dir),
        polymarket_jsonl=Path(args.polymarket_jsonl),
        output_parquet=Path(args.output),
    )
    aligned = align(paths)
    LOG.info("done", extra={"rows": len(aligned), "output": args.output})
    return 0 if not aligned.empty else 1


if __name__ == "__main__":
    sys.exit(main())
