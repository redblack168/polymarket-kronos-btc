# Open questions

Living document. Append new entries as they appear; never silently make schema or
behaviour assumptions.

## P0

1. **Reference doc unavailable.** `Quant Trading Model Fine-Tuning.docx` was not
   present anywhere on disk at scaffold time. Building from the user's prompt + the
   public Kronos repo. **Action:** if/when the doc is supplied, re-read and
   reconcile any divergent assumptions (especially fine-tune hyperparams in P5/P6).

## P1 (deferred — list before implementing)

2. **Binance "amount" column.** User brief lists `amount` as a required column.
   Binance public klines return `quote_asset_volume` (the trading value in USDT),
   which is the closest match. **Plan:** map `amount := quote_asset_volume` and
   document in `src/data/binance.py` docstring.
3. **Rate limits.** Binance public weight limit is 1200/min for kline endpoint;
   each 1000-candle page costs weight 2. With `lookback_days=180` for both 1m and
   5m, the fetcher needs ~260 + ~52 pages = ~624 requests. Well within budget but
   tenacity retries should still handle 429 with exponential backoff.

## P2 (CRITICAL — answered partially by 2026-05-07 probe)

4. **Polymarket BTC 5m market discovery — markets not visibly enumerable.**
   - **Status:** *blocking*. Probed Gamma `/markets` (700 active records),
     Gamma `/events` (200 records, multiple keyword filters), and CLOB
     `/markets` (20,000 records scanned for slug patterns `up-or-down`,
     `5-minute`, `5min`, `5-min-`, `up-down`). **Zero matches** for a BTC 5m
     up/down candle market.
   - **Hypotheses:** (a) markets live behind a slug we haven't tried; (b) they
     live behind a different endpoint; (c) the 5m BTC product does not exist
     in production today.
   - **Action:** find one real 5m BTC market in the Polymarket UI by hand,
     copy its slug, and re-run a targeted probe. Until then P3/P7/P8 are
     gated.
   - **Artefacts:** `data/raw/polymarket_probe.json`,
     `reports/polymarket_schema.md`, `reports/research_plan.md`.
5. **Token-price history endpoint.** CLOB exposes `/prices-history` for a market;
   confirm path and parameters at fetch time. Save the raw response alongside the
   normalized JSONL so schema drift is visible.
6. **Resolution source.** Polymarket BTC markets resolve against an oracle. The
   exact oracle (Chainlink? Coinbase? Binance?) needs verification per market.
   Until verified, `src/data/oracle_proxy.py` uses Binance close as a proxy and
   logs a warning.

## P4 (deferred — verify before coding)

7. **Kronos API surface.** The user's brief references `KronosPredictor`. Before
   writing the adapter, read `vendor/Kronos/examples/` to confirm the actual
   class name, constructor args, and predict signature.
8. **Kronos checkpoint location.** `kronos-mini` and `kronos-small` weights are
   distributed via Hugging Face. Confirm the exact HF repo IDs at clone time.
9. **VRAM budget.** RTX 4060 Laptop has 8 GB. `kronos-mini` should fit easily for
   inference; `kronos-small` may be borderline. Fine-tune feasibility is a P6
   open question — likely need gradient checkpointing or smaller batch.

## P7/P8 (deferred)

10. **Polymarket fee model.** Current assumption: 0 bps Polymarket taker fee on
    BTC market. Verify before running real backtests.
11. **Settlement skew.** Polymarket resolves on a single oracle price; Binance
    close may differ. Track the divergence in P3 alignment so P7 backtest can
    optionally use the oracle price instead of Binance close.
