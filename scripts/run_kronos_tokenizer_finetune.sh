#!/usr/bin/env bash
# Tokenizer-only fine-tune via torchrun (sequential trainer with --skip-basemodel).
set -euo pipefail
cd "$(dirname "$0")/.."
exec scripts/run_kronos_finetune.sh --skip-basemodel "$@"
