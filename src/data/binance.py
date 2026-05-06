"""Binance public klines fetcher.

Public endpoint, no auth. Pulls BTC/USDT (or any symbol) candles at one or more
intervals, paginated by 1000-candle windows, with tenacity-backed retries on
429/5xx. Stores per-month parquet partitions under data/raw/.

Validators: duplicate timestamps, interval continuity, OHLC sanity, volume sign.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.utils.logging import get_logger

LOG = get_logger("binance")

KLINES_PATH = "/api/v3/klines"
MAX_LIMIT = 1000  # Binance hard cap per request

# Binance returns kline rows as 12-element arrays. We keep all useful fields.
RAW_COLUMNS = [
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_asset_volume",
    "trades",
    "taker_buy_base_volume",
    "taker_buy_quote_volume",
    "ignore",
]

INTERVAL_TO_MS: dict[str, int] = {
    "1m": 60_000,
    "3m": 3 * 60_000,
    "5m": 5 * 60_000,
    "15m": 15 * 60_000,
    "30m": 30 * 60_000,
    "1h": 60 * 60_000,
    "4h": 4 * 60 * 60_000,
    "1d": 24 * 60 * 60_000,
}


@dataclass(frozen=True)
class FetchPlan:
    """A single (symbol, interval) fetch plan, expressed in ms epoch bounds."""

    symbol: str
    interval: str
    start_ms: int
    end_ms: int  # exclusive

    @property
    def step_ms(self) -> int:
        return INTERVAL_TO_MS[self.interval]


@dataclass(frozen=True)
class ValidationReport:
    interval: str
    symbol: str
    rows: int
    duplicates: int
    gaps: int
    ohlc_violations: int
    negative_volume: int
    first_ts: pd.Timestamp | None
    last_ts: pd.Timestamp | None
    gap_csv_path: Path | None

    @property
    def ok(self) -> bool:
        return self.duplicates == 0 and self.ohlc_violations == 0 and self.negative_volume == 0


class BinanceClient:
    """Thin wrapper over Binance public klines. Sync httpx, tenacity retries."""

    def __init__(
        self,
        base_url: str = "https://api.binance.com",
        timeout: float = 15.0,
        request_pause_ms: int = 60,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.request_pause_ms = request_pause_ms
        self._client = httpx.Client(base_url=self.base_url, timeout=timeout)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> BinanceClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @retry(
        reraise=True,
        retry=retry_if_exception_type((httpx.TransportError, httpx.HTTPStatusError)),
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=1.0, min=1.0, max=20.0),
    )
    def _get_klines(self, symbol: str, interval: str, start_ms: int, end_ms: int) -> list[list]:
        params: dict[str, str | int] = {
            "symbol": symbol,
            "interval": interval,
            "startTime": start_ms,
            "endTime": end_ms - 1,  # endTime is inclusive in Binance API
            "limit": MAX_LIMIT,
        }
        resp = self._client.get(KLINES_PATH, params=params)
        if resp.status_code == 429:
            LOG.warning("binance 429 rate limited", extra={"params": params})
            resp.raise_for_status()
        if resp.status_code >= 500:
            LOG.warning("binance 5xx", extra={"status": resp.status_code, "params": params})
            resp.raise_for_status()
        resp.raise_for_status()
        rows = resp.json()
        if not isinstance(rows, list):
            raise RuntimeError(f"unexpected response shape: {type(rows).__name__}")
        return rows

    def fetch_plan(self, plan: FetchPlan) -> pd.DataFrame:
        """Fetch all candles for the plan, paginating in 1000-candle windows."""
        page_ms = plan.step_ms * MAX_LIMIT
        cursor = plan.start_ms
        frames: list[pd.DataFrame] = []
        page = 0
        while cursor < plan.end_ms:
            window_end = min(cursor + page_ms, plan.end_ms)
            page += 1
            rows = self._get_klines(plan.symbol, plan.interval, cursor, window_end)
            LOG.info(
                "binance page",
                extra={
                    "symbol": plan.symbol,
                    "interval": plan.interval,
                    "page": page,
                    "rows": len(rows),
                    "from_ms": cursor,
                    "to_ms": window_end,
                },
            )
            if rows:
                df = _rows_to_df(rows, plan.symbol, plan.interval)
                frames.append(df)
                last_open_ms = int(rows[-1][0])
                cursor = max(cursor + plan.step_ms, last_open_ms + plan.step_ms)
            else:
                cursor = window_end
            time.sleep(self.request_pause_ms / 1000)

        if not frames:
            return _empty_df(plan.symbol, plan.interval)
        out = pd.concat(frames, ignore_index=True)
        out = out.drop_duplicates(subset=["open_time"]).sort_values("open_time").reset_index(drop=True)
        return out


def _rows_to_df(rows: list[list], symbol: str, interval: str) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=RAW_COLUMNS)
    numeric = ["open", "high", "low", "close", "volume", "quote_asset_volume",
               "taker_buy_base_volume", "taker_buy_quote_volume"]
    for col in numeric:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["trades"] = pd.to_numeric(df["trades"], errors="coerce").astype("Int64")
    df["open_time"] = pd.to_numeric(df["open_time"], errors="coerce").astype("int64")
    df["close_time"] = pd.to_numeric(df["close_time"], errors="coerce").astype("int64")
    df = df.drop(columns=["ignore"])
    df["timestamp"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    df["symbol"] = symbol
    df["interval"] = interval
    df["amount"] = df["quote_asset_volume"]  # alias requested by project brief
    cols = [
        "timestamp", "symbol", "interval",
        "open", "high", "low", "close",
        "volume", "amount", "quote_asset_volume",
        "taker_buy_base_volume", "taker_buy_quote_volume",
        "trades", "open_time", "close_time",
    ]
    return df[cols]


def _empty_df(symbol: str, interval: str) -> pd.DataFrame:
    df = pd.DataFrame(columns=[
        "timestamp", "symbol", "interval",
        "open", "high", "low", "close",
        "volume", "amount", "quote_asset_volume",
        "taker_buy_base_volume", "taker_buy_quote_volume",
        "trades", "open_time", "close_time",
    ])
    df["symbol"] = df["symbol"].astype("string")
    df["interval"] = df["interval"].astype("string")
    return df


def make_plan(symbol: str, interval: str, lookback_days: int, *, end: datetime | None = None) -> FetchPlan:
    """Build a FetchPlan ending at `end` (default: now in UTC)."""
    if interval not in INTERVAL_TO_MS:
        raise ValueError(f"unsupported interval: {interval!r}")
    end_dt = (end or datetime.now(timezone.utc)).replace(microsecond=0)
    start_dt = end_dt - timedelta(days=lookback_days)
    return FetchPlan(
        symbol=symbol,
        interval=interval,
        start_ms=int(start_dt.timestamp() * 1000),
        end_ms=int(end_dt.timestamp() * 1000),
    )


def validate(df: pd.DataFrame, *, symbol: str, interval: str, gap_csv_dir: Path | None = None) -> ValidationReport:
    """Run validators on a kline DataFrame. Returns a structured report."""
    if df.empty:
        return ValidationReport(
            interval=interval, symbol=symbol, rows=0,
            duplicates=0, gaps=0, ohlc_violations=0, negative_volume=0,
            first_ts=None, last_ts=None, gap_csv_path=None,
        )

    df = df.sort_values("open_time").reset_index(drop=True)
    duplicates = int(df.duplicated(subset=["open_time"]).sum())

    step_ms = INTERVAL_TO_MS[interval]
    diffs = df["open_time"].diff().dropna().astype("int64")
    gaps_mask = diffs != step_ms
    gaps = int(gaps_mask.sum())

    ohlc_violations = int((
        (df["high"] < df["open"]) | (df["high"] < df["close"]) | (df["high"] < df["low"]) |
        (df["low"]  > df["open"]) | (df["low"]  > df["close"]) | (df["low"]  > df["high"])
    ).sum())
    negative_volume = int((df["volume"] < 0).sum())

    gap_csv_path: Path | None = None
    if gaps and gap_csv_dir is not None:
        gap_csv_dir.mkdir(parents=True, exist_ok=True)
        gap_records = []
        for idx in diffs.index[gaps_mask]:
            prev = df.iloc[idx - 1]
            curr = df.iloc[idx]
            gap_records.append({
                "prev_ts": prev["timestamp"],
                "curr_ts": curr["timestamp"],
                "gap_ms": int(curr["open_time"] - prev["open_time"]),
                "expected_ms": step_ms,
            })
        gap_df = pd.DataFrame(gap_records)
        gap_csv_path = gap_csv_dir / f"{symbol.lower()}_{interval}_gaps.csv"
        gap_df.to_csv(gap_csv_path, index=False)

    return ValidationReport(
        interval=interval, symbol=symbol, rows=len(df),
        duplicates=duplicates, gaps=gaps,
        ohlc_violations=ohlc_violations, negative_volume=negative_volume,
        first_ts=df["timestamp"].iloc[0], last_ts=df["timestamp"].iloc[-1],
        gap_csv_path=gap_csv_path,
    )


def write_partitioned(df: pd.DataFrame, base_dir: Path, *, symbol: str, interval: str) -> list[Path]:
    """Write a kline DataFrame as monthly parquet partitions under base_dir/<symbol>_<interval>/."""
    if df.empty:
        return []
    base_dir.mkdir(parents=True, exist_ok=True)
    out_dir = base_dir / f"{symbol.lower()}_{interval}"
    out_dir.mkdir(parents=True, exist_ok=True)

    df = df.copy()
    df["_partition"] = df["timestamp"].dt.strftime("%Y-%m")
    written: list[Path] = []
    for partition, chunk in df.groupby("_partition"):
        chunk = chunk.drop(columns=["_partition"])
        path = out_dir / f"{partition}.parquet"
        table = pa.Table.from_pandas(chunk, preserve_index=False)
        pq.write_table(table, path, compression="snappy")
        written.append(path)
        LOG.info(
            "binance write",
            extra={
                "path": str(path),
                "rows": len(chunk),
                "symbol": symbol,
                "interval": interval,
                "partition": partition,
            },
        )
    return written


def iter_existing_partitions(base_dir: Path, *, symbol: str, interval: str) -> Iterator[Path]:
    out_dir = base_dir / f"{symbol.lower()}_{interval}"
    if not out_dir.exists():
        return iter(())
    return iter(sorted(out_dir.glob("*.parquet")))
