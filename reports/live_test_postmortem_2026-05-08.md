# Live paper-test postmortem — 2026-05-08 (mean-rev v1)

> **Result: HALTED at -$23.69 cumulative / 8 closed trades after ~2 hours
> live.** Strategy not viable as configured. Three actionable findings.

## Run summary

- **Bot**: `mean-rev` model on `btc-up-or-down-15m` (Polymarket series 10192)
- **Sizing**: $10/trade, max 1 trade/window, 60s decision interval
- **Production cell**: edge=0.08, tp=0.08, sl=0.15, time_stop=720, min_hold=60
- **Started**: 2026-05-08 ≈ 06:24 UTC (after 5 bug fixes from 1st-attempt shake-out)
- **Halted**: 2026-05-08 ≈ 08:01 UTC, ~1h37 of live trading
- **Bugs caught and fixed during the run** (5):
  1. `time_stop_seconds=240` stale 5m default → 720
  2. `re_entry_blocked` not enforced in bot → added `closed_trade_exists_for_slug()` check
  3. KillSwitch read env at startup only → switched to sentinel file `logs/KILL`
  4. Bot only checked current-slug positions → orphan loop runs every tick
  5. Gamma `/markets?slug=` filters `closed=false` → fallback to `closed=true`

## Trade ledger

| # | Slug (ts) | Side | Reason | Entry | Exit | PnL | Held |
|---|---|---|---|---:|---:|---:|---:|
| 1 | …220900 | DOWN | SL | $0.4752 | $0.2849 | **-$4.01** | 243s |
| 2 (orphan) | …220000 | UP | RESOLVE | $0.0335 | $0.0000 | **-$10.00** | 893s |
| 3 | …221800 | UP | SL | $0.2951 | $0.0450 | **-$8.48** | 244s |
| 4 | …222700 | DOWN | TP | $0.4952 | $0.7146 | **+$4.43** | 244s |
| 5 | …223600 | DOWN | TP | $0.5153 | $0.6847 | **+$3.29** | 122s |
| 6 | …224500 | DOWN | TP | $0.3552 | $0.4848 | **+$3.65** | 305s |
| 7 | …225400 | DOWN | SL | $0.4652 | $0.1249 | **-$7.31** | 122s |
| 8 | …226300 | DOWN | SL | $0.4952 | $0.2349 | **-$5.26** | 244s |

## Stats

**Full sample (all 8):**
- Cumulative: **-$23.69**
- Win rate: 37.5% (3/8)
- Avg win: +$3.79
- Avg loss: -$7.01

**Clean sample (excl. orphan, 7 trades):**
- Cumulative: **-$13.69**
- Win rate: 42.9% (3/7)
- Avg win: +$3.79 / Avg loss: -$6.26
- Loss/win ratio: 1.65×
- Required win rate to break even: 62.3%
- **Live EV/trade: -$1.96**

**Backtest expected (200-trade strat sample, mean-rev e=0.08 tp=0.08 sl=0.15):**
- Win rate: 56.7%
- Avg PnL: +$0.83/trade
- DD: -$162

**Live vs backtest:**
- Win rate: 43% vs 57% (-14pp)
- Avg loss: $6.26 vs ~$1.50 (4× worse)
- Avg win: $3.79 vs ~$2.00 (+90% better — model picks correctly when it picks)
- EV: **-$1.96 vs +$0.83 = backtest overstated edge by $2.79/trade**

## Three actionable findings

### Finding 1 — Live SL slippage is 4× backtest assumption

The single biggest model error. With 60s decision intervals, the bot exits at
the post-tick price, not at the SL trigger. Polymarket Up/Down tokens routinely
move $0.10-$0.30 in a single 60s tick during BTC directional moves. Examples:

| Trade | sl=$0.15 trigger | Actual exit move | Excess |
|---|---|---|---|
| 1 | -$0.15 | -$0.19 | -$0.04 (small slip) |
| 3 | -$0.15 | -$0.25 | -$0.10 (one tick, $0.13 jump) |
| 7 | -$0.15 | -$0.34 | -$0.19 (one tick, $0.34 jump!) |
| 8 | -$0.15 | -$0.26 | -$0.11 |

The Black-Scholes-style proxy in the backtest engine assumes smooth token
re-pricing; real Polymarket ticks during regime moves are much sharper.

### Finding 2 — Mean-rev gets whipsawed in trending markets

The 8-trade window saw BTC trending up steadily (entries 4-8 all DOWN side
because last-5m was always rising). When the trend ROLLS OVER cleanly, mean-rev
catches it (#4, #5, #6 = three TPs in a row). When the trend CONTINUES, mean-rev
takes max-loss SLs (#7, #8). Live test caught both regimes.

This isn't a model bug — it's a known mean-rev failure mode. The strategy needs
either:
- A regime detector to skip trending periods
- A wider sl + smaller size (ride out continuations)
- A trend-following companion model in an ensemble

### Finding 3 — Polymarket pricing is noisier than backtest models

For the entries near $0.05-$0.50 token price, real Polymarket repricing during
a BTC move is much faster and bigger than our calibrated proxy assumed. This
isn't slippage in the broker sense — it's the market's information processing
speed exceeding our polling rate. Same issue affects entries: trades 1, 3, 7, 8
all entered at "calm" up_prices that moved violently within 1-4 minutes.

## Decision: do NOT increase live size or attempt real money

The runbook required avg/trade ≥ $0.20 over Day 1 to consider scaling — we're
at -$1.96/trade. **Strategy as-configured is structurally unprofitable in this
regime.**

## What to try next (in priority order)

### A — Faster polling (cheapest test)
Drop `decision_interval_seconds` from 60 → 10. Same strategy, finer SL trigger.
Hypothesis: cuts avg loss from $6.26 toward backtest's $1.50. Cost: 6× more
Gamma+CLOB API calls/window — fine for paper, would need to budget for live.

### B — Asymmetric polling
Hold positions: poll every 5-10s.
Idle (between positions): poll every 60s.
Same data costs as today, faster SL response.

### C — Regime-aware sizing
Compute realised vol of last hour BTC; reduce size or skip when σ above
thresholds. Mean-rev fails in directional moves; ride them out smaller.

### D — Re-anchor backtest with real CLOB history
The 22,637-window 8-month sample used the BSM proxy for older markets without
CLOB history. Re-pull token-price history for ALL markets (not just the 30
smoke samples), re-run backtest. The OOS edge of $0.27/trade may be much
smaller (or different) when the SL slip is modeled correctly.

### E — Switch back to Kronos with a confidence gate
Kronos's EDGE_GONE exits showed in earlier backtest results — they bail out
of trades when the model loses confidence, BEFORE the price collapses to SL.
Mean-rev has no such mechanism (deterministic). Re-running Kronos with the
same live infrastructure (and the new orphan/sentinel/etc. fixes) is worth
testing — Kronos's slower-but-confidence-aware decisions may be the right
fit when SL slippage is brutal.

## Recommended next experiment

**Test A (faster polling) first**, on the same paper bot, no code changes
beyond `--decision-interval-seconds 10`. ~6 hours of paper-trading should
yield 30-50 trades — enough to compare avg_loss against today's run with
high confidence. If avg_loss drops to ~$3 or less, the strategy is back in
break-even range and worth scaling. If not, move to E (Kronos with confidence
gate).

## Bug fixes that improved the system regardless

The 5 bugs caught during this run were a real win:
- Sentinel-file kill switch is now reliable (`make kill`/`unkill`)
- Bot handles orphan positions across restarts
- Gamma client fetches resolved markets correctly
- Re-entry blocking enforced (matches backtest engine)
- Production HP defaults locked in (15m time_stop, etc.)

22 unit tests now cover these guards. The infrastructure is sound; the
**strategy parameters** are what need iteration.
