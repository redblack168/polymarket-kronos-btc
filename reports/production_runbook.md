# Production runbook — Polymarket BTC 15m paper bot

> **Paper-only, by code invariant** (`PAPER_ONLY = True` in `src/risk/guards.py`).
> Live execution does not exist; the CLOB client raises `NotImplementedError` on
> the live branch. This runbook describes the **paper-trading deploy** that
> validates the OOS-extrapolated economics on real Polymarket quotes.

## Strategy summary

- **Series**: `btc-up-or-down-15m` (Polymarket series id `10192`, 15-minute resolution)
- **Primary model**: deterministic mean-reversion (`mean-rev`) — won the
  cross-strategy OOS comparison vs a fine-tuned Kronos at the same boundary
  (`reports/oos_compare.md`). No GPU at inference.
- **Hyperparameters** (production cell, from `reports/oos_compare.md`):
  - `min_edge = 0.08` — only enter when |p_up_model − up_token_price| ≥ 0.08
  - `tp_token_move = 0.08` — close at $0.08 favourable token-price move
  - `sl_token_move = 0.15` — close at $0.15 adverse move
  - `time_stop_seconds = 720` — close any losing trade by minute 12 of the 15m window
  - `edge_collapse_threshold = 0.02` — close if model P(up) drifts back inside ±0.02 of 0.5
  - `max_trades_per_window = 1`
- **Sizing**: $10/trade default. Max 96 trades/day. Max simulated position $100. Max daily loss $50 (circuit breaker).
- **Backtest economics** (655-trade OOS slice, Apr–May 2026):
  - +$174.02 / 56.5% win / DD -$89.05 / **avg $0.27/trade**
  - Implies ~$26/day at $10 size, ~$780/month at full uptime

## Pre-flight checklist (before starting the bot)

1. **Repo state clean**: `git status` clean; on branch with the OOS-comparison commit (`42b80c0` or later).
2. **Tests pass**: `make test` shows 19 green.
3. **Dependencies fresh**: `uv sync --extra dev` if needed.
4. **`.env` present** with `PAPER_ONLY=true` and `KILL_SWITCH=0`. **No private keys.**
5. **Network reachable**: `curl -sS https://gamma-api.polymarket.com/markets?limit=1` returns 200.
6. **State DB clean (if first run)**: `rm -f data/processed/paper_state.sqlite`.
7. **Smoke 1 tick first**: `make paper-smoke` — confirm bot enters a position and the slug is `btc-updown-15m-...`.

## Starting the bot

```bash
# Foreground (recommended for first 24h — easy to Ctrl-C):
uv run python scripts/run_paper_bot.py --loop --model mean-rev --size-usd 10

# Detached (after first day, when you trust it):
nohup uv run python scripts/run_paper_bot.py --loop --model mean-rev --size-usd 10 \
    > logs/paper_bot.stdout.log 2>&1 &
echo $! > logs/paper_bot.pid
```

The bot polls every 60s by default. With `decision_interval_seconds=60` and
window=900s, that's 15 decision ticks per window per market.

## Monitoring

### What to watch (live)

- **`logs/paper_decisions.jsonl`** — every tick decision (one JSON object per line)
- **`logs/paper_bot.jsonl`** — entry + close events
- **`logs/paper.bot.log`** — JSON-formatted per-component logs
- **`data/processed/paper_state.sqlite`** — durable state (open positions, closed trades, daily PnL)

### Quick state check

```bash
uv run python -c "
from src.paper.state import PaperState
from datetime import datetime, timezone
db = PaperState('data/processed/paper_state.sqlite')
print('open positions:', len(db.list_open_positions()))
print(f'today realized: \${db.daily_realized():.2f}')
print(f'today trades: {db.daily_trade_count()}')
db.close()
"
```

### Stop the bot

```bash
# Soft stop — the bot exits at the start of its next decision tick
make kill        # writes KILL_SWITCH=1 to .env

# Hard stop
kill $(cat logs/paper_bot.pid)
```

## Review checkpoints

### Day 1 (first 24h, ~96 trades expected)

- [ ] Bot started successfully and ran past the first market window
- [ ] At least one entry + close pair logged in `logs/paper_bot.jsonl`
- [ ] No API failures > 5% of ticks
- [ ] Slug pattern is `btc-updown-15m-<unix_ts>` (NOT `btc-updown-5m-...`)
- [ ] No `paper_only` or `KILL_SWITCH` violations
- [ ] Daily realized PnL is in range **[-$2.50, +$2.60]** (95th-percentile band on $10 size)

### Day 3 (~280 trades)

- [ ] Cumulative realized PnL is within 2σ of expected (range **[-$8, +$26]**)
- [ ] Win rate is in range **[0.48, 0.65]**
- [ ] Exit reason mix matches backtest: TP/SL/EDGE_GONE/TIMESTOP — none > 70%
- [ ] No EDGE_GONE concentration spike (would indicate model hung; mean-rev should never EDGE_GONE since p_up is always 0.4 or 0.6)
- [ ] If using mean-rev: zero EDGE_GONE expected (model never inside no-trade zone)

### Week 1 (~672 trades)

- [ ] Per-trade avg PnL within range **[$0.10, $0.42]** (50% of OOS expectation either side)
- [ ] Drawdown stays inside **20% of equity** (e.g., -$200 on $1000 simulated bankroll)
- [ ] Spread + slippage on real CLOB quotes ≤ 5 bps × 2 (entry+exit). If wider, retune slippage_bps in config.
- [ ] **Decision**: continue, halt, or sweep. Halt if avg/trade < $0 over 100+ trades.

### Week 2 (~1344 trades)

- [ ] Compare actual edge to backtest OOS: `actual_avg_per_trade / 0.27` should be ≥ 0.5
- [ ] **Decision point**: if performing as expected (≥80% of backtest), keep running. If 50–80%, run a quick sweep on the live data. If <50%, halt + investigate.

### Week 4 (~2688 trades — comparable to our backtest sample)

- [ ] Full forward-test sample equivalent to the OOS slice
- [ ] **Final decision**:
  - **GREEN** (avg/trade ≥ $0.20, win ≥ 0.55, DD ≤ -$200 on $1k bank): consider real-money sizing at $25–50/trade with the same circuit breakers. **Re-confirm `PAPER_ONLY` invariants before any code change.**
  - **YELLOW** ($0.05–0.20/trade): keep paper-trading; investigate parameters.
  - **RED** (< $0.05/trade or net negative): halt; revisit strategy choice. Mean-rev's edge may be regime-specific; re-fit on the live data slice.

## Escalation triggers (immediate halt)

The bot's circuit breakers fire automatically; this list is for the operator:

- **Daily loss > $50** (`max_daily_loss_usd` — bot halts itself for the day)
- **API failure rate > 30%** of ticks over a rolling hour
- **Single-trade loss > 30% of equity** (sanity check; should be impossible with sl=0.15 on $10)
- **Slug pattern mismatch** in any tick (would indicate gamma changed the series)
- **System clock skew > 5 min** (Polymarket slug calculations rely on UTC alignment)

## Halt → restart

```bash
# Halt
make kill                  # writes KILL_SWITCH=1
# Restart fresh (preserves state.sqlite)
sed -i 's/^KILL_SWITCH=.*/KILL_SWITCH=0/' .env
uv run python scripts/run_paper_bot.py --loop --model mean-rev --size-usd 10
```

## Going to real money — DO NOT until ALL of these are true

1. ✅ ≥4 weeks of paper trading with positive avg/trade ≥ $0.20
2. ✅ Win rate stable ≥ 0.55 across at least 3 consecutive weeks
3. ✅ Drawdown stayed within 20% of equity for the entire window
4. ✅ Real CLOB spread + slippage matched our 5 bps assumption (or recalibrate)
5. ✅ Operator can answer: *what regime would break this strategy?*
6. ✅ A separate gate: **explicit user approval**, not Claude-driven

The current code path **does not implement live execution**. Going live would
require (a) a CLOB live client implementation with private-key signing, (b)
removing the `NotImplementedError` stubs, (c) wiring an authenticated wallet
config to the bot, (d) flipping a new `LIVE_TRADING_ENABLED` env var that doesn't
exist yet — none of which I will write without an explicit, project-scoped
request from you. *This is the brief's hard rule, and the paper-only scaffolding
exists to test the strategy before any of those changes are even considered.*
