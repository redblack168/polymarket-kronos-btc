"""Polymarket Gamma schema probe.

Goal: BEFORE writing the full data layer, learn what BTC Up/Down 5m markets
actually look like. Hits the public Gamma /markets endpoint with a few
keyword filters, dumps the raw schema and a sample of the response into
reports/polymarket_schema.md and data/raw/polymarket_probe.json.

This is a research script, not part of the production fetcher (P2 will write
that). Read-only by design.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from src.utils.logging import get_logger

LOG = get_logger("scripts.polymarket_probe")
PROJECT_ROOT = Path(__file__).resolve().parent.parent

GAMMA_URL = "https://gamma-api.polymarket.com"
PROBE_KEYWORDS = ["bitcoin", "btc"]


def _fetch_markets(client: httpx.Client, params: dict[str, str | int]) -> list[dict[str, Any]]:
    resp = client.get("/markets", params=params)
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, dict) and "data" in data:
        rows = data["data"]
    elif isinstance(data, list):
        rows = data
    else:
        raise RuntimeError(f"unexpected response: keys={list(data.keys()) if isinstance(data, dict) else type(data).__name__}")
    return rows


def _summarize_keys(records: list[dict[str, Any]]) -> dict[str, int]:
    """How often each top-level key appears across the sample (presence frequency)."""
    counter: Counter[str] = Counter()
    for r in records:
        for k in r.keys():
            counter[k] += 1
    return dict(counter.most_common())


def _summarize_btc_filter(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Find records that look like BTC up/down (case-insensitive)."""
    out = []
    for r in records:
        haystack = " ".join(
            str(r.get(k, "")) for k in ("question", "slug", "title", "description")
        ).lower()
        if "bitcoin" in haystack or "btc" in haystack:
            if "up or down" in haystack or "up/down" in haystack or "5 minutes" in haystack or "5m" in haystack:
                out.append(r)
    return out


def main() -> int:
    out_dir = PROJECT_ROOT / "data" / "raw"
    reports_dir = PROJECT_ROOT / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    sample_path = out_dir / "polymarket_probe.json"
    schema_md = reports_dir / "polymarket_schema.md"

    started = datetime.now(timezone.utc).isoformat()
    LOG.info("polymarket probe start", extra={"gamma": GAMMA_URL})

    all_records: list[dict[str, Any]] = []
    btc_records: list[dict[str, Any]] = []

    events_records: list[dict[str, Any]] = []

    with httpx.Client(base_url=GAMMA_URL, timeout=15) as client:
        # Pass 1: pull a bounded sample of currently-active markets
        try:
            active = _fetch_markets(client, {"closed": "false", "limit": 100})
            LOG.info("polymarket active sample", extra={"count": len(active)})
            all_records.extend(active)
        except Exception as exc:  # noqa: BLE001
            LOG.error("active fetch failed", extra={"error": repr(exc)})

        # Pass 2: keyword/slug filter on /markets (Gamma accepts slug substring filters
        # via 'slug' on some deployments, plus generic 'q').
        for kw in PROBE_KEYWORDS:
            kw_params: list[dict[str, str | int]] = [
                {"q": kw, "closed": "false", "limit": 200},
                {"slug": kw, "closed": "false", "limit": 200},
                {"closed": "false", "limit": 500, "order": "startDate", "ascending": "false"},
            ]
            for params in kw_params:
                try:
                    hits = _fetch_markets(client, params)
                    LOG.info("polymarket kw fetch", extra={"params": params, "count": len(hits)})
                    all_records.extend(hits)
                except Exception as exc:  # noqa: BLE001
                    LOG.warning("kw fetch failed", extra={"params": params, "error": repr(exc)})

        # Pass 3: try /events — the 5m BTC markets are typically grouped under
        # an Event with many sub-markets.
        events_params: list[dict[str, str | int]] = [
            {"closed": "false", "limit": 100, "tag": "crypto"},
            {"closed": "false", "limit": 100, "q": "bitcoin"},
            {"closed": "false", "limit": 100, "slug": "bitcoin"},
        ]
        for ev_params in events_params:
            try:
                resp = client.get("/events", params=ev_params)
                if resp.status_code == 200:
                    data = resp.json()
                    rows = data if isinstance(data, list) else data.get("data", [])
                    LOG.info("polymarket events", extra={"params": ev_params, "count": len(rows)})
                    events_records.extend(rows)
                else:
                    LOG.warning("events non-200", extra={"params": ev_params, "status": resp.status_code})
            except Exception as exc:  # noqa: BLE001
                LOG.warning("events fetch failed", extra={"params": ev_params, "error": repr(exc)})

        # Dedupe by id/condition_id if present
        seen: set[str] = set()
        dedup: list[dict[str, Any]] = []
        for r in all_records:
            key = str(r.get("id") or r.get("conditionId") or r.get("condition_id") or json.dumps(r, sort_keys=True)[:200])
            if key in seen:
                continue
            seen.add(key)
            dedup.append(r)
        all_records = dedup

        btc_records = _summarize_btc_filter(all_records)
        LOG.info("polymarket btc-like records", extra={"count": len(btc_records)})

    # Filter events for BTC 5m sub-markets
    btc_events: list[dict[str, Any]] = []
    for ev in events_records:
        haystack = " ".join(str(ev.get(k, "")) for k in ("title", "slug", "description", "ticker")).lower()
        if "bitcoin" in haystack or "btc" in haystack:
            btc_events.append(ev)

    # Drill into BTC events for nested markets (5m candles often appear as event sub-markets)
    btc_event_markets: list[dict[str, Any]] = []
    for ev in btc_events:
        for m in ev.get("markets", []) or []:
            if isinstance(m, dict):
                btc_event_markets.append(m)

    # Persist raw response + an annotated sample
    sample_payload = {
        "fetched_at": started,
        "gamma_url": GAMMA_URL,
        "total_records": len(all_records),
        "btc_like_records": len(btc_records),
        "events_records": len(events_records),
        "btc_events": len(btc_events),
        "btc_event_markets": len(btc_event_markets),
        "all_records_keys_seen": _summarize_keys(all_records),
        "btc_records_keys_seen": _summarize_keys(btc_records),
        "events_keys_seen": _summarize_keys(events_records),
        "btc_event_market_keys_seen": _summarize_keys(btc_event_markets),
        "sample_active_market": all_records[0] if all_records else None,
        "sample_btc_market": btc_records[0] if btc_records else None,
        "sample_btc_event": btc_events[0] if btc_events else None,
        "sample_btc_event_market": btc_event_markets[0] if btc_event_markets else None,
        "btc_events_titles": [e.get("title") for e in btc_events[:30]],
        "btc_event_market_questions": [m.get("question") for m in btc_event_markets[:30]],
        "btc_records_first_5": btc_records[:5],
    }
    sample_path.write_text(json.dumps(sample_payload, indent=2, default=str), encoding="utf-8")

    # Schema markdown
    lines = [
        "# Polymarket Gamma — schema probe",
        "",
        f"- Probed at: `{started}`",
        f"- Endpoint: `{GAMMA_URL}/markets`",
        f"- Total active markets sampled (deduped): **{len(all_records)}**",
        f"- BTC-like (mentions bitcoin/btc + up/down/5m): **{len(btc_records)}**",
        "",
        "## Top-level keys observed across all sampled markets",
        "",
        "| Key | Present in N records |",
        "|---|---|",
    ]
    for k, n in _summarize_keys(all_records).items():
        lines.append(f"| `{k}` | {n} |")

    if btc_records:
        lines += [
            "",
            "## BTC-like sample (first record, redacted)",
            "",
            "```json",
            json.dumps(btc_records[0], indent=2, default=str)[:2500],
            "```",
        ]
    else:
        lines += [
            "",
            "## BTC-like records",
            "",
            "**None matched the heuristic** in this probe.",
            "Action items:",
            "- Inspect the active sample (`data/raw/polymarket_probe.json`) by hand.",
            "- Try more keywords: 'will-bitcoin', 'btc-price', 'crypto-up-down'.",
            "- The 5m series may live behind a different endpoint (e.g. `/events` or",
            "  a CLOB market list). P2 implementation should investigate further.",
        ]

    if all_records:
        lines += [
            "",
            "## Active sample (first record, full payload)",
            "",
            "```json",
            json.dumps(all_records[0], indent=2, default=str)[:2500],
            "```",
        ]

    schema_md.write_text("\n".join(lines), encoding="utf-8")
    LOG.info(
        "polymarket probe done",
        extra={"sample_path": str(sample_path), "schema_md": str(schema_md)},
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
