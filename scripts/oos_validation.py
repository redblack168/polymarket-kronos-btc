"""Out-of-sample validation of the 15m Kronos backtest.

Splits a backtest trades CSV by month into:
  IS  (in-sample)  : Sep 2025 → Mar 2026 (Kronos training+val data)
  OOS (out-of-sample): Apr 2026 → May 2026 (after the Kronos training cutoff)

The Kronos fine-tune used the prepared CSV's 70/15/15 temporal split per
configs/kronos_finetune.yaml. With the CSV spanning Nov 2025 → May 2026:
  - train (70%) ≈ Nov 7, 2025 → Mar 13, 2026
  - val   (15%) ≈ Mar 13 → Apr 9, 2026
  - test  (15%) ≈ Apr 9 → May 7, 2026

The backtest spans Sep 2025 → May 2026. So:
  - Sep–Oct 2025 → never in the model's training (good — these trade as
    if the model is forecasting blind on history that predates its data)
  - Nov 2025 – Mar 12 2026 → IS train (the model fitted these patterns)
  - Mar 13 – Apr 9 2026 → val (early-stop saw it but didn't fit to it)
  - Apr 10 – May 7 → test (model never saw these in any form)

For a single-cut OOS, we use March 13, 2026 as the boundary.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# IS/OOS boundary aligned with the Kronos train end (per configs/kronos_finetune.yaml,
# train_ratio=0.70 of a 180-day CSV starting 2025-11-07 → train ends ~2026-03-13)
DEFAULT_TRAIN_END = "2026-03-13"


def main() -> int:
    parser = argparse.ArgumentParser(description="OOS validation of a Kronos backtest")
    parser.add_argument("--trades", default=str(PROJECT_ROOT / "reports" / "backtest_trades_15m_kronos_strat2k.csv"))
    parser.add_argument("--train-end", default=DEFAULT_TRAIN_END,
                        help=f"date string; trades on/after this are OOS. default: {DEFAULT_TRAIN_END}")
    parser.add_argument("--out", default=str(PROJECT_ROOT / "reports" / "oos_validation.md"))
    args = parser.parse_args()

    df = pd.read_csv(args.trades)
    df["entry_ts"] = pd.to_datetime(df["entry_ts"], utc=True)
    boundary = pd.Timestamp(args.train_end, tz="UTC")
    is_mask = df["entry_ts"] < boundary
    oos_mask = ~is_mask

    def _stats(sub: pd.DataFrame) -> dict[str, float | int]:
        if sub.empty:
            return {"n": 0, "win_rate": float("nan"), "pnl": 0.0, "avg": 0.0,
                    "std": float("nan"), "dd": 0.0}
        cum = sub["pnl_usd"].cumsum()
        running_max = cum.cummax()
        dd = float((cum - running_max).min())
        return {
            "n": int(len(sub)),
            "win_rate": float((sub["pnl_usd"] > 0).mean()),
            "pnl": float(sub["pnl_usd"].sum()),
            "avg": float(sub["pnl_usd"].mean()),
            "std": float(sub["pnl_usd"].std(ddof=0)),
            "dd": dd,
        }

    is_s = _stats(df[is_mask])
    oos_s = _stats(df[oos_mask])

    md = ["# Out-of-sample validation — 15m Kronos", ""]
    md.append(f"- Trades file: `{args.trades}`")
    md.append(f"- IS / OOS boundary: **{args.train_end}** (Kronos train_end)")
    md.append("- Model: kronos-small fine-tuned, predict_window=15, samples=2")
    md.append("")
    md.append("## Headline")
    md.append("")
    md.append("| Slice | n | Win rate | Total PnL | Avg / trade | Std / trade | Slice DD |")
    md.append("|---|---:|---:|---:|---:|---:|---:|")
    md.append(f"| IS  (< {args.train_end}) | {is_s['n']} | {is_s['win_rate']:.4f} | ${is_s['pnl']:.2f} | ${is_s['avg']:.4f} | {is_s['std']:.3f} | ${is_s['dd']:.2f} |")
    md.append(f"| OOS (>= {args.train_end}) | {oos_s['n']} | {oos_s['win_rate']:.4f} | ${oos_s['pnl']:.2f} | ${oos_s['avg']:.4f} | {oos_s['std']:.3f} | ${oos_s['dd']:.2f} |")
    md.append("")

    if is_s['avg'] != 0 and oos_s['avg'] != 0:
        ratio = oos_s["avg"] / is_s["avg"]
        md.append(f"**OOS / IS edge ratio:** {ratio:.3f} ({ratio*100:.1f}%)")
        if ratio < 0:
            md.append("")
            md.append("⛔ OOS edge has FLIPPED SIGN. The model is anti-edge in the test period.")
        elif ratio < 0.30:
            md.append("")
            md.append("⚠️ OOS edge is <30% of IS edge — alpha is mostly in-sample fitting.")
        elif ratio < 0.70:
            md.append("")
            md.append("⚠️ OOS edge is 30–70% of IS edge — meaningful decay, but signal still positive.")
        else:
            md.append("")
            md.append("✅ OOS edge holds at >70% of IS — alpha appears regime-stable.")

    md.append("")
    md.append("## Per-month detail")
    md.append("")
    df["month"] = df["entry_ts"].dt.to_period("M")
    by_m = df.groupby("month").agg(
        n=("pnl_usd", "size"),
        win=("pnl_usd", lambda x: (x > 0).mean()),
        pnl=("pnl_usd", "sum"),
        avg=("pnl_usd", "mean"),
    )
    md.append("| Month | n | Win | PnL | Avg | Slice |")
    md.append("|---|---:|---:|---:|---:|---|")
    for m, row in by_m.iterrows():
        slice_label = "IS" if pd.Timestamp(str(m) + "-01", tz="UTC") < boundary else "OOS"
        md.append(f"| {m} | {int(row['n'])} | {row['win']:.3f} | ${row['pnl']:.2f} | ${row['avg']:.4f} | {slice_label} |")
    md.append("")
    md.append("## Senior-quant interpretation")
    md.append("")
    md.append("- IS performance is the *upper bound*: the model fitted these patterns.")
    md.append("- OOS performance is the *honest estimate* of live edge.")
    md.append("- A live deploy will track OOS, not IS. Sizing should reflect OOS economics.")
    md.append("")

    out = Path(args.out)
    out.write_text("\n".join(md), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
