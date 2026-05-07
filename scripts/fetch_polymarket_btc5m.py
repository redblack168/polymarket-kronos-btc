"""Fetch Polymarket BTC Up/Down 5m markets — series id 10684.

Output:
  data/raw/polymarket/btc5m_markets.jsonl       (one record per market: open + closed)
  data/raw/polymarket/btc5m_token_history/      (parquet per market, optional)

Usage:
  uv run python scripts/fetch_polymarket_btc5m.py --max-events 200
  uv run python scripts/fetch_polymarket_btc5m.py --max-events 500 --token-history --history-fidelity 60
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.polymarket.clob import CLOBClient, fetch_market_token_history
from src.polymarket.gamma import (
    BTC_SERIES,
    BTC5mMarket,
    GammaClient,
    _market_dict_to_obj,
    market_to_record,
    write_jsonl,
)
from src.utils.config import load_config
from src.utils.env import validate_env
from src.utils.logging import get_logger

LOG = get_logger("scripts.fetch_polymarket")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch Polymarket BTC Up/Down markets (any timeframe)")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "configs" / "default.yaml"))
    parser.add_argument("--timeframe", default="5m", choices=sorted(BTC_SERIES.keys()),
                        help="which BTC up/down series to pull (5m / 15m / daily)")
    parser.add_argument("--max-events", type=int, default=200, help="upper bound on events fetched per side (open / closed)")
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--include-open", action="store_true", default=True)
    parser.add_argument("--include-closed", action="store_true", default=True)
    parser.add_argument("--token-history", action="store_true", help="ALSO pull CLOB price history per market (slow)")
    parser.add_argument("--history-fidelity", type=int, default=60, help="CLOB price-history fidelity (seconds)")
    parser.add_argument("--history-interval", default="1d", help="CLOB price-history interval (1m/1h/6h/1d/1w/max)")
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()

    validate_env(PROJECT_ROOT)
    cfg = load_config(args.config)

    series_spec = BTC_SERIES[args.timeframe]
    series_id: int | None = series_spec.id
    if series_id is None:
        with GammaClient(base_url=cfg.polymarket.gamma_url) as gc:
            body = gc._get("/series", {"slug": series_spec.slug})
        if isinstance(body, list) and body:
            series_id = int(body[0]["id"])
    if series_id is None:
        raise SystemExit(f"could not resolve series id for {series_spec.slug}")

    suffix = f"btc{args.timeframe}"
    out_dir = Path(args.out_dir) if args.out_dir else PROJECT_ROOT / cfg.paths.data_raw / "polymarket"
    out_dir.mkdir(parents=True, exist_ok=True)
    history_dir = out_dir / f"{suffix}_token_history"

    LOG.info(
        "polymarket fetch start",
        extra={
            "timeframe": args.timeframe,
            "series_id": series_id,
            "include_open": args.include_open,
            "include_closed": args.include_closed,
            "max_events": args.max_events,
            "token_history": args.token_history,
        },
    )

    markets: list[BTC5mMarket] = []
    raw_payloads: list[dict] = []

    with GammaClient(base_url=cfg.polymarket.gamma_url) as gamma:
        for closed_flag in [c for c, on in (("false", args.include_open), ("true", args.include_closed)) if on]:
            count = 0
            for ev in gamma.iter_series_events(series_id=series_id, closed=closed_flag == "true", page_size=args.page_size):
                sub_markets = ev.get("markets") or []
                if not sub_markets:
                    # Resolve via /markets?slug=
                    slug = ev.get("slug")
                    if not slug:
                        continue
                    raw = gamma.get_market_by_slug(slug)
                    if not raw:
                        continue
                else:
                    raw = sub_markets[0]
                try:
                    obj = _market_dict_to_obj(raw)
                except Exception as exc:  # noqa: BLE001
                    LOG.warning("parse failed", extra={"slug": ev.get("slug"), "error": repr(exc)})
                    continue
                markets.append(obj)
                raw_payloads.append(raw)
                count += 1
                if count >= args.max_events:
                    break
            LOG.info("polymarket side done", extra={"closed": closed_flag, "count": count})

    # Dedupe by slug; prefer 'closed=true' record when both exist (resolved is more informative).
    seen: dict[str, BTC5mMarket] = {}
    for m in markets:
        prev = seen.get(m.slug)
        if prev is None or (m.closed and not prev.closed):
            seen[m.slug] = m
    markets = sorted(seen.values(), key=lambda x: x.window_start)

    jsonl_path = out_dir / f"{suffix}_markets.jsonl"
    n = write_jsonl((market_to_record(m) for m in markets), jsonl_path)
    raw_path = out_dir / f"{suffix}_markets_raw.jsonl"
    with raw_path.open("w", encoding="utf-8") as fh:
        for raw in raw_payloads:
            fh.write(json.dumps(raw, default=str) + "\n")

    LOG.info(
        "polymarket markets written",
        extra={"jsonl": str(jsonl_path), "raw": str(raw_path), "count": n},
    )

    if args.token_history and markets:
        history_dir.mkdir(parents=True, exist_ok=True)
        with CLOBClient(base_url=cfg.polymarket.clob_url, mode="read_only") as clob:
            for m in markets:
                try:
                    df = fetch_market_token_history(
                        clob,
                        up_token_id=m.up_token_id,
                        down_token_id=m.down_token_id,
                        interval=args.history_interval,
                        fidelity=args.history_fidelity,
                    )
                except Exception as exc:  # noqa: BLE001
                    LOG.warning("history failed", extra={"slug": m.slug, "error": repr(exc)})
                    continue
                if df.empty:
                    continue
                path = history_dir / f"{m.slug}.parquet"
                df.to_parquet(path, index=False)
        LOG.info("polymarket history done", extra={"history_dir": str(history_dir)})

    LOG.info("polymarket fetch complete", extra={"markets_total": len(markets)})
    return 0


if __name__ == "__main__":
    sys.exit(main())
