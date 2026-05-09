"""Pull real CLOB token-price history for a target slug list.

The existing fetch_polymarket_btc5m.py only fetches history for markets it just
pulled in the same run. This script accepts an aligned parquet (or any source
listing slugs) and fetches token history for each, looking up token ids from
the markets jsonl.

Used to re-anchor the backtest against real Polymarket prices instead of the
Black-Scholes-style proxy in src/backtest/engine.py.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd

from src.polymarket.clob import CLOBClient, fetch_market_token_history
from src.utils.env import validate_env
from src.utils.logging import get_logger

LOG = get_logger("scripts.pull_clob_history")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser(description="Pull real CLOB history for a slug list")
    parser.add_argument("--aligned", default=str(PROJECT_ROOT / "data" / "processed" / "btc15m_polymarket_aligned.parquet"),
                        help="aligned parquet — uses its 'slug' column as the target list")
    parser.add_argument("--strat-aligned", default=None,
                        help="optional override: a smaller aligned parquet (e.g. /tmp/btc15m_aligned_strat2k.parquet)")
    parser.add_argument("--markets-jsonl", default=str(PROJECT_ROOT / "data" / "raw" / "polymarket" / "btc15m_markets.jsonl"),
                        help="markets jsonl with token ids per slug")
    parser.add_argument("--out-dir", default=str(PROJECT_ROOT / "data" / "raw" / "polymarket" / "btc15m_token_history"))
    parser.add_argument("--interval", default="1d", help="CLOB price-history interval")
    parser.add_argument("--fidelity", type=int, default=60, help="seconds between samples")
    parser.add_argument("--skip-existing", action="store_true", default=True,
                        help="skip slugs that already have a parquet file")
    parser.add_argument("--max", type=int, default=None, help="cap on slugs fetched (testing)")
    args = parser.parse_args()

    validate_env(PROJECT_ROOT)

    # Load slug list from aligned parquet
    aligned_path = Path(args.strat_aligned or args.aligned)
    aligned = pd.read_parquet(aligned_path)
    target_slugs = aligned["slug"].astype(str).tolist()
    LOG.info("target_slugs", extra={"count": len(target_slugs), "src": str(aligned_path)})

    # Load token-id map from jsonl
    market_by_slug: dict[str, dict] = {}
    with Path(args.markets_jsonl).open("r", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            r = json.loads(line)
            market_by_slug[r["slug"]] = r
    LOG.info("market_index", extra={"count": len(market_by_slug)})

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    fetched = skipped_existing = skipped_no_market = failed = empty = 0
    started = time.time()
    with CLOBClient(mode="read_only") as clob:
        for i, slug in enumerate(target_slugs, 1):
            if args.max is not None and fetched >= args.max:
                break
            target = out_dir / f"{slug}.parquet"
            if args.skip_existing and target.exists():
                skipped_existing += 1
                continue
            m = market_by_slug.get(slug)
            if not m:
                skipped_no_market += 1
                continue
            try:
                df = fetch_market_token_history(
                    clob,
                    up_token_id=m["up_token_id"],
                    down_token_id=m["down_token_id"],
                    interval=args.interval,
                    fidelity=args.fidelity,
                )
            except Exception as exc:  # noqa: BLE001
                LOG.warning("history fetch failed", extra={"slug": slug, "error": repr(exc)})
                failed += 1
                continue
            if df.empty:
                empty += 1
                continue
            df.to_parquet(target, index=False)
            fetched += 1
            if fetched % 100 == 0:
                elapsed = time.time() - started
                rate = fetched / elapsed if elapsed > 0 else 0
                remaining = (len(target_slugs) - i) / rate if rate > 0 else 0
                LOG.info(
                    "progress",
                    extra={
                        "i": i, "of": len(target_slugs),
                        "fetched": fetched, "skipped_existing": skipped_existing,
                        "rate_per_sec": round(rate, 2),
                        "eta_min": round(remaining / 60, 1),
                    },
                )

    LOG.info(
        "pull complete",
        extra={
            "fetched": fetched, "skipped_existing": skipped_existing,
            "skipped_no_market": skipped_no_market,
            "failed": failed, "empty": empty,
            "elapsed_min": round((time.time() - started) / 60, 1),
        },
    )
    print(f"fetched={fetched} skipped_existing={skipped_existing} failed={failed} empty={empty}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
