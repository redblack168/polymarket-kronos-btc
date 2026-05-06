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

## P2 — RESOLVED (2026-05-07, follow-up probe)

4. **Polymarket BTC 5m market discovery.** ✅ Resolved. The series exists and
   is heavily traded (~$24M / 24h volume); it didn't surface in the first
   probe because every market carries the `Hide From New` tag, so the default
   `/markets?closed=false&limit=100` listing skips it. Use `/events` with the
   series ID instead.
   - **Series:** `btc-up-or-down-5m`, id `10684`, recurrence `5m`, oracle
     Chainlink BTC/USD (`https://data.chain.link/streams/btc-usd`).
   - **Market slug pattern:** `btc-updown-5m-<unix_ts>` where `unix_ts` is the
     UTC start-of-window timestamp. End of window = start + 300s. So the live
     slug at time `T` is computable: `btc-updown-5m-{(int(T)//300)*300}`.
   - **Enumerate active series:** `GET /events?series_id=10684&closed=false&order=endDate&ascending=true&limit=N`.
   - **Resolved series:** same with `closed=true` to retrieve past resolved
     markets for label generation.
   - **Outcomes:** `["Up","Down"]` (in that order); `outcomePrices` mirrors.
   - **Token IDs:** in `clobTokenIds` on each market — Up token first, Down token second.
   - **CLOB price history:** `GET https://clob.polymarket.com/prices-history?market=<token_id>&interval=1d&fidelity=<seconds>`
     returns `{history: [{t: unix_ts, p: price}, ...]}`.
   - **Spread/liquidity (sample market):** spread 1¢, liquidity ~$15.5k,
     vol_24hr ~$2.8k per single 5m market — well-traded, tight book.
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
