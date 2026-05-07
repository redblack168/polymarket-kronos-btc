"""Kronos fine-tune wrapper.

Wraps `vendor/Kronos/finetune_csv/train_sequential.py` with the safety controls
the project brief mandates:

  - GPU detection / `--cpu` flag for explicit CPU runs.
  - `--dry-run` mode: writes a temporary cut-down config (1 epoch, tiny batch,
    output to /tmp) and runs train_sequential. Pure plumbing test, never
    touches `checkpoints/`.
  - Real-run safety: if a `best_model/` directory already exists at the
    target, it is moved to `best_model.bak.<ts>` before the new run starts.
  - On success, scans the output tree and writes the path of the best
    `basemodel/best_model/` to `reports/best_checkpoint.txt`.

This script does NOT call torchrun by itself — the .sh wrappers
(`scripts/run_kronos_*.sh`) do. Single-process execution works without
torchrun (Kronos honours RANK/WORLD_SIZE defaulting to 0/1).

Defaults match `configs/kronos_finetune.yaml`. Overrides via flags.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import yaml

from src.utils.env import validate_env
from src.utils.logging import get_logger

LOG = get_logger("scripts.kronos_train")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
KRONOS_FT_DIR = PROJECT_ROOT / "vendor" / "Kronos" / "finetune_csv"


def _backup_dir(path: Path) -> Path | None:
    if not path.exists():
        return None
    ts = time.strftime("%Y%m%dT%H%M%S")
    backup = path.with_name(f"{path.name}.bak.{ts}")
    LOG.warning("backing up existing dir", extra={"src": str(path), "backup": str(backup)})
    shutil.move(str(path), str(backup))
    return backup


def _gpu_available() -> bool:
    try:
        import torch
        return bool(torch.cuda.is_available())
    except Exception:  # noqa: BLE001
        return False


def _make_dryrun_subset_csv(source_csv: Path, n_rows: int = 1500) -> Path:
    """Slice the most recent N rows of the prepared CSV into /tmp so the
    dry-run finishes in seconds, not hours. The model never sees the full
    180k windows in dry-run; it only proves the training loop runs end-to-end.
    """
    import csv
    from collections import deque

    tmp = Path(f"/tmp/kronos_dryrun_subset_{int(time.time())}.csv")
    with source_csv.open("r", encoding="utf-8") as src, tmp.open("w", encoding="utf-8", newline="") as dst:
        reader = csv.reader(src)
        writer = csv.writer(dst)
        header = next(reader)
        writer.writerow(header)
        tail: deque[list[str]] = deque(maxlen=n_rows)
        for row in reader:
            tail.append(row)
        for row in tail:
            writer.writerow(row)
    LOG.info("dry-run subset csv", extra={"path": str(tmp), "rows": n_rows})
    return tmp


def _make_dryrun_config(base_cfg_path: Path, csv_path: Path | None) -> Path:
    """Write a temp config with epochs=1, batch_size=2, tiny CSV subset, output -> /tmp."""
    with base_cfg_path.open("r", encoding="utf-8") as fh:
        cfg: dict[str, Any] = yaml.safe_load(fh)

    # Force tiny training run
    cfg.setdefault("training", {})
    cfg["training"]["tokenizer_epochs"] = 1
    cfg["training"]["basemodel_epochs"] = 1
    cfg["training"]["batch_size"] = 2
    cfg["training"]["num_workers"] = 0
    cfg["training"]["log_interval"] = 1
    cfg["training"]["accumulation_steps"] = 1

    # Send all output to a fresh temp dir so we never disturb real checkpoints.
    tmp_root = Path(f"/tmp/kronos_dryrun_{int(time.time())}")
    tmp_root.mkdir(parents=True, exist_ok=False)
    cfg["model_paths"]["base_path"] = str(tmp_root)
    cfg["model_paths"]["base_save_path"] = ""
    cfg["model_paths"]["finetuned_tokenizer"] = ""

    # Use GPU when available — dry-run on CPU is impractical even on tiny
    # subsets (one epoch over a 5,000-row subset of a 24.7M-param model takes
    # >1 hour). We just want to prove the training plumbing executes a step.
    cfg.setdefault("device", {})
    cfg["device"]["use_cuda"] = _gpu_available()

    # Slice the CSV down to a tiny subset so the dry-run finishes in minutes.
    # Need >= window (lookback+predict+1 = 518) rows in each split. With
    # 0.7/0.15/0.15 ratios, total must exceed 518 / 0.15 ≈ 3,454. We use 5,000.
    full_csv = csv_path or Path(cfg["data"]["data_path"]).resolve()
    subset = _make_dryrun_subset_csv(full_csv, n_rows=5000)
    cfg.setdefault("data", {})["data_path"] = str(subset)

    out = tmp_root / "kronos_dryrun.yaml"
    with out.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(cfg, fh, sort_keys=False)
    LOG.info("dry-run config written", extra={"path": str(out), "tmp_root": str(tmp_root)})
    return out


def _resolve_best_basemodel(base_save_path: Path, basemodel_save_name: str = "basemodel") -> Path | None:
    candidate = base_save_path / basemodel_save_name / "best_model"
    return candidate if candidate.exists() else None


def _record_best_checkpoint(checkpoint_path: Path, *, exp_name: str) -> None:
    reports = PROJECT_ROOT / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    target = reports / "best_checkpoint.txt"
    target.write_text(
        f"{checkpoint_path}\n"
        f"# experiment: {exp_name}\n"
        f"# recorded: {time.strftime('%Y-%m-%dT%H:%M:%S%z')}\n",
        encoding="utf-8",
    )
    LOG.info("best checkpoint recorded", extra={"path": str(checkpoint_path), "report": str(target)})


def _run(cmd: list[str], *, env: dict[str, str] | None = None, cwd: Path | None = None) -> int:
    LOG.info("invoke", extra={"cmd": cmd, "cwd": str(cwd) if cwd else None})
    full_env = os.environ.copy()
    if env:
        full_env.update(env)
    proc = subprocess.run(cmd, cwd=cwd, env=full_env, check=False)
    return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Kronos fine-tune (tokenizer + predictor)")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "configs" / "kronos_finetune.yaml"))
    parser.add_argument("--csv", default=None, help="override data CSV path (default: from config)")
    parser.add_argument("--dry-run", action="store_true", help="run a 1-epoch CPU smoke; never touches checkpoints/")
    parser.add_argument("--cpu", action="store_true", help="force CPU even if GPU is available")
    parser.add_argument("--skip-tokenizer", action="store_true")
    parser.add_argument("--skip-basemodel", action="store_true")
    parser.add_argument("--allow-overwrite", action="store_true",
                        help="do NOT back up existing checkpoints/<exp>/ before training")
    parser.add_argument("--nproc-per-node", type=int, default=1, help="torchrun nproc; ignored when invoked directly")
    args = parser.parse_args()

    validate_env(PROJECT_ROOT)
    cfg_path = Path(args.config).resolve()
    if not cfg_path.exists():
        LOG.error("config not found: %s", cfg_path)
        return 2

    csv_override = Path(args.csv).resolve() if args.csv else None

    # Gate: CSV must exist
    with cfg_path.open("r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    csv_path = csv_override or Path(cfg["data"]["data_path"]).resolve()
    if not csv_path.exists():
        LOG.error("training CSV not found at %s — run `make prepare-kronos` first", csv_path)
        return 3

    if args.dry_run:
        dry_cfg = _make_dryrun_config(cfg_path, csv_override)
        rc = _run(
            [sys.executable, "train_sequential.py", "--config", str(dry_cfg)],
            cwd=KRONOS_FT_DIR,
            env={
                "PYTHONPATH": f"{PROJECT_ROOT}/vendor/Kronos:" + os.environ.get("PYTHONPATH", ""),
            },
        )
        if rc != 0:
            LOG.error("dry-run training failed (rc=%d)", rc)
            return rc
        LOG.info("dry-run training OK")
        return 0

    # Real run
    use_cuda = (not args.cpu) and _gpu_available()
    if not use_cuda and not args.cpu:
        LOG.warning("GPU not available; falling back to CPU. Pass --cpu to silence this. "
                    "For the full run, use the 3090 host (192.168.8.181) — see CLAUDE.md.")

    base_path = Path(cfg["model_paths"]["base_path"])
    if not base_path.is_absolute():
        base_path = (PROJECT_ROOT / base_path).resolve()
    exp_name = cfg["model_paths"]["exp_name"]
    base_save_path = base_path / exp_name

    if base_save_path.exists() and not args.allow_overwrite:
        _backup_dir(base_save_path)

    base_save_path.mkdir(parents=True, exist_ok=True)

    # Patch a copy of the config so it's absolute + reflects our cuda toggle
    runtime_cfg = base_save_path / "config.runtime.yaml"
    cfg["device"]["use_cuda"] = use_cuda
    cfg["model_paths"]["base_path"] = str(base_path)
    cfg["model_paths"]["base_save_path"] = str(base_save_path)
    if csv_override is not None:
        cfg["data"]["data_path"] = str(csv_override.resolve())
    with runtime_cfg.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(cfg, fh, sort_keys=False)

    cmd = [sys.executable, "train_sequential.py", "--config", str(runtime_cfg)]
    if args.skip_tokenizer:
        cmd.append("--skip-tokenizer")
    if args.skip_basemodel:
        cmd.append("--skip-basemodel")

    rc = _run(
        cmd,
        cwd=KRONOS_FT_DIR,
        env={
            "PYTHONPATH": f"{PROJECT_ROOT}/vendor/Kronos:" + os.environ.get("PYTHONPATH", ""),
        },
    )
    if rc != 0:
        LOG.error("training failed (rc=%d)", rc)
        return rc

    best = _resolve_best_basemodel(base_save_path, cfg["model_paths"].get("basemodel_save_name", "basemodel"))
    if best is None:
        LOG.warning("no best_model dir found at expected path under %s", base_save_path)
    else:
        _record_best_checkpoint(best, exp_name=exp_name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
