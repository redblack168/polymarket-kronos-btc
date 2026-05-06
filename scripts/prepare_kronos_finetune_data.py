"""Convert saved Binance 1m parquet files into the Kronos fine-tune CSV format.

Required output columns: `timestamps, open, close, high, low, volume, amount`
(this matches `vendor/Kronos/finetune_csv/data/HK_ali_09988_kline_5min_all.csv`).

Default output: `data/features/kronos/btcusdt_1m_kronos.csv`.

The script *also* runs an extensive dry-run validator and writes a JSON +
markdown report so we can spot data quality issues *before* sending GBs of
data to the 3090 host. It does NOT launch any training.

Validators (all blocking unless --allow-dirty):
  - required columns present
  - timestamp strictly increasing, no duplicates
  - 1-minute interval with at most --max-gap-minutes consecutive missing bars
  - no NaNs in OHLC/volume/amount
  - OHLC sanity: high >= max(open, close, low); low <= min(open, close, high)
  - non-negative volume / amount
  - sufficient rows for one full lookback + predict window

Walk-forward split is reported but NOT applied here — Kronos's
finetune_base_model._split_data_by_time does the actual split inside its
Dataset class. The report shows what split each window would land in given
configs/kronos_finetune.yaml.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from src.utils.env import validate_env
from src.utils.logging import get_logger

LOG = get_logger("scripts.prepare_kronos_finetune_data")
PROJECT_ROOT = Path(__file__).resolve().parent.parent

REQUIRED_OUT_COLS = ["timestamps", "open", "close", "high", "low", "volume", "amount"]
SAMPLE_DEFAULT_INTERVAL = "1m"


@dataclass
class ValidationReport:
    rows: int = 0
    first_ts: str = ""
    last_ts: str = ""
    duplicates: int = 0
    gaps_count: int = 0
    gaps_total_missing_minutes: int = 0
    biggest_gap_minutes: int = 0
    nan_rows: int = 0
    ohlc_violations: int = 0
    negative_volume: int = 0
    negative_amount: int = 0
    insufficient_for_window: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass
class SplitReport:
    train_ratio: float
    val_ratio: float
    test_ratio: float
    train_rows: int
    val_rows: int
    test_rows: int
    train_first_ts: str
    train_last_ts: str
    val_first_ts: str
    val_last_ts: str
    test_first_ts: str
    test_last_ts: str
    expected_train_windows: int
    expected_val_windows: int
    expected_test_windows: int


def _load_parquet_dir(parquet_dir: Path) -> pd.DataFrame:
    files = sorted(parquet_dir.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"no parquet files under {parquet_dir}")
    df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    return df.sort_values("timestamp").reset_index(drop=True)


def _to_kronos_csv_df(df: pd.DataFrame) -> pd.DataFrame:
    """Project to Kronos's exact column set + naming."""
    out = df.rename(columns={"timestamp": "timestamps"})
    out = out[REQUIRED_OUT_COLS].copy()
    out["timestamps"] = pd.to_datetime(out["timestamps"], utc=True).dt.tz_convert(None)
    return out


def _validate(df: pd.DataFrame, *, lookback: int, predict: int, max_gap_minutes: int) -> ValidationReport:
    rep = ValidationReport()
    if df.empty:
        rep.errors.append("empty dataframe")
        return rep

    rep.rows = len(df)
    rep.first_ts = str(df["timestamps"].iloc[0])
    rep.last_ts = str(df["timestamps"].iloc[-1])

    missing = [c for c in REQUIRED_OUT_COLS if c not in df.columns]
    if missing:
        rep.errors.append(f"missing required columns: {missing}")
        return rep

    rep.duplicates = int(df["timestamps"].duplicated().sum())
    if rep.duplicates:
        rep.errors.append(f"{rep.duplicates} duplicate timestamps")

    diffs = df["timestamps"].diff().dt.total_seconds().dropna()
    expected_gap = 60
    bad = diffs[(diffs != expected_gap) & (diffs > 0)]
    if not bad.empty:
        gap_mins = (bad / 60).round().astype(int)
        rep.gaps_count = int(len(bad))
        rep.gaps_total_missing_minutes = int(gap_mins.sum() - len(bad))  # extra missing minutes
        rep.biggest_gap_minutes = int(gap_mins.max())
        if rep.biggest_gap_minutes > max_gap_minutes:
            rep.errors.append(
                f"largest 1m gap = {rep.biggest_gap_minutes} > max_gap_minutes={max_gap_minutes}; "
                f"{rep.gaps_count} discontinuities total ({rep.gaps_total_missing_minutes} missing minutes)"
            )
        else:
            rep.warnings.append(
                f"{rep.gaps_count} small gaps totalling {rep.gaps_total_missing_minutes} missing minutes "
                f"(biggest {rep.biggest_gap_minutes}m, within tolerance)"
            )

    nan_mask = df[["open", "high", "low", "close", "volume", "amount"]].isna().any(axis=1)
    rep.nan_rows = int(nan_mask.sum())
    if rep.nan_rows:
        rep.errors.append(f"{rep.nan_rows} rows contain NaN in OHLCV/amount columns")

    ohlc = df[["open", "high", "low", "close"]]
    bad_ohlc = (
        (ohlc["high"] < ohlc[["open", "close", "low"]].max(axis=1))
        | (ohlc["low"] > ohlc[["open", "close", "high"]].min(axis=1))
    )
    rep.ohlc_violations = int(bad_ohlc.sum())
    if rep.ohlc_violations:
        rep.errors.append(f"{rep.ohlc_violations} rows violate OHLC sanity")

    rep.negative_volume = int((df["volume"] < 0).sum())
    rep.negative_amount = int((df["amount"] < 0).sum())
    if rep.negative_volume:
        rep.errors.append(f"{rep.negative_volume} rows have negative volume")
    if rep.negative_amount:
        rep.errors.append(f"{rep.negative_amount} rows have negative amount")

    needed = lookback + predict
    if rep.rows < needed:
        rep.insufficient_for_window = True
        rep.errors.append(
            f"only {rep.rows} rows; need >= lookback({lookback}) + predict({predict}) = {needed}"
        )

    return rep


def _split_report(df: pd.DataFrame, *, train_ratio: float, val_ratio: float, test_ratio: float, lookback: int, predict: int) -> SplitReport:
    n = len(df)
    train_end = int(n * train_ratio)
    val_end = int(n * (train_ratio + val_ratio))
    train = df.iloc[:train_end]
    val = df.iloc[train_end:val_end]
    test = df.iloc[val_end:]

    needed = lookback + predict
    return SplitReport(
        train_ratio=train_ratio,
        val_ratio=val_ratio,
        test_ratio=test_ratio,
        train_rows=len(train),
        val_rows=len(val),
        test_rows=len(test),
        train_first_ts=str(train["timestamps"].iloc[0]),
        train_last_ts=str(train["timestamps"].iloc[-1]) if len(train) else "",
        val_first_ts=str(val["timestamps"].iloc[0]) if len(val) else "",
        val_last_ts=str(val["timestamps"].iloc[-1]) if len(val) else "",
        test_first_ts=str(test["timestamps"].iloc[0]) if len(test) else "",
        test_last_ts=str(test["timestamps"].iloc[-1]) if len(test) else "",
        expected_train_windows=max(0, len(train) - needed + 1),
        expected_val_windows=max(0, len(val) - needed + 1),
        expected_test_windows=max(0, len(test) - needed + 1),
    )


def _patch_yaml_path(yaml_path: Path, data_path_abs: str) -> None:
    """Rewrite configs/kronos_finetune.yaml::data.data_path to the absolute output."""
    with yaml_path.open("r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    cfg.setdefault("data", {})["data_path"] = data_path_abs
    with yaml_path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(cfg, fh, sort_keys=False)


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare Kronos fine-tune CSV from Binance parquet")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "configs" / "kronos_finetune.yaml"))
    parser.add_argument("--input-dir", default=str(PROJECT_ROOT / "data" / "raw" / "binance" / "btcusdt_1m"))
    parser.add_argument("--output-csv", default=str(PROJECT_ROOT / "data" / "features" / "kronos" / "btcusdt_1m_kronos.csv"))
    parser.add_argument("--max-gap-minutes", type=int, default=15, help="largest tolerated 1m gap")
    parser.add_argument("--allow-dirty", action="store_true", help="write output even if validators reported errors")
    parser.add_argument("--no-write-csv", action="store_true", help="dry-run only; do not write the CSV")
    parser.add_argument("--update-config", action="store_true", default=True,
                        help="patch configs/kronos_finetune.yaml::data.data_path to the absolute output")
    args = parser.parse_args()

    validate_env(PROJECT_ROOT)

    cfg_path = Path(args.config)
    with cfg_path.open("r", encoding="utf-8") as fh:
        cfg: dict[str, Any] = yaml.safe_load(fh)
    data_cfg = cfg.get("data", {})
    lookback = int(data_cfg.get("lookback_window", 512))
    predict = int(data_cfg.get("predict_window", 5))
    train_ratio = float(data_cfg.get("train_ratio", 0.7))
    val_ratio = float(data_cfg.get("val_ratio", 0.15))
    test_ratio = float(data_cfg.get("test_ratio", 0.15))
    if abs(train_ratio + val_ratio + test_ratio - 1.0) > 1e-6:
        LOG.warning(
            "split ratios do not sum to 1.0",
            extra={"train": train_ratio, "val": val_ratio, "test": test_ratio},
        )

    LOG.info(
        "kronos prep start",
        extra={
            "input_dir": args.input_dir,
            "output_csv": args.output_csv,
            "config": str(cfg_path),
            "lookback": lookback,
            "predict": predict,
            "train_ratio": train_ratio,
            "val_ratio": val_ratio,
            "test_ratio": test_ratio,
        },
    )

    df_raw = _load_parquet_dir(Path(args.input_dir))
    df = _to_kronos_csv_df(df_raw)

    rep = _validate(df, lookback=lookback, predict=predict, max_gap_minutes=args.max_gap_minutes)
    split = _split_report(df, train_ratio=train_ratio, val_ratio=val_ratio, test_ratio=test_ratio,
                          lookback=lookback, predict=predict)

    out_csv = Path(args.output_csv)
    reports_dir = PROJECT_ROOT / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = reports_dir / "kronos_prep.json"
    md_path = reports_dir / "kronos_prep.md"

    summary = {
        "validation": asdict(rep),
        "split": asdict(split),
        "input_dir": str(args.input_dir),
        "output_csv": str(out_csv),
        "config": str(cfg_path),
        "rows": int(len(df)),
    }
    json_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

    md = ["# Kronos fine-tune data prep — report", ""]
    md.append(f"- Input: `{args.input_dir}`")
    md.append(f"- Output CSV: `{out_csv}`")
    md.append(f"- Config: `{cfg_path}`")
    md.append("")
    md.append(f"**Rows:** {rep.rows:,} | **First:** {rep.first_ts} | **Last:** {rep.last_ts}")
    md.append("")
    md.append("## Validation")
    md.append("")
    if rep.ok:
        md.append("- ✅ All validators pass.")
    for e in rep.errors:
        md.append(f"- ❌ {e}")
    for w in rep.warnings:
        md.append(f"- ⚠️ {w}")
    md.append("")
    md.append(f"- duplicates: {rep.duplicates}")
    md.append(f"- gaps: {rep.gaps_count} (missing minutes total: {rep.gaps_total_missing_minutes}, biggest: {rep.biggest_gap_minutes}m)")
    md.append(f"- nan rows: {rep.nan_rows}")
    md.append(f"- OHLC violations: {rep.ohlc_violations}")
    md.append(f"- negative volume / amount: {rep.negative_volume} / {rep.negative_amount}")
    md.append("")
    md.append("## Walk-forward split (temporal, oldest -> newest)")
    md.append("")
    md.append(f"- train ({split.train_ratio:.2f}): rows={split.train_rows:,} | {split.train_first_ts} -> {split.train_last_ts} | windows={split.expected_train_windows:,}")
    md.append(f"- val   ({split.val_ratio:.2f}): rows={split.val_rows:,} | {split.val_first_ts} -> {split.val_last_ts} | windows={split.expected_val_windows:,}")
    md.append(f"- test  ({split.test_ratio:.2f}): rows={split.test_rows:,} | {split.test_first_ts} -> {split.test_last_ts} | windows={split.expected_test_windows:,}")
    md.append("")
    md.append(f"- lookback_window: {lookback} (1m bars per training context)")
    md.append(f"- predict_window: {predict} (1m bars predicted per sample)")
    md.append("")
    md.append("## Senior-quant notes")
    md.append("")
    md.append("- Test set is the **most recent** slice (last 15%); model never trains or early-stops on it. This is the only honest accuracy gate.")
    md.append("- After fine-tune, re-run `scripts/kronos_calibration.py` against the test slice ONLY (use `--candles-dir <test slice>`); compare to baseline 0.57 acc / 0.25 Brier from the zero-shot run.")
    md.append("- Do not retune hyperparameters on the test set — that turns it into a second val set.")
    md.append("- If train/val/test ratios change in the config, re-run this script — Kronos uses the same ratios at training time on the same CSV row count.")
    md.append("")

    md_path.write_text("\n".join(md), encoding="utf-8")
    LOG.info("kronos prep report written", extra={"json": str(json_path), "md": str(md_path)})

    if not rep.ok and not args.allow_dirty:
        for e in rep.errors:
            LOG.error("validator: %s", e)
        LOG.error("validators reported errors; rerun with --allow-dirty to write CSV anyway")
        return 1

    if args.no_write_csv:
        LOG.info("dry-run: skipping CSV write")
    else:
        out_csv.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out_csv, index=False)
        LOG.info("kronos csv written", extra={"path": str(out_csv), "rows": len(df)})

    if args.update_config:
        _patch_yaml_path(cfg_path, str(out_csv.resolve()))
        LOG.info("kronos config patched", extra={"config": str(cfg_path), "data_path": str(out_csv.resolve())})

    return 0


if __name__ == "__main__":
    sys.exit(main())
