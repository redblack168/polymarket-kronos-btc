# polymarket-kronos-btc — Claude project instructions

> Project-scoped instructions. Loaded on every session in this directory.
> Inherits the global `/home/cola/CLAUDE.md` rules; this file overrides only where it contradicts (which it should not).

## Purpose

Build a **research and paper-trading-only** system that uses the Kronos foundation
model (`shiyu-coder/Kronos`) to predict BTC 5-minute direction and trade Polymarket
BTC Up/Down 5m markets in simulation. No real-money execution. No private keys.
No live order submission of any kind.

## Hard rules — DO NOT BREAK

1. **Paper-only.** `src/risk/guards.py::PAPER_ONLY = True`. Every order-adjacent
   function must call `assert_paper_only()` first. The CLOB client `mode` defaults
   to `"read_only"`; the `"live"` branch raises `NotImplementedError`.
2. **No secrets in repo.** `.env.example` only — never commit `.env`, never store
   private keys, never use authenticated trading endpoints.
3. **No fake data.** Never fabricate Polymarket labels, market metadata, or
   backtest results. If an endpoint changes or returns unexpected schema, log the
   raw response and add an entry to `reports/open_questions.md`.
4. **No real-money flag.** Adding a "go live" code path requires a separate, named
   request from the user. Until then, dummy execution must remain a stub.
5. **Cross-project safety.** This repo handles BTC crypto only. Never read or
   modify the gold options or HK equity codebases. Never merge their memory.

## Cadence — intra-window decisioning

Polymarket BTC Up/Down markets resolve every 5 minutes, but a single trader cannot
wait for resolution. Decisions are made **continuously inside each 5m window**:

- **Decision tick:** default 60 seconds (`configs/default.yaml :: cadence.decision_interval_seconds`).
- **Data refresh:** default 60 seconds (Binance 1m kline closes drive re-evaluation).
- **Inputs:** last 512 *one-minute* candles → Kronos predicts terminal price for the
  current 5m window's close. Compare predicted P(up) vs Polymarket Up token price.
- **Trade trigger:** `|P(up) − token_up_price| > min_edge` AND not in no-trade zone.
- **Per-window cap:** `max_trades_per_window` (default 2) prevents churn on noise.

Always pass 1m bars to Kronos. The 5m boundary is the *resolution* boundary, not
the *decision* boundary. Backtests must simulate the same intra-window cadence.

## Data sources

| Source | URL | Auth | Used by |
|---|---|---|---|
| Binance public | `https://api.binance.com/api/v3/klines` | None | P1 (1m + 5m OHLCV) |
| Polymarket Gamma | `https://gamma-api.polymarket.com/markets` | None | P2 (market metadata) |
| Polymarket CLOB | `https://clob.polymarket.com` | None for read | P2 (token price history, read-only) |

Network reachability confirmed at scaffold time (all 200 OK). If endpoints change,
update `configs/default.yaml` and document in `reports/open_questions.md`.

## Kronos usage

- Repo: `shiyu-coder/Kronos`. Cloned to `vendor/Kronos/` in P4 (gitignored).
- Variants used: `kronos-mini` (default), `kronos-small` (P6+).
- Adapter: `src/kronos/adapter.py` wraps `KronosPredictor`, exposes
  `predict(last_512_1m_candles) -> {p_up, expected_terminal, confidence}`.
- **Verify the API by reading `vendor/Kronos/examples/` before writing the adapter.**
  Do not invent function signatures.

### Two-tier compute setup

| Role | Host | GPU | Used for |
|---|---|---|---|
| Local dev | Arch laptop (this box) | RTX 4060 Laptop, 8 GB | Code, tests, data fetch, **inference**, dry-runs |
| Fine-tune | Windows host **`192.168.8.181`** | RTX 3090, 24 GB | Kronos tokenizer + predictor fine-tuning (P6) |

The Windows host already runs Ollama on `:11434` and a Hyperopt service on
`:18300` (per `/home/cola/CLAUDE.md`). For Kronos fine-tunes:

- Push training data + `vendor/Kronos/` over SSH or rsync to the Windows host.
- Run `scripts/run_kronos_predictor_finetune.sh` there with `torchrun
  --nproc_per_node=1`.
- Pull best checkpoints back into `checkpoints/kronos_btc5m/` on this box for
  local inference.
- `reports/best_checkpoint.txt` records the active checkpoint regardless of
  which host produced it.

CPU dry-runs for the fine-tune scripts (P6 acceptance gate) still run locally;
**only the GPU step moves to the 3090**.

## Standard commands

```bash
make setup                 # uv sync (P0)
make test                  # pytest (P0)
make fetch-binance         # P1
make fetch-polymarket      # P2
make align                 # P3
make prepare-kronos        # P5 — generates data/features/kronos/btcusdt_1m_kronos.csv
make prepare-kronos-dryrun # P5 — validators + report only, no CSV written
make train-kronos-dryrun   # P6
make train-kronos          # P6
make backtest              # P7
make paper                 # P8 — paper bot, 60s loop
make monitor               # P9 — Streamlit dashboard
make kill                  # writes KILL_SWITCH=1 to .env (halts paper bot)
make clean                 # remove .venv + caches
```

## Folder map

```
data/{raw,processed,features,labels}/   # all gitignored
models/                                  # local model artefacts
checkpoints/                             # fine-tune ckpts (gitignored)
notebooks/                               # exploratory notebooks
scripts/                                 # CLI entry points
src/utils/                               # logging, config, env
src/data/                                # Binance fetcher + alignment
src/polymarket/                          # Gamma + CLOB (read-only)
src/kronos/                              # adapter
src/backtest/                            # backtest engine
src/paper/                               # paper-trading bot
src/risk/                                # guards
src/monitoring/                          # dashboard
configs/                                 # default.yaml + paper.yaml + backtest.yaml
tests/                                   # pytest suite
reports/                                 # phase summaries + analysis
logs/                                    # rotating JSONL logs
vendor/                                  # Kronos clone (gitignored)
```

## Running tests

```bash
make test                  # all tests
.venv/bin/pytest tests/test_phase0.py -v
.venv/bin/pytest -k risk   # pattern match
```

## Running a backtest (P7+)

```bash
make backtest
# or, with overrides:
.venv/bin/python scripts/run_backtest.py --config configs/backtest.yaml --start 2026-01-01 --end 2026-04-30
# Reports written to reports/backtest_{summary.md,trades.csv,calibration.md}
```

## Running the paper bot (P8+)

```bash
make paper
# Loop: every 60s, refresh 1m candles, run Kronos, decide, log simulated trade.
# State: data/processed/paper_state.sqlite
# Trades: logs/paper_bot.jsonl
# Decisions: logs/paper_decisions.jsonl
# To halt: make kill   (writes KILL_SWITCH=1; bot exits next tick)
```

## Progress / logging conventions

- Each phase writes `reports/phase_N_summary.md` on completion: what shipped, what
  was deferred, deps installed (if any), test output excerpt, next entry point.
- Open questions accumulate in `reports/open_questions.md`. Never silently make
  schema or behaviour assumptions — log them.
- Project status lives in `reports/project_status.md` (refreshed each phase).
- Risk audit lives in `reports/risk_review.md` (refreshed when guards change).

## Memory hygiene

- Persistent project memory belongs in `reports/`, not in transient logs.
- The user's global memory store at `~/.claude/projects/-home-cola-polymarket/memory/`
  is appropriate for *user/feedback* notes that span sessions; do not write
  project-internal state there. Use `reports/` for that.

## Style preferences

- Python 3.12, type-annotated. `ruff` for lint, `mypy` for types.
- Pydantic v2 for any data model. YAML for config.
- httpx for HTTP, tenacity for retries, pyarrow for parquet, rich for terminal UI.
- Prefer pure functions and dataclasses over class hierarchies.
- Logs are JSON Lines on disk; human-readable in the terminal.
- No emojis in code or commits unless asked.

## What "done" looks like for each phase

| Phase | Done = |
|---|---|
| P0 | `make test` green; tree present; uv venv healthy |
| P1 | 180 days of 1m + 5m BTCUSDT in `data/raw/`; validators clean |
| P2 | Polymarket markets JSONL + token price history JSONL on disk |
| P3 | `data/processed/btc5m_polymarket_aligned.parquet` exists; labels match |
| P4 | `src/kronos/adapter.py` predicts on a sample; matches Kronos example output |
| P5 | Fine-tune dataset built; dry-run validator passes |
| P6 | Best ckpt path written to `reports/best_checkpoint.txt`; train log saved |
| P7 | `reports/backtest_summary.md` populated; trades CSV non-empty |
| P8 | Paper bot ran ≥1 full window; one simulated trade logged |
| P9 | `make monitor` shows live data; refreshes ≤60s |
| P10 | Risk guards block expected scenarios; smoke tests green |
