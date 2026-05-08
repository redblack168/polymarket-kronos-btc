# polymarket-kronos-btc — Makefile
# All targets are documented in README.md. Phase 0 implements: setup, test, kill, clean.
# Later phases fill in the stubbed targets.

PY := .venv/bin/python
UV := uv

.PHONY: help setup test fetch-binance fetch-polymarket align prepare-kronos \
        train-kronos-dryrun train-kronos backtest paper monitor kill clean

help:
	@echo "polymarket-kronos-btc — paper-trading only"
	@echo ""
	@echo "Phase 0 (ready):"
	@echo "  make setup            uv sync (Python 3.12 + dev deps)"
	@echo "  make test             pytest tests/"
	@echo "  make kill             write KILL_SWITCH=1 to .env"
	@echo "  make clean            remove .venv and caches"
	@echo ""
	@echo "Later phases (stubbed):"
	@echo "  make fetch-binance        P1"
	@echo "  make fetch-polymarket     P2"
	@echo "  make align                P3"
	@echo "  make prepare-kronos       P5"
	@echo "  make train-kronos-dryrun  P6"
	@echo "  make train-kronos         P6"
	@echo "  make backtest             P7"
	@echo "  make paper                P8"
	@echo "  make monitor              P9"

setup:
	$(UV) sync --extra dev

test:
	$(UV) run pytest

fetch-binance:
	$(UV) run python scripts/fetch_binance_btc_5m.py

fetch-binance-sample:
	$(UV) run python scripts/fetch_binance_btc_5m.py --lookback-days 7

fetch-polymarket:
	$(UV) run python scripts/fetch_polymarket_btc5m.py --timeframe 5m --max-events 500

fetch-polymarket-sample:
	$(UV) run python scripts/fetch_polymarket_btc5m.py --timeframe 5m --max-events 50 --token-history

fetch-polymarket-15m:
	$(UV) run python scripts/fetch_polymarket_btc5m.py --timeframe 15m --max-events 500 --token-history

align:
	$(UV) run python scripts/align_btc5m.py --timeframe 5m

align-15m:
	$(UV) run python scripts/align_btc5m.py --timeframe 15m

prepare-kronos:
	$(UV) run python scripts/prepare_kronos_finetune_data.py

prepare-kronos-dryrun:
	$(UV) run python scripts/prepare_kronos_finetune_data.py --no-write-csv

train-kronos-dryrun:
	scripts/run_kronos_finetune.sh --dry-run

train-kronos:
	scripts/run_kronos_finetune.sh

train-kronos-tokenizer:
	scripts/run_kronos_tokenizer_finetune.sh

train-kronos-predictor:
	scripts/run_kronos_predictor_finetune.sh

push-kronos-to-3090:
	scripts/push_kronos_to_3090.sh

backtest:
	$(UV) run python scripts/run_backtest.py --model coin-flip

backtest-momentum:
	$(UV) run python scripts/run_backtest.py --model momentum

backtest-meanrev:
	$(UV) run python scripts/run_backtest.py --model mean-rev

backtest-perfect:
	$(UV) run python scripts/run_backtest.py --model perfect-foresight

backtest-kronos:
	$(UV) run python scripts/run_backtest.py --model kronos --kronos-samples 8

paper-smoke:
	$(UV) run python scripts/run_paper_bot.py --max-ticks 1

paper:
	$(UV) run python scripts/run_paper_bot.py --loop --max-ticks 1000

monitor:
	@echo "TODO Phase 9 — implement src/monitoring/dashboard.py"

# Kill switch: writes a sentinel file the running bot polls every tick.
# .env is also updated for processes that haven't started yet.
kill:
	@mkdir -p logs && touch logs/KILL
	@if [ ! -f .env ]; then cp .env.example .env; fi
	@if grep -q '^KILL_SWITCH=' .env; then \
		sed -i 's/^KILL_SWITCH=.*/KILL_SWITCH=1/' .env; \
	else \
		echo 'KILL_SWITCH=1' >> .env; \
	fi
	@echo "kill signal: logs/KILL touched + KILL_SWITCH=1 in .env"

unkill:
	@rm -f logs/KILL
	@if [ -f .env ]; then sed -i 's/^KILL_SWITCH=.*/KILL_SWITCH=0/' .env; fi
	@echo "kill signal cleared"

clean:
	rm -rf .venv .pytest_cache .ruff_cache .mypy_cache
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	@echo "Cleaned venv and caches. Run 'make setup' to recreate."
