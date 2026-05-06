"""Polymarket CLOB client — read-only by default. Live mode is NotImplementedError.

Provides token price-history fetching for the BTC 5m Up/Down markets.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

import httpx
import pandas as pd
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from src.risk.guards import assert_paper_only
from src.utils.logging import get_logger

LOG = get_logger("polymarket.clob")

DEFAULT_BASE = "https://clob.polymarket.com"
ClobMode = Literal["read_only", "live"]


@dataclass(frozen=True)
class PriceHistoryRequest:
    token_id: str
    interval: str = "1d"   # 1m, 1h, 6h, 1d, 1w, max — server-side
    fidelity: int = 60     # seconds between samples


class CLOBClient:
    """httpx wrapper for the public CLOB. Live order submission is intentionally
    not implemented — call sites should never need it.
    """

    def __init__(
        self,
        base_url: str = DEFAULT_BASE,
        timeout: float = 20.0,
        mode: ClobMode = "read_only",
    ) -> None:
        if mode not in ("read_only", "live"):
            raise ValueError(f"invalid CLOB mode: {mode!r}")
        if mode == "live":
            assert_paper_only()
            raise NotImplementedError(
                "Live CLOB execution is intentionally not implemented. "
                "This system is paper-only — see src/risk/guards.py."
            )
        self.mode = mode
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(base_url=self.base_url, timeout=timeout)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "CLOBClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @retry(
        reraise=True,
        retry=retry_if_exception_type((httpx.TransportError, httpx.HTTPStatusError)),
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=1.0, min=1.0, max=20.0),
    )
    def get_price_history(self, req: PriceHistoryRequest) -> pd.DataFrame:
        params: dict[str, str | int] = {
            "market": req.token_id,
            "interval": req.interval,
            "fidelity": req.fidelity,
        }
        resp = self._client.get("/prices-history", params=params)
        if resp.status_code >= 500 or resp.status_code == 429:
            LOG.warning("clob retryable", extra={"status": resp.status_code, "params": params})
            resp.raise_for_status()
        resp.raise_for_status()
        body = resp.json()
        history = body.get("history") or []
        if not history:
            return pd.DataFrame(columns=["timestamp", "price", "token_id"])
        df = pd.DataFrame(history)
        df = df.rename(columns={"t": "ts", "p": "price"})
        df["timestamp"] = pd.to_datetime(df["ts"], unit="s", utc=True)
        df["token_id"] = req.token_id
        return df[["timestamp", "price", "token_id", "ts"]]


def fetch_market_token_history(
    client: CLOBClient,
    *,
    up_token_id: str,
    down_token_id: str,
    interval: str = "1d",
    fidelity: int = 60,
) -> pd.DataFrame:
    """Pull both Up and Down token histories and stitch them on timestamp."""
    up = client.get_price_history(PriceHistoryRequest(up_token_id, interval, fidelity))
    down = client.get_price_history(PriceHistoryRequest(down_token_id, interval, fidelity))
    if up.empty and down.empty:
        return pd.DataFrame(columns=["timestamp", "up_price", "down_price"])
    merged = pd.merge(
        up.rename(columns={"price": "up_price"})[["timestamp", "up_price"]],
        down.rename(columns={"price": "down_price"})[["timestamp", "down_price"]],
        on="timestamp",
        how="outer",
    ).sort_values("timestamp").reset_index(drop=True)
    return merged


def assert_read_only(client: CLOBClient) -> None:
    """Sanity assertion to call before any code path that might touch orders."""
    if client.mode != "read_only":
        raise RuntimeError("CLOBClient is not in read_only mode — execution must abort.")
    assert_paper_only()


def chunked(iterable: Iterable[Any], size: int) -> Iterable[list[Any]]:
    chunk: list[Any] = []
    for item in iterable:
        chunk.append(item)
        if len(chunk) >= size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk
