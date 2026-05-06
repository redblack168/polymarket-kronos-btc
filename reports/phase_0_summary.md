# Phase 0 — Foundation (summary)

**Status:** complete. **Date:** 2026-05-07. **Repo:** `/home/cola/polymarket`.

## What shipped

| Artefact | Notes |
|---|---|
| Directory tree | `data/{raw,processed,features,labels}`, `models`, `checkpoints`, `notebooks`, `scripts`, `src/{utils,data,kronos,polymarket,backtest,paper,risk,monitoring}`, `reports`, `logs`, `configs`, `tests`, `vendor`. `.gitkeep` markers for empty dirs. |
| `pyproject.toml` | Hatchling build, `requires-python = ">=3.12,<3.13"`. Runtime deps: httpx, pandas, pyarrow, pyyaml, pydantic, pydantic-settings, python-dotenv, rich, tenacity. Dev extras: pytest, pytest-asyncio, ruff, mypy. ML and dash extras declared but not installed in P0. |
| `.python-version` | Pins 3.12. |
| `.venv/` | Created by `uv sync --extra dev`. Python 3.12.13 installed. |
| `README.md` | Quickstart, command index, paper-only banner, folder map. |
| `CLAUDE.md` | Project-scoped Claude instructions. Hard rules, intra-window cadence requirement, data sources, Kronos usage notes, command reference, "done" criteria per phase. |
| `.gitignore` | Excludes `.env`, `data/**`, `checkpoints/**`, `logs/**`, `vendor/Kronos/`, `.venv/`, parquet/sqlite, plus standard Python. |
| `.env.example` | Paper-only flags, public endpoints, cadence defaults, edge/risk thresholds. **No secrets.** |
| `Makefile` | `setup`, `test`, `kill`, `clean` implemented. P1–P9 targets stubbed with TODO echoes so the surface area is visible. |
| `configs/default.yaml` | Base config: paths, logging, risk, cadence, binance (1m + 5m), polymarket (read-only), kronos defaults. |
| `configs/paper.yaml` | Inherits default; sets paper bot edge/limits, state DB and JSONL log paths, 60s decision tick. |
| `configs/backtest.yaml` | Inherits default; walk-forward 120/30, slippage 5 bps, intra-window decisioning enabled. |
| `src/utils/logging.py` | `get_logger()` factory: rotating JSONL file handler + Rich console handler. |
| `src/utils/config.py` | YAML loader with `extends:` resolution + pydantic v2 validation. |
| `src/utils/env.py` | `validate_env()` — checks Python ≥3.12, required env keys, `PAPER_ONLY`, required dirs. |
| `src/risk/guards.py` | `PAPER_ONLY` constant, `assert_paper_only()`, `KillSwitch`. Full guard suite deferred to P10. |
| `tests/test_phase0.py` | 12 unit tests — directory layout, config (default/paper/backtest), paper-only guard pass/fail, kill switch, env validator pass/fail, logger factory. |
| `reports/open_questions.md` | Tracking surface for endpoint/schema/hardware unknowns. |

## What was deferred (intentional, by phase)

- **P1–P10 implementation:** target Makefile entries echo `TODO Phase X` so they're visible but cannot accidentally run.
- **ML deps (`torch`, `numpy`, `einops`, `huggingface_hub`):** declared in `[project.optional-dependencies.ml]`, not installed yet. Installed in P4 (`uv sync --extra ml`).
- **Dashboard deps (`streamlit`, `plotly`):** declared, not installed. Installed in P9 (`uv sync --extra dash`).
- **Vendor Kronos clone:** P4 — `vendor/Kronos/` is gitignored ahead of time.
- **Git init:** repo is not git-initialized. Awaiting explicit user request before `git init` and first commit.

## Verification (run end-of-P0)

```bash
$ uv sync --extra dev          # ok
$ make test
............                                                             [100%]
12 passed in 0.09s
$ uv run python -c "from src.utils.config import load_config; cfg = load_config('configs/default.yaml'); print(cfg.project_name, cfg.cadence.decision_interval_seconds)"
polymarket-kronos-btc 60
$ uv run python -c "from src.risk.guards import assert_paper_only; assert_paper_only(); print('paper-only OK')"
paper-only OK
```

## Decision log

1. **Project root:** kept at the existing empty cwd `/home/cola/polymarket` (user choice — no `~/Codex/...` path).
2. **Reference doc absent:** the `Quant Trading Model Fine-Tuning.docx` was not on disk; per user, proceeded without it. Any Kronos-specific assumptions are flagged in `reports/open_questions.md`.
3. **Python 3.12 via uv:** system was 3.14.4 (too new for PyTorch wheels). `uv` installed 3.12.13 into `.venv/`.
4. **Intra-window cadence:** user clarified that decisions must run every ~60s inside each 5m window, not at window-close. Baked into `configs/default.yaml::cadence`, `configs/paper.yaml`, `configs/backtest.yaml::backtest.intra_window`, and CLAUDE.md. Phases 1, 7, 8 will inherit this default.
5. **Binance intervals:** fetcher will pull both `1m` (decision tick) and `5m` (resolution boundary). Documented in `configs/default.yaml::binance.intervals`.

## Next entry point — Phase 1 (Binance OHLCV)

- `src/data/binance.py`: httpx client, tenacity retries, 1000-candle pagination, dup/continuity/sanity validators.
- `scripts/fetch_binance_btc_5m.py`: CLI entry point; default `--lookback-days 180 --intervals 1m,5m`.
- Output layout: `data/raw/binance_btcusdt_{1m,5m}/<YYYY-MM>.parquet`.
- Validators: no duplicate ts, gap report, OHLC sanity (`high >= max(open, close)`, `low <= min(open, close)`, `volume >= 0`).
- Wire into `make fetch-binance`. Replace the TODO echo.
- Acceptance: `make fetch-binance` produces ≥ ~1.5M 1m rows + ≥ ~310k 5m rows over 180 days, validators report 0 dups and 0 OHLC violations, missing-candle report (likely small) saved to `reports/binance_gaps.csv`.
