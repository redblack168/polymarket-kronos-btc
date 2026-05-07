#!/usr/bin/env bash
# Predictor-only fine-tune via torchrun (sequential trainer with --skip-tokenizer).
# Use this once the tokenizer step has produced a best_model/.
set -euo pipefail
cd "$(dirname "$0")/.."
exec scripts/run_kronos_finetune.sh --skip-tokenizer "$@"
