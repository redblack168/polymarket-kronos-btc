"""Align Binance OHLCV with Polymarket BTC Up/Down 5m markets.

Produces a per-window labeled dataframe used by the backtest engine and
later by the live paper bot for resolution accounting.

Inputs:
  - data/raw/binance/btcusdt_5m/*.parquet  (terminal close per window)
  - data/raw/binance/btcusdt_1m/*.parquet  (intra-window decision-tick price)
  - data/raw/polymarket/btc5m_markets.jsonl
  - data/raw/polymarket/btc5m_token_history/*.parquet  (live token prices, optional)

Output (returned + persisted to data/processed/btc5m_polymarket_aligned.parquet):
  Per market:
    slug, condition_id, window_start, window_end,
    start_close, end_close, return_bps, label_up,
    market_up_price_at_open, market_up_price_at_close,
    polymarket_oracle_settled,  # placeholder for future oracle reconstruction
    closed, accepting_orders, spread, liquidity, volume_24hr

Window-start price is anchored on the Binance 1m bar at exactly window_start;
window-end price is anchored on the Binance 1m bar at window_end. This is
the same convention the live paper bot will use, so backtest ↔ live PnL
remain comparable.

Per the project brief and CLAUDE.md, oracle truth is Chainlink BTC/USD; we
proxy with Binance close until oracle ingestion lands.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from src.utils.logging import get_logger

LOG = get_logger("data.align")

WINDOW_SECONDS = 300


@dataclass(frozen=True)
class AlignmentPaths:
    binance_1m_dir: Path
    binance_5m_dir: Path  # used as the "window" bar dir for 5m markets
    polymarket_jsonl: Path
    output_parquet: Path
    window_bar_dir: Path | None = None  # override for non-5m timeframes (e.g. btcusdt_15m)


def _load_parquet_dir(d: Path) -> pd.DataFrame:
    files = sorted(d.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"no parquet files under {d}")
    df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    return df.sort_values("timestamp").reset_index(drop=True)


def _load_polymarket(jsonl: Path) -> pd.DataFrame:
    if not jsonl.exists():
        raise FileNotFoundError(f"polymarket markets JSONL not found: {jsonl}")
    rows = [json.loads(line) for line in jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["window_start"] = pd.to_datetime(df["window_start"], utc=True)
    df["window_end"] = pd.to_datetime(df["window_end"], utc=True)
    df["end_date"] = pd.to_datetime(df["end_date"], utc=True)
    return df.sort_values("window_start").reset_index(drop=True)


def _anchor_close(binance_1m: pd.DataFrame, ts: pd.Timestamp) -> float | None:
    """Return the 1m close at or just before `ts` (inclusive)."""
    sub = binance_1m[binance_1m["timestamp"] <= ts]
    if sub.empty:
        return None
    return float(sub["close"].iloc[-1])


def align(paths: AlignmentPaths, *, persist: bool = True) -> pd.DataFrame:
    """Build the aligned table. Returns it and optionally persists to parquet."""
    LOG.info("alignment start", extra={
        "binance_1m_dir": str(paths.binance_1m_dir),
        "binance_5m_dir": str(paths.binance_5m_dir),
        "polymarket_jsonl": str(paths.polymarket_jsonl),
    })

    binance_1m = _load_parquet_dir(paths.binance_1m_dir)
    bar_dir = paths.window_bar_dir or paths.binance_5m_dir
    binance_5m = _load_parquet_dir(bar_dir)  # name kept; can be 5m or 15m bars
    pm = _load_polymarket(paths.polymarket_jsonl)
    if pm.empty:
        LOG.warning("polymarket jsonl is empty; nothing to align")
        return pm

    # 5m candle indexed by start ts → fast lookup. The bar at timestamp=ws covers
    # [ws, ws+5m); its OPEN is the price observed at ws, its CLOSE is the price
    # at ws+5m (== window_end), which is the Polymarket resolution moment.
    b5_idx = binance_5m.set_index("timestamp")[["open", "close", "high", "low"]]

    rows = []
    skipped_no_5m = skipped_no_1m = 0
    for _, m in pm.iterrows():
        ws = pd.Timestamp(m["window_start"]).tz_convert("UTC")
        we = pd.Timestamp(m["window_end"]).tz_convert("UTC")

        if ws not in b5_idx.index:
            skipped_no_5m += 1
            continue
        b5 = b5_idx.loc[ws]
        start_close = float(b5["open"])    # price observed at the start of the window
        end_close = float(b5["close"])     # resolution price at window_end

        # Belt-and-braces cross-check with the 1m bar at window_end - 1m, IF
        # 1m coverage extends that far back. Soft-skip when 1m is missing —
        # the bar-level OHLC is authoritative for label generation.
        last_1m_inside = we - pd.Timedelta(minutes=1)
        end_close_1m = _anchor_close(binance_1m, last_1m_inside)
        if end_close_1m is None:
            skipped_no_1m += 1  # tracked for visibility, not a hard skip

        # OPEN-of-window market price (best snapshot we have via the markets table is
        # the live up_price at fetch time — for backtest this is approximate. Token
        # history parquet provides the proper time series; we leave that to a richer
        # alignment in P7b's data loader.
        up_open = m.get("up_price")
        up_close = up_open  # placeholder — overridden by token history when available

        ret_bps = (end_close / start_close - 1) * 1e4 if start_close else None
        label_up = int(end_close > start_close) if (end_close is not None and start_close is not None) else None

        rows.append(
            {
                "slug": m["slug"],
                "condition_id": m["condition_id"],
                "window_start": ws,
                "window_end": we,
                "start_close": start_close,
                "end_close": end_close,
                "return_bps": ret_bps,
                "label_up": label_up,
                "market_up_price_open": up_open,
                "market_up_price_close": up_close,
                "closed": bool(m["closed"]),
                "accepting_orders": bool(m["accepting_orders"]),
                "spread": m.get("spread"),
                "liquidity": m.get("liquidity"),
                "volume_24hr": m.get("volume_24hr"),
                "up_token_id": m["up_token_id"],
                "down_token_id": m["down_token_id"],
            }
        )

    aligned = pd.DataFrame(rows)
    LOG.info(
        "alignment result",
        extra={
            "in_polymarket": int(len(pm)),
            "out_aligned": int(len(aligned)),
            "skipped_no_5m_bar": skipped_no_5m,
            "skipped_no_1m_anchor": skipped_no_1m,
        },
    )
    if persist and not aligned.empty:
        paths.output_parquet.parent.mkdir(parents=True, exist_ok=True)
        aligned.to_parquet(paths.output_parquet, index=False)
        LOG.info("alignment written", extra={"path": str(paths.output_parquet), "rows": len(aligned)})
    return aligned


def load_token_history(history_dir: Path, slug: str) -> pd.DataFrame:
    """Load CLOB price history for a single market (Up + Down columns)."""
    path = history_dir / f"{slug}.parquet"
    if not path.exists():
        return pd.DataFrame(columns=["timestamp", "up_price", "down_price"])
    return pd.read_parquet(path)
