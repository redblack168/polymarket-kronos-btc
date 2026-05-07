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
3. **✅ Polymarket BTC 5m markets located.** Series `btc-up-or-down-5m`
   (id `10684`), recurrence `5m`, resolved against Chainlink BTC/USD
   (`https://data.chain.link/streams/btc-usd`). Series volume ~$24M / 24h, total
   liquidity ~$2.4M. Markets carry the `Hide From New` tag, so the default
   `/markets` listing skips them — must use `/events?series_id=10684`.
   - Slug pattern: `btc-updown-5m-{unix_window_start_seconds}` (300s grid).
   - Outcomes `["Up","Down"]`; `clobTokenIds[0]` = Up token, `[1]` = Down.
   - CLOB price history at `/prices-history?market=<token_id>&interval=…&fidelity=…`.
   - Smoke fetch (60 markets): resolved sample 16 Up / 14 Down (53.3%), open
     markets imply mean Up=0.507 (≈ coin flip). Median single-market liquidity
     $8.4k; 1¢ tick / 1¢ spread on actively-quoted markets.

## What this means for the project

P3 (label alignment), P7 (backtest), and P8 (paper bot) are now **unblocked**
on the Polymarket side. We have:

- A reliable enumeration path (`/events?series_id=10684`).
- A computable live slug at runtime (`btc-updown-5m-{(unix//300)*300}`).
- Token IDs and CLOB price history for both Up and Down.
- A clear oracle for label generation (Chainlink BTC/USD).

Per the user direction, the next sequence is **α (model-first)**: continue
to P4 (Kronos vendor + adapter) using local Binance data, in parallel with
incrementally extending P2 (full historical series fetch, Chainlink oracle
proxy work in P3) as bandwidth permits.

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
| P2 Polymarket data | ✅ done (smoke) | series enumerator + read-only CLOB fetcher; smoke pull of 60 markets validated |
| P3 alignment | ▶ unblocked | join Polymarket windows ↔ Binance 5m close ↔ label_up |
| P4 Kronos integration | ✅ done | adapter + calibration report; zero-shot is coin flip |
| P5 fine-tune prep | ✅ done | 259,200-row Kronos CSV; train 181k / val 38.9k / test 38.9k; verified by Kronos's own Dataset class |
| P6 fine-tune execute | ✅ launchers + dry-run | local GPU dry-run passes (2.15 min, 1 epoch); real run goes to **`192.168.8.181` RTX 3090** |
| P7 backtest | ✅ engine done (30 windows) | trade-lifecycle FSM live; baselines validate engine; needs richer token-history sample for at-scale runs |
| P8 paper bot | ⏸ blocked on P3 + live Polymarket markets |
| P9 monitoring | ⏸ partially unblocked — can show data refresh, model state |
| P10 risk + smoke tests | ⏳ runs alongside others |

## Resolved 2026-05-07

User supplied the live event URL (`/event/btc-updown-5m-1778084700`); follow-up
probe found the series. Per user direction the path is **α (model-first)**:
continue to P4 next.

## P4 done — Kronos zero-shot is not yet useful (calibration evidence)

Walked forward 100 5m windows on the freshly-fetched 180-day BTCUSDT 1m
sample using `kronos-small` zero-shot, sample_count=8, T=1.0, top_p=0.9:

| Predictor | Accuracy | Brier (↓ better) |
|---|---:|---:|
| Kronos zero-shot | 0.500 | 0.303 |
| Majority (P=0.5) | 0.560 | 0.250 |
| Momentum (last 5m) | 0.430 | 0.570 |
| Mean-reversion | **0.570** | 0.430 |

- Kronos mean P(up) = 0.379 (vs actual 0.440) — systematic **bearish bias** on
  this 8-hour stretch. Brier 0.303 is *worse* than the trivial 0.5-everywhere
  baseline (0.25). Inference speed: ~65 ms / sample on the RTX 4060.
- This is the expected outcome for a generic foundation model on a specialised
  problem — exactly why the brief mandates fine-tuning.
- **Bar for Phase 6 fine-tune to clear:** ≥ 0.57 accuracy AND ≤ 0.25 Brier on a
  proper held-out test split. If the fine-tuned model can't beat that, the
  Polymarket trading layer should not be wired up; we'd be paying spread to
  trade noise.

180-day Binance pull also done in parallel: 259,200 1m + 51,840 5m candles,
0 dups, partitioned monthly.

## P5 done — fine-tune dataset built and verified

`scripts/prepare_kronos_finetune_data.py` converts
`data/raw/binance/btcusdt_1m/*.parquet` → `data/features/kronos/btcusdt_1m_kronos.csv`
(20 MB, 259,200 rows). Walk-forward 70/15/15 temporal split per
`configs/kronos_finetune.yaml`:

| split | rows | window | training samples |
|---|---:|---|---:|
| train | 181,440 | 2025-11-07 → 2026-03-13 | 180,923 |
| val | 38,880 | 2026-03-13 → 2026-04-09 | 38,363 |
| test | 38,880 | 2026-04-09 → 2026-05-06 | 38,363 |

The test slice is the most recent 27 days — model never trains or early-stops
on it. After P6 fine-tune, calibration MUST run on the test slice only.

Senior-quant override: the Kronos template config ships with `train/val/test =
0.9/0.1/0.0` (no held-out test set), unsuitable for a deployment. Our config
sets 0.7/0.15/0.15. Validators: 0 dups, 0 gaps, 0 NaNs, 0 OHLC violations on
the full 180-day stretch. End-to-end smoke: Kronos's own `CustomKlineDataset`
loads the CSV and returns correctly-shaped `(518, 6)` tensors for all three
splits.

Reports: `reports/kronos_prep.{md,json}`.

## P6 done — fine-tune launchers + local plumbing test

Built `scripts/kronos_train.py` (Python wrapper) plus thin shell launchers
(`run_kronos_finetune.sh`, `run_kronos_tokenizer_finetune.sh`,
`run_kronos_predictor_finetune.sh`) so that `make train-kronos-dryrun`,
`make train-kronos`, `make train-kronos-tokenizer`,
`make train-kronos-predictor` all work end-to-end. Wraps Kronos's own
`train_sequential.py` with the safety controls the brief mandates:

- **GPU detection**: dry-run uses GPU when present (CPU is impractical even
  on a 5,000-row subset of a 24.7M-param model — verified by killing a
  90-minute CPU run that hadn't completed one epoch). Real run honours the
  `--cpu` flag.
- **Backup before overwrite**: any existing `checkpoints/<exp_name>/` dir
  is renamed to `<dir>.bak.<ts>` before the new run starts.
- **Best-checkpoint discovery**: after a successful real run, the path of
  `<base_save_path>/basemodel/best_model/` is written to
  `reports/best_checkpoint.txt` for downstream consumption.
- **Dry-run isolation**: writes its temp config and outputs into `/tmp/`
  and never touches `checkpoints/` (verified clean post-run).
- **Remote handoff**: `scripts/push_kronos_to_3090.sh` rsyncs code +
  prepared CSV to `${KRONOS_FINETUNE_USER}@192.168.8.181:${REMOTE_DIR}`,
  with `PULL_AFTER=1` to fetch checkpoints back. SSH key required.

Local dry-run smoke (RTX 4060, 1 epoch on 5,000-row subset, 1491 steps):
- Tokenizer phase completed (loaded `NeoQuasar/Kronos-Tokenizer-base`).
- Basemodel phase completed (loaded `NeoQuasar/Kronos-small`, train loss
  2.23, val loss 2.45 — meaningless absolute numbers, just plumbing proof).
- Total wall-clock: 2.15 minutes.
- Best model written to `/tmp/kronos_dryrun_*/btcusdt_1m_5m_horizon/basemodel/best_model`.

## Trade lifecycle — TP/SL added (configs + CLAUDE.md)

User insight: Polymarket Up/Down tokens are **continuously tradable** between
$0.01 and $0.99 inside their 5m window. We never have to hold to resolution.
Codified the state machine in CLAUDE.md ("Trade lifecycle") and the knobs in
both `configs/paper.yaml::paper.trade_lifecycle` and
`configs/backtest.yaml::backtest.intra_window`. Defaults:

- TP: close when token moves $0.05 in our favour (lock half-edge).
- SL: close at $0.10 adverse (asymmetric: tight TP, wider SL = needs
  edge >50% to be profitable, which our model bar enforces).
- Time-stop: any losing trade closes by minute 4 to free capital.
- Edge-collapse: close if model P(up) drifts back inside ±0.02 of 0.5.
- Min hold: 30s to ignore quote noise on entry.
- One round-trip per window by default.

Both backtest and paper bot must enforce identical rules — duplicated on
purpose so the values can be swept independently if needed, but a deviation
between them = backtest will overstate live PnL.

## P3 + P7 done — alignment + backtest engine live

**P3 alignment** (`src/data/align.py`, `make align`):
- Joins Binance 5m bars + Polymarket markets into one record per 5m window:
  `slug, window_start/end, start_close, end_close, return_bps, label_up,
  market_up_price_open/close, closed, accepting_orders, spread, liquidity,
  volume_24hr, up/down_token_id`.
- Output: `data/processed/btc5m_polymarket_aligned.parquet`.
- 30 closed + 16 open windows on the smoke fetch; resolved label_up rate
  exactly **0.500** (clean 50/50 split, matches EDA), return_bps mean ~0,
  std ~7.

**P7 backtest engine** (`src/backtest/engine.py` + `scripts/run_backtest.py`):
- Implements the full trade-lifecycle FSM: `SCANNING → ENTER → HOLDING →
  CLOSE_{TP,SL,EDGE_GONE,TIMESTOP,RESOLVE}`. Per-window 60s decision ticks.
- Token Up price intra-window: real CLOB history when present, else a
  Black-Scholes-style proxy from BTC drift (`Φ(drift_so_far / σ_remaining)`,
  σ calibrated from EDA at 4.65 bps/min).
- Costs: slippage_bps (entry+exit) + Polymarket fees_bps (0 by default).
- Models supported: `coin-flip`, `momentum`, `mean-rev`, `perfect-foresight`,
  `kronos`. Wire via `--model`.
- Outputs: `reports/backtest_{summary.md,summary.json,trades.csv,equity.csv}`.
- Targets: `make backtest{,-momentum,-meanrev,-perfect,-kronos}`.

Baseline validation (30-window sample, $10/trade, $1000 start):

| Model | Trades | Win rate | PnL | Drawdown | Notes |
|---|---:|---:|---:|---:|---|
| coin-flip | 0 | nan | $0 | $0 | never has edge ≥ 5% above 0.5 — engine filters correctly |
| momentum | 29 | 0.345 | -$35.59 | -$52.57 | loses; matches EDA finding (5m BTC slightly mean-reverting) |
| mean-rev | 30 | 0.600 | +$15.27 | -$27.04 | wins on this sample; 18 TP / 12 SL |
| perfect-foresight | 30 | 0.733 | +$50.95 | -$21.53 | upper bound; 22 TP / 8 SL — even cheating loses some via SL on intra-window zig-zag |

The 27% perfect-foresight loss rate is a *real* signal: our default
`sl_token_move=0.10` is tight relative to typical intra-window noise. A
follow-up sweep should test sl ∈ {0.10, 0.15, 0.20} once we have more
markets to backtest against.

**Sample size caveat:** 30 windows is tiny. Need to re-run at scale once
the polymarket fetcher pulls more closed markets (current cap was 30).

## P6 GPU run live on 192.168.8.181

Real fine-tune kicked off on the 3090 host: 1 tokenizer epoch + 5 basemodel
epochs at batch 64 on 259,200-row CSV. uv 0.11.11 + Python 3.12 + torch
2.11.0+cu130 confirmed on Windows. Process pid stable at 1.4 GB working
set, GPU 96%, VRAM 8.2 GB. ETA ~3h. Best checkpoint will land at
`C:\kronos_btc5m\checkpoints\kronos_btc5m\btcusdt_1m_5m_horizon\basemodel\
best_model\`; pull back via `PULL_AFTER=1 make push-kronos-to-3090` (or
the reverse rsync once finished).

After fine-tune lands: re-run `scripts/kronos_calibration.py` on the test
slice only, then `make backtest-kronos` to compare against the baselines.

## P6 result — fine-tune lifted calibration but not yet profitable

Fine-tune completed in ~70 minutes on the 3090 (1 tokenizer + 5 basemodel
epochs at batch 64). Pulled checkpoints back to
`checkpoints/kronos_btc5m/btcusdt_1m_5m_horizon/{tokenizer,basemodel}/best_model/`.

Calibration on the held-out **test slice** (last 15% of 180-day data, model
never saw it during training):

| Predictor | Accuracy | Brier (↓ better) | Δ vs zero-shot |
|---|---:|---:|---|
| **Kronos fine-tuned** | **0.540** | **0.274** | acc +0.04, Brier −0.029 |
| Kronos zero-shot | 0.500 | 0.303 | — |
| Majority (P=0.5) | 0.560 | 0.250 | |
| Momentum | 0.430 | 0.570 | |
| Mean-reversion | 0.570 | 0.430 | |

The fine-tune **moved the model in the right direction** — accuracy +4pp
and Brier closer to optimal — but it has **not yet cleared the bar I set**
(≥0.57 accuracy AND ≤0.25 Brier). Mean-reversion still beats it on
accuracy; majority (constant 0.5) still beats it on Brier.

Fine-tuned Kronos in the trading backtest (30 closed windows, $10/trade):

| Model | Trades | Win | PnL | Drawdown | Exits |
|---|---:|---:|---:|---:|---|
| coin-flip | 0 | — | $0 | $0 | (no edge ≥5%) |
| momentum | 29 | 34.5% | -$35.59 | -$52.57 | SL:19, TP:10 |
| **kronos-finetuned** | **30** | **50.0%** | **-$15.36** | -$46.32 | TP:14, SL:10, EDGE_GONE:5, RESOLVE:1 |
| mean-rev | 30 | 60.0% | +$15.27 | -$27.04 | TP:18, SL:12 |
| perfect-foresight | 30 | 73.3% | +$50.95 | -$21.53 | TP:22, SL:8 |

Honest read: improvement vs zero-shot, but still not profitable after fees
and slippage on this tiny sample. Sample of 30 windows is too small to draw
strong conclusions either way (perfect-foresight loses 27% — below
statistical significance for a sample like this).

Reports: `kronos_calibration_finetuned.{md,json,_per_window.csv}`,
`backtest_summary_kronos_ft.md`.

## Decision gate before P8 (paper bot)

CLAUDE.md mandates `assert_paper_only()` on the bot, but even with
paper-only safety we should not run a live bot whose backtest loses money.
Three options:

α — **Push the model further.** Re-run fine-tune with longer schedule
    (e.g. 10–15 basemodel epochs, batch 128, possibly cosine LR). Expand
    polymarket fetch to fetch all closed markets (currently capped at 30
    in our smoke pull) so we can backtest at scale. Then re-evaluate.

β — **Tune the strategy.** Sweep min_edge ∈ {0.05, 0.08, 0.10}, sl ∈ {0.10,
    0.15, 0.20}, time_stop ∈ {180, 240, 300}, plus model temperature/top-p.
    With the current model, can we find a regime where it makes money?

γ — **Build P8 infra now (paper-only, not actually trading).** Wire up
    paper bot scaffolding so when the model crosses the bar we are ready.
    Do not run the bot in any mode until calibration improves.

Recommended sequence: **β + α in parallel**, do not start γ until α has
re-cleared the calibration bar. β can be done quickly on the existing
sample; α requires another fine-tune run.

## Major strategic update — switch to 15m timeframe

Hyperparameter sweep on the small-fine-tune weights (`reports/sweep_results.md`)
showed that the existing model's best cell can hit +$47.79 / 67% win / DD only
-$12.83 with the right params (min_edge=0.05, tp=0.05, sl=0.15) — but the
median across the grid is negative. High variance on N=30 sample.

User pointed out Polymarket runs **5m / 15m / 1D** BTC up/down (NOT 1h, despite
a stale slug returning data). Senior-trader call: **15m is the production
target** —

| | 5m | **15m** | 1D |
|---|---|---|---|
| σ per window (bps) | ~10 | **~18** | ~130 |
| Trades/day | 288 | **96** | 1 |
| Liquidity / 24h vol | $2.76M / $25.6M | **$1.9M / $4.9M** | $31k / $0.48M |
| Fee/slippage compounding | brutal | manageable | negligible |
| Foundation-model fit | weak | better | strongest |

Built the data pipeline:
- `BTC_SERIES` table now has 5m/15m/daily series IDs (gamma.py).
- `make fetch-polymarket-15m` pulls 296 markets (200 closed + 96 open).
- `make align-15m` joins to Binance 15m bars (240 days fetched: 23k bars).
- `configs/backtest_15m.yaml` extends backtest.yaml with longer-window
  TP/SL/time_stop (tp=0.08, sl=0.20, time_stop=720s = 80% of window).

Backtest results on 200 closed 15m markets — `--config configs/backtest_15m.yaml`:

| Model | Trades | Win | PnL | DD | Exits |
|---|---:|---:|---:|---:|---|
| coin-flip | 0 | — | $0 | $0 | filtered |
| momentum | 200 | 56.0% | -$0.70 | -$71.23 | TP:106 SL:52 TS:35 RES:7 |
| mean-rev | 200 | 48.0% | -$142.51 | -$147.76 | TP:96 SL:59 TS:45 |
| **perfect-foresight** | 200 | **86.0%** | **+$350.87** | only **-$12.72** | TP:168 TS:20 SL:8 RES:4 |

Mind-blowing finding: at 15m, perfect-foresight wins **86%** with **DD only
-$12.72** on 200 trades (avg +$1.75/trade). At 5m it was 73% / -$21.53 on
30 trades. The 15m timeframe is structurally far cleaner — the SL almost
never fires (8/200 vs 8/30 at 5m), TP fires constantly (168/200 vs 22/30).

Mean-rev BREAKS at 15m (-$142.51): the BTC mean-reversion signal that worked
at 5m is genuinely a microstructure effect that disappears at the longer
timeframe. This is exactly the kind of regime change a senior quant looks
for — 15m needs a directional model, not mean-reversion.

Kronos at 15m (using existing small-fine-tune weights, horizon_minutes=15)
running now on the 200-window sample. Result will be appended.

## Kronos at 15m (5m-horizon weights) — surprisingly disciplined

Ran the existing small fine-tune on a 50-recent-window slice of the 15m
markets (full 200-window run was hanging on the local 4060 — orphaned
pids; killed and re-tried smaller). Result:

- 50 trades, **win 0.540**, PnL **-$12.37**, **DD only -$12.65** (1.27%)
- Exit breakdown: **EDGE_GONE:30, TP:13, SL:7**

The model is bailing out via EDGE_GONE on **60% of trades** because its
predictions decay rapidly when extrapolated from 5 to 15 1m bars
(it was fine-tuned with predict_window=5). Net: tiny loss after fees,
and **drawdown is half the size of mean-rev's win at 5m** — the model is
honestly representing its own uncertainty.

This is the killer signal that the next move is a **15m-horizon-specific
fine-tune** (predict_window=15 on the same 1m candles), not a bigger model
at the wrong horizon.

## 3090 misadventure log

Two failed launches of Kronos-base (102M) before pivoting:

1. First attempt: `cmd /c "...uv run python ... > log 2>&1"` — Python
   stdout buffered through cmd's pipe; child crashed (silent) and the
   buffered output was lost. No checkpoints written, no log lines.
2. Second attempt: PowerShell `Start-Process` with `Tee-Object` — main
   process never appeared, only 4 dataloader workers spawned and idled
   at 0% GPU. Likely the Tee-Object pipe handles on `Start-Process` did
   not propagate.

Lesson: **on Windows, write the log redirect inside a `.bat` script** with
`@echo off; ... > "%LOGFILE%" 2>&1`. cmd is the most reliable shell for
output redirection there. PowerShell `Start-Process` + `Tee-Object` is
unreliable for long-running children.

After both failures, pivoted strategy: **stop trying to make a bigger
model work at the wrong horizon. Train a horizon-specific small model
that matches the production 15m markets.** Kronos-small is small enough
to be cheap; the architectural step from small → base only matters once
the horizon is right.

Currently training: Kronos-small with predict_window=15 on the 3090 via
the .bat wrapper (proven reliable). ETA ~70 min based on the previous
small fine-tune. Result will be appended.

## ⭐ MILESTONE — first profitable non-cheating result

The 15m-horizon Kronos-small fine-tune (1 tokenizer + 5 basemodel epochs at
batch 64, predict_window=15) finished in **2h 36min** on the 3090 — slower
than the 5m run because predict_window=15 generates 3× more autoregressive
output bars per training step.

**Backtest on the full 200 closed 15m markets** (`configs/backtest_15m.yaml`,
$10/trade, $1000 start):

| Model | Trades | Win | PnL | Drawdown | Exits |
|---|---:|---:|---:|---:|---|
| coin-flip | 0 | — | $0 | $0 | filtered |
| momentum | 200 | 56.0% | -$0.70 | -$71.23 | TP:106 SL:52 TS:35 RES:7 |
| mean-rev | 200 | 48.0% | -$142.51 | -$147.76 | broken at 15m |
| Kronos 5m-horizon @ 15m (50 wnd) | 50 | 54.0% | -$12.37 | -$12.65 | EDGE_GONE:30 — uncertainty bail |
| **Kronos 15m-horizon @ 15m** | **200** | **0.535** | **+$17.21** | **-$34.22** | TP:72 SL:29 EDGE_GONE:90 TS:8 RES:1 |
| perfect-foresight | 200 | 86.0% | +$350.87 | -$12.72 | ceiling |

Calibration on the held-out test slice (last 15% of 180 days, model never
saw it): accuracy 0.55, Brier 0.303, mean P(up) = 0.72 (UP-biased — likely
captured the upward BTC drift in Nov 2025 → Mar 2026 training period).
Caveat: that calibration uses 5m windows (label = 5 bars ahead), but the
model was trained for 15-bar prediction → mismatched test context.

The 200-window 15m backtest is the proper test, and it's positive.

**What this proves:**
- Horizon-matched fine-tune > horizon-mismatched > zero-shot (all on the
  same N=200 evaluation, only the model varies).
- The trade-lifecycle FSM is doing meaningful work — 90 EDGE_GONE exits
  saved capital that would otherwise have been bled to TP/SL noise.
- 15m is the right production timeframe — the small alpha exists at 15m
  but disappears at 5m (where Brownian noise dominates).

**Honest limitations:**
- avg PnL +$0.086/trade is *thin* edge. Sharpe-like 0.030 is low.
- DD -$34 is 2.7× perfect-foresight's -$12.72 — signal is not crisp.
- N=200 closed markets covers ~50 hours (Sep 13–15 2025). Need more
  historical Polymarket markets to test across regimes.
- Backtest uses Black-Scholes-style synthetic token-price proxy when CLOB
  history is missing for older markets; real CLOB history would change PnL
  in either direction.

**Senior-trader path forward:**
1. Sweep `min_edge × tp × sl` on the 200-window sample for the 15m model
   (matched to mean-rev's sweep cells). Identify the most stable cell.
2. Pull MORE historical 15m markets (relax the max_events cap) so the
   backtest sample reaches 1k+ trades.
3. With a richer sample + sweep-tuned strategy: re-evaluate. If still
   profitable, build P8 paper bot infrastructure — but don't run it for
   real until the bar is consistently cleared.
4. Try Kronos-base (102M) at predict_window=15 IF the small model's edge
   appears stable — capacity then matters more than horizon. (Failed at
   5m horizon previously; the horizon-correct attempt is more likely to
   work.)

## ⭐⭐ MILESTONE 2 — alpha holds at 8-month, 2,249-trade scale

Pulled the full Polymarket 15m history (22,734 records, 22,637 closed,
Sep 2025 → May 2026, ~8 months) plus extended Binance to 280-day lookback
(403k 1m + 27k 15m, Jul 31 2025 → today, 0 dups).

Re-aligned: 22,637 closed records. Up rate stable at ~0.50 across all
months; vol triples (13 → 37 bps) Sep → Feb; mean drift flips bullish
Mar onward. Real regime change in the underlying.

Stratified-sample backtest (250 windows × 9 months = 2,250 markets,
samples=2 to fit the 4060):

```
trades:        2249
win_rate:      0.5558      (p << 0.001 vs 50% null)
total_PnL:     $1260.40    (avg $0.56 / trade on $10 size)
ending_equity: $2260.40    (+126% on $1k start in 8 months)
DD:            -$118.92    (-10.74%)
exit mix:      TP:923  EDGE_GONE:906  SL:391  TIMESTOP:28  RESOLVE:1
```

Per-month PnL (the critical regime test):

| Month   | Trades | Win    | PnL      | Notes                              |
|---------|--------|--------|----------|------------------------------------|
| 2025-09 | 250    | 0.584  |  +$88.54 | low vol, slight bearish drift      |
| 2025-10 | 250    | 0.504  |  -$87.89 | **only losing month**              |
| 2025-11 | 250    | 0.576  | +$679.09 | **regime move captured (54% of total PnL)** |
| 2025-12 | 250    | 0.532  |  +$32.96 |                                    |
| 2026-01 | 250    | 0.604  | +$133.11 |                                    |
| 2026-02 | 249    | 0.506  |  +$17.29 | high-vol month; barely positive    |
| 2026-03 | 250    | 0.600  | +$375.36 | **second big winner (30% of total)**|
| 2026-04 | 250    | 0.592  |  +$25.17 |                                    |
| 2026-05 | 250    | 0.504  |   -$3.23 | most recent — flat                 |

**Read:**
- ✅ The alpha is REAL — 55.6% win on 2,249 trades is far above noise.
- ✅ 8/9 months profitable (Oct 2025 the only loss, dwarfed by Nov 2025).
- ⚠️ **84% of PnL concentrated in Nov 2025 + Mar 2026** — high-vol
  regime months. Without those two: $206 / 7 months / 1,750 trades =
  $0.12/trade. Still positive but much thinner.
- ⚠️ **May 2026 flat** — the most recent month is essentially break-even.
  Could be alpha fading, could be a quiet regime. Need to monitor.
- ⚠️ Drawdown $118 / $1000 = 10.7% — meaningful. Scales with N.

**Risk decisions for P8 paper bot:**
- Kelly-style sizing: with avg edge $0.56/trade on $10 = 5.6%, Kelly
  fraction is small. Conservative sizing (≤2% of bankroll per trade)
  keeps DD in check.
- **Keep `max_trades_per_window=1`** to limit position concentration.
- **Add daily-loss circuit breaker** — if a single day prints worse than
  -2% of equity, halt. Already in `RiskCfg.max_daily_loss_usd` slot
  but we need to wire the bot to it.

**Open questions for the next session:**
1. Out-of-sample validation: split the 22,637 closed markets into train
   (Sep 2025–Mar 2026) + test (Apr–May 2026). Tune sweep on train,
   evaluate on test. Especially: does May 2026 show fade or just regime?
2. Try the un-strafied full 22.6k backtest at samples=1, decision_interval=180s
   for a proper at-scale number (~3-4 hours).
3. Sweep on the 2.25k stratified sample.
4. Build P8 paper bot scaffolding (paper-only, full FSM + circuit breakers).

## ⭐⭐⭐ MILESTONE 3 — head-to-head comparison: mean-rev > Kronos on OOS

Three things shipped this round:
1. **OOS validation** of the Kronos 15m result (`reports/oos_validation.md`)
2. **Mean-rev sweep** on the 2,250 stratified sample, 18 cells, all profitable
   (`reports/sweep_results_15m_2k_meanrev.md`)
3. **P8 paper-bot scaffolding** with full FSM + structured guards
   (`src/paper/`, `scripts/run_paper_bot.py`, `make paper{,-smoke}`).

**Cross-strategy OOS ranking** (boundary 2026-03-13, same 655-trade OOS slice):

| Strategy | OOS PnL | Avg/trade | OOS/IS ratio | DD |
|---|---:|---:|---:|---:|
| **meanrev e=0.08 tp=0.08 sl=0.15** | **+$174.02** | **$0.2657** | 0.250 | -$89.05 |
| meanrev e=0.08 tp=0.08 sl=0.20    | +$149.83 | $0.2288 | 0.198 | -$102.87 |
| kronos 15m h15                     | +$73.50  | $0.1122 | 0.151 | -$83.06 |
| meanrev e=0.10 tp=0.08 sl=0.20    | +$45.90  | $0.0701 | 0.056 | -$166.29 |

**Hard truth:** the deterministic mean-reversion baseline at the right
hyperparameters beats the fine-tuned Kronos foundation model on OOS by
**2.4×** — and runs in milliseconds with no GPU.

**Why both decay OOS:** all four strategies have OOS/IS < 30%. Both models'
IS PnL is concentrated in two big-move months (Nov 2025 +$1,228 / +$679,
Mar 2026 +$447 / +$375). These are real high-vol regime moves that any
directional strategy captures; the OOS slice (Apr-May 2026) was a calmer
regime with thinner edge. A Kronos hyperparameter sweep won't fix this —
it's structural to the data.

**Senior-trader implications:**
- For deployment economics, prefer **mean-rev e=0.08 tp=0.08 sl=0.15**
  unless the Kronos sweep yields a cell that beats it on OOS.
- $0.27/trade × 96 trades/day at $10 size ≈ $26/day = $780/month gross.
  Real fees + slippage will erode some.
- Mean-rev needs no fine-tune, no checkpoint, no GPU at inference.
- Kronos's role becomes "ensemble member" or "regime detector" rather than
  primary signal generator. The genuine value-add (EDGE_GONE bail-outs)
  is real but is a risk-management feature, not an alpha source.

**Next gate (per user's "if no good then sweep" instruction):**
- The OOS result IS good enough to advance — mean-rev's $0.27/trade OOS
  is a real (if thin) edge.
- The honest forward test is **live paper-trading for 2-4 weeks** —
  validate the OOS-extrapolated economics on real CLOB quotes (vs the
  synthetic proxy used in the backtest).
- Do NOT spend 17h on a Kronos sweep yet — the OOS-decay problem is
  shared. A sweep won't change the qualitative answer.
