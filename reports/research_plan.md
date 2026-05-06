# Research plan — BTC × Polymarket × Kronos

> Working doc, refreshed at the start of each phase.
> Last update: 2026-05-07 (post-P0, post-P1 smoke fetch, post-Polymarket probe).

## TL;DR — what we know after the first investigation pass

1. **Pipeline works.** Binance public klines fetcher (1m + 5m) is healthy: 7 days
   pulled with 0 dups, 0 OHLC violations, parquet partitioned by month. Ready
   to run for 180 days at any time.
2. **5m direction is a coin flip.** On a 7-day BTCUSDT sample, the unconditional
   up-rate is **49.88%**, lag-1 autocorr is **+0.031**, naive momentum and
   mean-reversion baselines sit at **47.64%** and **52.36%** respectively. Any
   model edge has to clear that bar AND overcome Polymarket spread/slippage.
3. **🚩 Polymarket BTC 5m Up/Down markets are not visible via the public APIs.**
   - Probed Gamma `/markets`: 700 active records sampled, **0 matched a 5m
     up/down BTC pattern** (what surfaces is `MicroStrategy sells by …`, `BTC
     hits $150k by …`, etc. — long-horizon bets).
   - Probed Gamma `/events` with `q=bitcoin` and `tag=crypto`: same outcome.
   - Scanned **20,000 CLOB markets** for slug patterns `up-or-down`, `5-minute`,
     `5min`, `5-min-`, `up-down`: zero genuine matches.
   - Raw probe artefacts: `data/raw/polymarket_probe.json`,
     `reports/polymarket_schema.md`.

## What this means for the project

The brief's premise — "trade Polymarket BTC 5m Up/Down markets" — needs an
upstream answer before P3 (label alignment), P7 (backtest), and P8 (paper bot)
can be implemented honestly. Implementing those phases without confirmed market
data would mean fabricating the trading surface, which violates the project's
"no fake labels / no fake backtest results" rule (CLAUDE.md).

There are three plausible explanations and each has a different next step:

| Hypothesis | What to do |
|---|---|
| (A) Markets exist but live behind a slug/tag we haven't tried (e.g. neg-risk markets, a specific event collection, or a pre-registered cron-issued market series). | Open the live Polymarket UI, find an active 5m BTC market by hand, copy the slug, and grep our probe results for it. One real example unlocks the whole alignment pipeline. |
| (B) Markets exist on a different platform (Polymarket's "trade" UI, not the prediction-market book), with a separate API. | Inspect the network tab on `polymarket.com/markets` while a 5m market is live. Document the actual endpoint. |
| (C) The 5m BTC market product does not exist in production today. | Pivot scope: keep building the BTC-direction forecasting stack (P1 + Kronos) but treat Polymarket integration as research-grade until a real market is identified. Backtest against synthetic 5m Up/Down outcomes derived from Binance directly (clearly labelled as synthetic). |

**Recommended path for now (default unless told otherwise):** continue building
the *model* side (Phases 4–6 Kronos integration and fine-tune prep) on Binance
data alone, with the alignment/backtest/paper layers gated until the Polymarket
market surface is confirmed. That sequencing keeps the most valuable work
moving while the upstream question gets answered, and avoids building anything
fake.

## What's runnable today

```bash
make fetch-binance-sample   # 7-day BTCUSDT 1m + 5m, ~1 minute
make fetch-binance          # 180 days (configured), ~2-3 minutes
uv run python scripts/eda_baseline.py            # baseline stats
uv run python scripts/probe_polymarket.py        # Polymarket schema dump
```

## Naive baselines a Kronos model has to beat

From `reports/baseline_eda.md` on the 7-day sample. These will be re-computed
on a 180-day window once the full fetch runs.

| Baseline | 5m accuracy | Notes |
|---|---:|---|
| Random | 0.5000 | reference |
| Majority class | 0.5012 | up rate 49.88%, slight down imbalance in this window |
| Last-direction (momentum) | 0.4764 | sample is mildly mean-reverting at 5m |
| Mean reversion | 0.5236 | best naive baseline; ≈2.4pp over coin flip |

Edge thresholds in `configs/{paper,backtest}.yaml` are set to **5%** by default.
That is a high bar in this regime: Kronos needs to be confidently +5pp better
than the implied Polymarket Up token price to fire, *after* slippage. Plan to
sensitivity-test 2–10% in P7.

## Statistical regime (5m BTCUSDT)

- σ(5m return) ≈ **10 bps**, σ(1m return) ≈ **4.7 bps**.
- Kurtosis ≈ 16 at 5m, 24 at 1m → **fat tails**, occasional outsized moves
  (min/max in the 7-day sample: −118 / +71 bps at 5m).
- Vol-of-vol: rolling 1h std of 5m returns has p10/p50/p90 ≈ 3.9 / 7.4 / 15.3
  bps. Suggests vol-aware sizing matters; a fixed-edge threshold will be too
  loose in calm regimes and too tight in volatile ones.
- Negative skew at 5m (−0.36): drops slightly heavier than rallies in this
  window. Worth re-checking on the 180-day pull.

## Open data questions (also tracked in `reports/open_questions.md`)

- Where are the BTC 5m Up/Down markets? (the headline)
- What's the typical Polymarket Up/Down spread on a live BTC market?
- Resolution oracle: Chainlink? Coinbase? Binance? — affects our P3 settlement proxy.
- Maker/taker fees on these markets (assume 0 bps until proven otherwise).
- Liquidity depth for any single 5m market — small slippage in the model is
  likely optimistic if the market thins out.

## Compute plan (two-tier)

| Role | Host | GPU | Used for |
|---|---|---|---|
| Local dev | this Arch laptop | RTX 4060 Laptop, 8 GB | code, tests, data fetch, **inference**, fine-tune CPU dry-runs |
| Fine-tune | Windows `192.168.8.181` | RTX 3090, 24 GB | Kronos tokenizer + predictor fine-tunes (P6 GPU step) |

P6 acceptance gate is a *local CPU dry run* of the training scripts, then the
GPU run is launched on `192.168.8.181`. Best ckpt copies back into
`checkpoints/kronos_btc5m/` here. `reports/best_checkpoint.txt` is the
single source of truth regardless of host. SSH user is set via the
`KRONOS_FINETUNE_USER` env var (not committed); host + remote dir live in
`configs/default.yaml::kronos.{finetune_host,finetune_remote_dir}`.

## Phases — practical sequencing given findings

| Phase | Status | Notes |
|---|---|---|
| P0 foundation | ✅ done | tests green, lint+types clean |
| P1 Binance fetcher | ✅ done | smoke fetch of 7d works; 180d ready |
| P2 Polymarket data | 🚧 partial | schema probe shipped; full fetcher gated on identifying the 5m markets |
| P3 alignment | ⏸ blocked on P2 confirmation |
| P4 Kronos integration | ▶ next | unblocked — only needs Binance data; runs locally on RTX 4060 |
| P5 fine-tune prep | ▶ unblocked once P4 lands; runs locally |
| P6 fine-tune execute | ▶ CPU dry-run local; **GPU run on `192.168.8.181` (RTX 3090)** |
| P7 backtest | ⏸ blocked on P3 OR pivot to synthetic-5m-Up/Down on Binance |
| P8 paper bot | ⏸ blocked on P3 + live Polymarket markets |
| P9 monitoring | ⏸ partially unblocked — can show data refresh, model state |
| P10 risk + smoke tests | ⏳ runs alongside others |

## Decision needed from the user

Choose one (or override):

- **Option α — pivot to model-first.** Build P4–P6 (Kronos) on Binance data,
  document Polymarket as deferred. Lowest risk. Unlocks fine-tuning of a
  generic BTC 5m direction predictor. Still no real-money exposure.
- **Option β — find the markets first.** Pause new code; spend time in the
  Polymarket UI/network tab to identify a real 5m BTC market, then resume
  P2/P3 with a concrete schema example. Best if we're confident the markets
  exist.
- **Option γ — synthetic Polymarket.** Build P3/P7/P8 against a synthetic 5m
  Up/Down market derived from Binance terminal close, clearly labelled as a
  research stand-in until real markets are wired. Gives an end-to-end paper
  bot today; defers the real-Polymarket plumbing.
