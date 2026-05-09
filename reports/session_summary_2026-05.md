# Project session summary — Polymarket × Kronos × BTC 15m

> One-page entry point for the next session. Captures the project arc,
> what's permanent value, what was learned, and where the work paused.

## Status as of last checkpoint

- **Branch**: `phase-1-binance-and-research`. 24+ commits.
- **Bot**: OFF, sentinel `logs/KILL` active.
- **Tests**: 22 passing, ruff + mypy clean across 35+ source files.
- **In-flight**: Kronos TIMESTOP+EDGE_GONE+200bps backtest (option B) running. Result will land in `reports/backtest_summary_kronos_optionB.md`.

## The arc — phases that shipped

| # | Phase | Status | Key artefacts |
|---|---|---|---|
| P0 | Foundation: scaffold, configs, logging, env, paper-only guard | ✅ | `src/utils`, `src/risk` |
| P1 | Binance fetcher (1m + 5m + 15m, parquet, validators) | ✅ | `src/data/binance.py`, `scripts/fetch_binance_btc_5m.py` |
| P2 | Polymarket Gamma + CLOB clients (read-only); 15m series enumerator | ✅ | `src/polymarket/`, `scripts/fetch_polymarket_btc5m.py` |
| P3 | BTC ↔ Polymarket alignment (5m and 15m timeframes) | ✅ | `src/data/align.py`, `scripts/align_btc5m.py` |
| P4 | Kronos integration (vendored, adapter, calibration) | ✅ | `src/kronos/adapter.py`, `scripts/kronos_calibration.py` |
| P5 | Fine-tune dataset prep (259k 1m rows → CSV in Kronos format) | ✅ | `scripts/prepare_kronos_finetune_data.py`, `configs/kronos_finetune.yaml` |
| P6 | Fine-tune execution (5m + 15m horizon both shipped on RTX 3090) | ✅ | `checkpoints/kronos_btc5m/btcusdt_1m_{5m,15m}_horizon/`, `scripts/run_kronos_*.sh` |
| P7 | Backtest engine with TP/SL/TIMESTOP/EDGE_GONE/RESOLVE FSM | ✅ | `src/backtest/engine.py`, `scripts/run_backtest.py`, `scripts/sweep_backtest.py` |
| P8 | Paper-trading bot (paper-only by code invariant) | ✅ | `src/paper/`, `scripts/run_paper_bot.py` |
| P9 | Streamlit / Rich dashboard | ⏸ unbuilt — would consume sqlite state |
| P10 | Risk guards + smoke tests | ✅ | `src/risk/guards.py`, 22 tests |

## Headline research findings

### Strategy backtest (mean-rev, TIMESTOP-only, 200 bps RT slippage)

| Metric | Value |
|---|---:|
| Sample (stratified 250/month × 9 months) | 2,250 trades |
| Win rate | 36% |
| Avg win | (asymmetric — entries at $0.05–$0.50 with binary payoff) |
| Avg loss | -$10 (full stake on RESOLVE losses) |
| Total PnL | +$3,331 |
| **EV/trade** | **+$1.48** |
| Max drawdown | -$260 (~11%) |
| OOS portion (Apr–May 2026, 655 trades) | +$0.71/trade, OOS/IS ratio 32% |

### Live paper-test result (mean-rev, 18 trades over 4 configs)

| Config | n | Cum | EV/trade |
|---|---:|---:|---:|
| v1 (60s + TP/SL=0.08/0.15) | 7 | -$13.69 | -$1.96 |
| Exp A (30s + bestBid mid) | 4 | -$15.62 | -$3.90 |
| Exp B1 (TIMESTOP-only — bug masked TP) | 4 | -$25.97 | -$6.49 |
| Exp B2 (TIMESTOP-only + 200bps slip) | 1 | -$10.00 | -$10.00 |
| **Total** | **18** | **-$60.59** | |

### Five real findings (any could explain the gap)

1. **Real Polymarket spread = 200 bps round-trip**, not 5 bps (40× backtest underestimate). Updated everywhere.
2. **Discrete polling can't catch $0.20+ intra-tick token gaps** during BTC moves. Both 60s and 30s polling lose the same way.
3. **CLOB `/prices-history` returns empty for 99% of past markets** — backtest cannot be retroactively validated against real prices.
4. **Mean-rev whipsawed in trending regime** — live test caught a bull run; the model kept fading and getting stopped.
5. **N=18 is too small to statistically reject backtest** — 2σ band on observed mean is ±$2.36; live mean -$3.37 is borderline.

### Five permanent infrastructure wins

These are reusable for any future strategy on this platform:

1. **Sentinel-file kill switch** — `make kill` / `make unkill`, file-based, can't be missed by running process.
2. **Orphan-position handler** — bot iterates ALL open positions each tick, resolves carryovers across restarts.
3. **Closed-market lookup fallback** — Gamma `/markets?slug=` filters `closed=false` by default; we fall back to `closed=true` for resolved markets.
4. **Re-entry block enforced** — bot mirrors backtest engine semantics via `state.closed_trade_exists_for_slug()`.
5. **Realistic slippage everywhere** — `slippage_bps=100` one-side / 200 RT in configs and bot defaults.

## Reports — primary references

| Path | What's in it |
|---|---|
| `reports/research_plan.md` | Ongoing project plan, decisions, current state |
| `reports/baseline_eda.md` | BTC 5m statistical baseline (up rate, σ, autocorr) |
| `reports/polymarket_schema.md` | Polymarket Gamma schema discovery |
| `reports/kronos_calibration_finetuned.md` | 5m-horizon Kronos held-out calibration |
| `reports/kronos_calibration_15m_horizon.md` | 15m-horizon Kronos calibration |
| `reports/oos_validation.md` | First OOS split of Kronos 200-window backtest |
| `reports/sweep_results_15m_2k_meanrev.md` | Mean-rev hyperparameter sweep on 2,250 sample |
| `reports/oos_compare.md` | Cross-strategy OOS comparison (mean-rev > Kronos) |
| `reports/backtest_summary_15m_meanrev_ts_real_slip.md` | TIMESTOP-only at realistic slippage (+$1.48/trade) |
| `reports/oos_meanrev_timestop_only.md` | OOS validation of TIMESTOP-only |
| `reports/live_test_postmortem_2026-05-08.md` | First-day live-test postmortem |
| `reports/final_live_test_report_2026-05-09.md` | **Final live-test report** (all 4 configs, 18 trades) |
| `reports/production_runbook.md` | Production runbook with checkpoints + escalation |

## Final research result — option B verdict

Ran 15m-horizon Kronos through the same TIMESTOP+200bps pipeline that gave mean-rev +$1.48/trade, with `edge_collapse_threshold=0.02` keeping the Kronos EDGE_GONE bail-out active.

| Config | Trades | Win | EV/trade | OOS avg/trade | DD |
|---|---:|---:|---:|---:|---:|
| Mean-rev TS-only +200bps | 2,250 | 36% | **+$1.48** | **+$0.71** | -$260 (12%) |
| Kronos TS+EDGE_GONE +200bps | 2,248 | 47% | +$0.51 | +$0.16 | -$168 (15%) |

**Kronos lost on EV** despite higher win rate (47% vs 36%) and lower DD ($168 vs $260). Diagnosis: **EDGE_GONE fired on 80% of Kronos trades** (1,789 / 2,248), capping both losses AND winners before the asymmetric binary payoff materialized. Mean-rev never bails, so it captures more big wins.

**OOS validation crystallized the finding:** mean-rev is 4.4× better OOS than Kronos+EDGE_GONE. The "EDGE_GONE may handle trending regimes better" hypothesis was wrong — EDGE_GONE bails on everything, good and bad.

## Final landing — option C

The research is complete. Mean-rev TIMESTOP-only at realistic 200 bps slippage is the strongest backtest configuration found. Live test of that exact configuration showed -$3.37/trade over 18 trades — within 2σ of the backtest expectation but with strong indications that the BSM proxy used in the backtest underestimates real Polymarket gap dynamics.

**Path forward for any future continuation:**

1. **Real-data backtest** is the only honest validation gate, but Polymarket archives prices: only forward-accumulated CLOB data can serve. Run the bot at very small size ($1/trade) for several weeks to accumulate real history; re-backtest then.
2. **Different timeframe**: daily contracts (despite earlier reservations) may be more amenable to discrete polling. Liquidity is thin but contemplating the strategy without intra-window slippage is meaningful.
3. **Different market**: this platform generalizes to any Polymarket Up/Down series. The structural finding (200 bps spread + gap dynamics) applies to all of them; need a market where the model has bigger edge to overcome.

The platform is **production-ready research infrastructure**, not a deployable trading system.

## Operational notes for next session

- Kronos backtest in flight; PID chain visible via `ps -ef | grep run_backtest`.
- `logs/KILL` sentinel currently active — clear with `make unkill` before next bot run.
- Bot defaults now use realistic 100 bps one-side slippage. Old backtest reports used 5 bps; ignore those numbers.
- If pulling fresh CLOB data: `scripts/pull_clob_history.py` works but Polymarket `/prices-history` returns empty for past markets. Real history accumulates only forward, as the bot trades.
- Two-tier compute: local RTX 4060 8 GB for inference + dev; RTX 3090 24 GB on `192.168.8.181` (user `colaxuebi`) for fine-tunes via `make push-kronos-to-3090`.

## What this project IS

A **research-grade, paper-only Polymarket BTC 15m trading platform**. End-to-end: data fetch → align → backtest with realistic costs → live paper-trade with FSM + circuit breakers. 22 tests gating the safety invariants. The infrastructure is solid and reusable.

## What this project IS NOT

A profitable trading system. Live-tested four config variants of the mean-rev strategy at $10/trade; all four were negative-EV in live. The backtest's edge appears to be either real-but-thin (lost in N=18 sample variance) or an artifact of the BSM-style token-price proxy that can't be retroactively validated. **Real-money deployment is not approved by this work.**
