"""Polymarket Gamma client.

Read-only. Targets the BTC Up/Down 5m series (`btc-up-or-down-5m`, id 10684).
Schema notes (verified 2026-05-07):
- Each 5m bet is its own *event* with a single sub-*market*.
- Event.slug == Market.slug == f"btc-updown-5m-{unix_window_start_seconds}".
- Window length is exactly 300 seconds; end = start + 300s.
- Outcomes are ["Up","Down"]; outcomePrices mirrors. clobTokenIds[0] is the Up
  token, clobTokenIds[1] is the Down token.
- Resolution oracle is Chainlink BTC/USD.
- Series enumeration must use /events with series_id; /markets does not honour
  series filters reliably.
- Markets carry the "Hide From New" tag, so default /markets listings skip them.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from src.utils.logging import get_logger

LOG = get_logger("polymarket.gamma")

DEFAULT_BASE = "https://gamma-api.polymarket.com"


@dataclass(frozen=True)
class BTCSeriesSpec:
    slug: str
    window_seconds: int
    id: int | None = None  # None => resolve via /series?slug at runtime


# Known active BTC up/down series. Volume / liquidity verified 2026-05-07.
BTC_SERIES: dict[str, BTCSeriesSpec] = {
    "5m":    BTCSeriesSpec(slug="btc-up-or-down-5m",    window_seconds=300,   id=10684),
    "15m":   BTCSeriesSpec(slug="btc-up-or-down-15m",   window_seconds=900,   id=10192),
    "daily": BTCSeriesSpec(slug="btc-up-or-down-daily", window_seconds=86400, id=None),
}
# Back-compat constants — code that hardcodes these still works for the 5m series.
BTC_5M_SERIES_ID = BTC_SERIES["5m"].id
BTC_5M_SERIES_SLUG = BTC_SERIES["5m"].slug
WINDOW_SECONDS = BTC_SERIES["5m"].window_seconds


@dataclass(frozen=True)
class BTC5mMarket:
    """Normalised view of a single BTC Up/Down 5m market."""

    slug: str
    market_id: str
    condition_id: str
    question: str
    window_start: datetime  # UTC, == slug timestamp
    window_end: datetime    # UTC, == window_start + 300s
    end_date: datetime      # UTC, end of resolution per Gamma (usually == window_end)
    closed: bool
    accepting_orders: bool
    up_token_id: str
    down_token_id: str
    up_price: float | None
    down_price: float | None
    spread: float | None
    liquidity: float | None
    volume_24hr: float | None
    raw: dict[str, Any]


class GammaClient:
    """Tiny httpx wrapper for Polymarket Gamma. Read-only."""

    def __init__(self, base_url: str = DEFAULT_BASE, timeout: float = 20.0) -> None:
        self._client = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)
        self.base_url = base_url.rstrip("/")

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "GammaClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @retry(
        reraise=True,
        retry=retry_if_exception_type((httpx.TransportError, httpx.HTTPStatusError)),
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=1.0, min=1.0, max=20.0),
    )
    def _get(self, path: str, params: dict[str, str | int]) -> Any:
        resp = self._client.get(path, params=params)
        if resp.status_code >= 500 or resp.status_code == 429:
            LOG.warning("gamma retry-able status", extra={"status": resp.status_code, "path": path, "params": params})
            resp.raise_for_status()
        resp.raise_for_status()
        return resp.json()

    def get_market_by_slug(self, slug: str) -> dict[str, Any] | None:
        """Look up a market by exact slug, including closed/resolved ones.

        Gamma's `/markets?slug=` implicitly filters `closed=false`, so once a
        market resolves it disappears from the default query. We try the open
        query first (fast common case for live trading), fall back to closed
        markets when not found — keeps the orphan-position resolver working
        for windows that have already settled.
        """
        body = self._get("/markets", {"slug": slug})
        rows = body if isinstance(body, list) else body.get("data", [])
        if rows:
            return rows[0]
        body = self._get("/markets", {"slug": slug, "closed": "true"})
        rows = body if isinstance(body, list) else body.get("data", [])
        return rows[0] if rows else None

    def iter_btc5m_events(self, *, closed: bool, page_size: int = 100) -> Iterable[dict[str, Any]]:
        """5m-specific shim — equivalent to iter_series_events(BTC_5M_SERIES_ID)."""
        sid = BTC_5M_SERIES_ID
        if sid is None:
            raise RuntimeError("BTC 5m series id missing")
        yield from self.iter_series_events(series_id=sid, closed=closed, page_size=page_size)

    def iter_series_events(
        self, *, series_id: int, closed: bool, page_size: int = 100
    ) -> Iterable[dict[str, Any]]:
        """Stream events in any series. Page via offset; stop at first empty page."""
        offset = 0
        while True:
            params: dict[str, str | int] = {
                "series_id": series_id,
                "closed": "true" if closed else "false",
                "limit": page_size,
                "offset": offset,
                "order": "endDate",
                "ascending": "true",
            }
            body = self._get("/events", params)
            rows = body if isinstance(body, list) else body.get("data", [])
            if not rows:
                LOG.info("gamma series page empty", extra={"series_id": series_id, "closed": closed, "offset": offset})
                return
            LOG.info(
                "gamma series page",
                extra={"series_id": series_id, "closed": closed, "offset": offset, "rows": len(rows)},
            )
            for ev in rows:
                yield ev
            if len(rows) < page_size:
                return
            offset += page_size


def predict_current_slug(now: datetime | None = None, *, timeframe: str = "5m") -> str:
    """The slug for the window currently in progress on the given timeframe.

    Slug pattern is `btc-updown-{TF}-{unix_window_start_seconds}`. The window
    start is the most recent multiple of the timeframe's window length below
    `now`. Verified against live Polymarket events for 5m and 15m series.
    """
    spec = BTC_SERIES.get(timeframe)
    if spec is None:
        raise ValueError(f"unknown timeframe {timeframe!r}; choose from {list(BTC_SERIES)}")
    t = (now or datetime.now(timezone.utc)).timestamp()
    bucket = (int(t) // spec.window_seconds) * spec.window_seconds
    return f"btc-updown-{timeframe}-{bucket}"


def predict_slug_for(window_start: datetime, *, timeframe: str = "5m") -> str:
    spec = BTC_SERIES.get(timeframe)
    if spec is None:
        raise ValueError(f"unknown timeframe {timeframe!r}; choose from {list(BTC_SERIES)}")
    if window_start.tzinfo is None:
        window_start = window_start.replace(tzinfo=timezone.utc)
    bucket = int(window_start.astimezone(timezone.utc).timestamp())
    if bucket % spec.window_seconds:
        raise ValueError(f"window_start {window_start} is not aligned to {spec.window_seconds}s grid")
    return f"btc-updown-{timeframe}-{bucket}"


def parse_market_from_event(event: dict[str, Any]) -> BTC5mMarket | None:
    """Pull the single sub-market out of a BTC 5m event and normalise it."""
    markets = event.get("markets") or []
    if not markets:
        slug = event.get("slug")
        # The /events response sometimes omits the markets[] array; in that
        # case the event slug == market slug and the caller can resolve via
        # GammaClient.get_market_by_slug.
        if slug is None:
            return None
        return None  # let the caller resolve via /markets?slug=
    return _market_dict_to_obj(markets[0])


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    s = ts.replace("Z", "+00:00")
    return datetime.fromisoformat(s).astimezone(timezone.utc)


def _slug_to_window(slug: str) -> datetime:
    bucket = int(slug.rsplit("-", 1)[-1])
    return datetime.fromtimestamp(bucket, tz=timezone.utc)


def _market_dict_to_obj(m: dict[str, Any]) -> BTC5mMarket:
    slug = m["slug"]
    window_start = _slug_to_window(slug)
    # Trust the API's endDate as the authoritative resolution time. This works
    # across all timeframes (5m / 15m / daily). Fall back to window_start +
    # WINDOW_SECONDS only if endDate is absent.
    api_end = _parse_iso(m.get("endDate"))
    window_end = api_end or datetime.fromtimestamp(
        int(window_start.timestamp()) + WINDOW_SECONDS, tz=timezone.utc
    )
    end_date = api_end or window_end

    token_ids_raw = m.get("clobTokenIds") or "[]"
    token_ids: list[str] = json.loads(token_ids_raw) if isinstance(token_ids_raw, str) else list(token_ids_raw)
    if len(token_ids) != 2:
        raise ValueError(f"market {slug} has unexpected clobTokenIds: {token_ids_raw!r}")

    outcome_prices_raw = m.get("outcomePrices") or "[]"
    prices_raw: list[str] = (
        json.loads(outcome_prices_raw) if isinstance(outcome_prices_raw, str) else list(outcome_prices_raw)
    )
    up_price = float(prices_raw[0]) if len(prices_raw) >= 1 else None
    down_price = float(prices_raw[1]) if len(prices_raw) >= 2 else None

    return BTC5mMarket(
        slug=slug,
        market_id=str(m.get("id") or ""),
        condition_id=str(m.get("conditionId") or ""),
        question=str(m.get("question") or ""),
        window_start=window_start,
        window_end=window_end,
        end_date=end_date,
        closed=bool(m.get("closed", False)),
        accepting_orders=bool(m.get("acceptingOrders", False)),
        up_token_id=str(token_ids[0]),
        down_token_id=str(token_ids[1]),
        up_price=up_price,
        down_price=down_price,
        spread=_safe_float(m.get("spread")),
        liquidity=_safe_float(m.get("liquidity")),
        volume_24hr=_safe_float(m.get("volume24hr")),
        raw=m,
    )


def _safe_float(x: Any) -> float | None:
    try:
        return float(x) if x is not None else None
    except (TypeError, ValueError):
        return None


def market_to_record(m: BTC5mMarket) -> dict[str, Any]:
    """Flatten BTC5mMarket into a JSONL-friendly dict (excluding the raw blob)."""
    return {
        "slug": m.slug,
        "market_id": m.market_id,
        "condition_id": m.condition_id,
        "question": m.question,
        "window_start": m.window_start.isoformat(),
        "window_end": m.window_end.isoformat(),
        "end_date": m.end_date.isoformat(),
        "closed": m.closed,
        "accepting_orders": m.accepting_orders,
        "up_token_id": m.up_token_id,
        "down_token_id": m.down_token_id,
        "up_price": m.up_price,
        "down_price": m.down_price,
        "spread": m.spread,
        "liquidity": m.liquidity,
        "volume_24hr": m.volume_24hr,
    }


def write_jsonl(records: Iterable[dict[str, Any]], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += 1
    return n
