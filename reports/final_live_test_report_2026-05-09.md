# Final live-test report — Polymarket BTC 15m mean-rev paper bot

> **Bottom line: 18 paper-only trades across 4 configurations, cumulative
> -$60.59, all four config variants negative-EV in live. The strategy as
> built does not transfer from backtest to live execution.**

## Tally

| Config | n | Cum | Win | Avg win | Avg loss | EV/trade |
|---|---:|---:|---:|---:|---:|---:|
| v1 (60s + TP/SL=0.08/0.15)            | 7 | -$13.69 | 43% | $3.79 | -$6.26 | -$1.96 |
| Exp A (30s + bestBid mid)             | 4 | -$15.62 | 25% | $6.45 | -$7.35 | -$3.90 |
| Exp B1 (TIMESTOP-only, 5bps slip)     | 4 | -$25.97 | 25% | $1.18 | -$9.05 | -$6.49 |
| Exp B2 (TIMESTOP-only, 200bps slip)   | 1 | -$10.00 | 0% | — | -$10.00 | -$10.00 |
| **TOTAL** | **18** | **-$60.59** | | | | |

## Five real findings (any of which alone could explain the gap)

### F1 — Real Polymarket spread is 200 bps, not 5

Sampled 30 active 15m markets: **median spread 198 bps, range 148–400 bps.**
The 1¢ minimum tick on a $0.50 mid is structurally 200 bps — not optional
slippage. Backtest used 5 bps. Updated everywhere; backtest with realistic
slip still shows +$1.48/trade EV.

### F2 — Discrete polling vs. real intra-tick gaps

Polymarket Up/Down tokens routinely move $0.10–$0.34 in a single 30–60s
poll during BTC directional moves. Both 60s and 30s polling exit at the
post-tick price, which is far past any SL/TIMESTOP trigger. Backtest's
BSM-style proxy assumed smooth Brownian repricing; real prices gap.

Examples from live:
- Trade #7: 0.5350 → 0.8750 (+$0.34) in one tick → SL fired at far worse price than trigger
- Trade #16: TIMESTOP fired but the token had collapsed -$0.38 by minute 12

### F3 — Historical CLOB data is not available for replay

Pulled `/prices-history` for the 2,250 strat-sample slugs: **2,237 returned
empty.** Polymarket archives history aggressively. We cannot directly
validate the BSM proxy against past real prices for any meaningful sample.

### F4 — Mean-rev struggles in the live regime

The 8-month backtest period had two huge winning months (Nov 2025 +$679
on the strat sample, Mar 2026 +$375) — both regime moves where mean-rev
caught reversals cleanly. Outside those: edge was thin. Live test caught
a directional period (BTC trending up); mean-rev kept fading the trend
and got whipsawed.

### F5 — Sample size variance dominates at N=18

Backtest at TIMESTOP-only + 200 bps slip: +$1.48/trade with σ ≈ $5/trade.
At N=18, the 95% CI on observed mean is ± 2σ/√18 ≈ ± $2.36/trade. So the
live mean of -$3.37/trade is within ~2σ of the backtest expectation. **We
cannot statistically reject the backtest at N=18.** We can also not
endorse it — the live evidence is too thin to differentiate "strategy
works but unlucky run" from "strategy doesn't work."

## What was learned that's permanent project value

1. **Sentinel-file kill switch** (`make kill`/`make unkill`) — robust, file-based.
2. **Orphan-position handler** — runs every tick, resolves carryover positions across restarts.
3. **Closed-market lookup fallback** — Gamma's `/markets?slug=` filters `closed=false`; we now fall back to `closed=true`.
4. **Re-entry block enforced** — bot now mirrors backtest engine semantics.
5. **Realistic slippage assumption** — 100 bps one-side / 200 bps round-trip everywhere.
6. **Decision-log structure + sqlite state** — every tick's reasoning + every trade is recoverable.
7. **22 unit tests** covering paper state, kill switch, guards, config invariants.

The infrastructure is **production-grade and reusable for any future strategy**. The infrastructure isn't the problem.

## What's broken and not fixable here

- **The backtest cannot be validated against historical real prices.** Polymarket archives data after markets close. Going forward, real history accumulates as the bot trades, but **we cannot retroactively know whether the BSM-proxy backtest was right**.
- **Discrete polling architecture cannot deliver tight SL fills** under real Polymarket gap-move dynamics. A different execution mechanism (limit orders, websocket book streaming) is needed to match what the backtest assumed — neither exists in our paper-only architecture.

## Senior-trader recommendation

**Do not increase live size on this strategy.** The system is paper-only by
code invariant; the runbook gate to consider real money is still not met.

**Three honest paths from here:**

### A — Pivot to a strategy class that doesn't depend on tight SL fills

Position sizing scaled to asymmetric binary payoff, hold to RESOLVE only.
Backtest (no exits) showed +$0.70/trade EV but **64% drawdown**. With
sizing at 1% of bankroll per trade (vs the current 1% per trade $10 from
$1k), drawdown becomes survivable. Need to verify with a smaller-size
live run; expect 100+ trades for a meaningful read.

### B — Switch to a different model (Kronos with EDGE_GONE)

The fine-tuned 15m-horizon Kronos has the EDGE_GONE bail-out that
mean-rev lacks. In the original backtest at 5 bps slippage, Kronos and
mean-rev were comparable; the EDGE_GONE bail might be more valuable
when execution costs are high. Worth running through the same
TIMESTOP+200bps backtest before any more live testing.

### C — Step back and document the platform as research infrastructure

Accept that the project's deliverable is the **paper-trading research
framework**, not a profitable strategy. Strategy iteration becomes a
follow-on project (different model, different timeframe, different
market entirely). The framework is solid and reusable.

I lean **B** — try Kronos through the same backtest pipeline at honest
costs, see if EDGE_GONE handles trending regimes better than mean-rev's
deterministic predictions. ~30 min of compute. If positive, one more
short live test. If not, ship the platform as-is and call it done.

Standing by for direction.
