#!/usr/bin/env bash
# Sequential fine-tune (tokenizer + predictor) via torchrun.
# Defaults to 1 process; for multi-GPU on the 3090 host bump --nproc_per_node.
# All safety knobs are inside scripts/kronos_train.py.

set -euo pipefail

cd "$(dirname "$0")/.."

NPROC="${NPROC_PER_NODE:-1}"
EXTRA="${EXTRA:-}"

if [[ "$NPROC" -gt 1 ]]; then
  exec uv run torchrun \
    --standalone \
    --nproc_per_node="$NPROC" \
    scripts/kronos_train.py $EXTRA "$@"
else
  exec uv run python scripts/kronos_train.py $EXTRA "$@"
fi
