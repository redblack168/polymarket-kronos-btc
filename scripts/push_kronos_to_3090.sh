#!/usr/bin/env bash
# Push training data + Kronos vendor + scripts to the Windows GPU host
# (192.168.8.181, RTX 3090). Pull checkpoints back at the end.
#
# Requires KRONOS_FINETUNE_USER set in .env (never committed). Host + remote
# dir come from configs/default.yaml::kronos.{finetune_host,finetune_remote_dir}.
#
# This is a thin convenience wrapper. The user is expected to have SSH key
# access to the Windows host already (out of scope to set up here).
#
# Usage:
#   scripts/push_kronos_to_3090.sh                 # push only
#   PULL_AFTER=1 scripts/push_kronos_to_3090.sh    # push, run, pull checkpoints
#
# Safety: --dry-run mode (DRY=1) prints the rsync commands without executing.

set -euo pipefail
cd "$(dirname "$0")/.."

# Load .env (gitignored)
if [[ -f .env ]]; then
  # shellcheck disable=SC1091
  set -a; source .env; set +a
fi

USER_NAME="${KRONOS_FINETUNE_USER:-}"
HOST="$(uv run python -c 'from src.utils.config import load_config; print(load_config("configs/default.yaml").kronos.finetune_host)')"
REMOTE_DIR="$(uv run python -c 'from src.utils.config import load_config; print(load_config("configs/default.yaml").kronos.finetune_remote_dir)')"

if [[ -z "$USER_NAME" ]]; then
  echo "KRONOS_FINETUNE_USER is not set. Add it to .env (e.g. KRONOS_FINETUNE_USER=cola)." >&2
  exit 1
fi
if [[ -z "$HOST" ]] || [[ -z "$REMOTE_DIR" ]]; then
  echo "configs/default.yaml::kronos.finetune_host or finetune_remote_dir is empty." >&2
  exit 1
fi

REMOTE="${USER_NAME}@${HOST}"

RSYNC_FLAGS=(-azP --delete)
if [[ "${DRY:-0}" == "1" ]]; then
  RSYNC_FLAGS+=(--dry-run)
fi

echo "[push] target: ${REMOTE}:${REMOTE_DIR}"
ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new "${REMOTE}" "mkdir -p '${REMOTE_DIR}'"

# Push: code + vendor (Kronos source) + the prepared CSV. We exclude .venv,
# data/raw/binance (only the kronos CSV is needed), checkpoints, logs.
rsync "${RSYNC_FLAGS[@]}" \
  --exclude='.venv/' \
  --exclude='__pycache__/' \
  --exclude='.pytest_cache/' \
  --exclude='.mypy_cache/' \
  --exclude='.ruff_cache/' \
  --exclude='data/raw/' \
  --exclude='data/processed/' \
  --exclude='checkpoints/' \
  --exclude='logs/' \
  --exclude='vendor/Kronos/.git/' \
  --include='data/features/kronos/***' \
  ./ "${REMOTE}:${REMOTE_DIR}/"

echo "[push] done."

if [[ "${PULL_AFTER:-0}" == "1" ]]; then
  echo "[pull] checkpoints/kronos_btc5m/ <-  ${REMOTE}:${REMOTE_DIR}/checkpoints/kronos_btc5m/"
  rsync "${RSYNC_FLAGS[@]}" \
    "${REMOTE}:${REMOTE_DIR}/checkpoints/kronos_btc5m/" \
    ./checkpoints/kronos_btc5m/
  echo "[pull] done."
fi
