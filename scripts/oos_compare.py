"""Cross-strategy / cross-cell OOS comparison.

Loads multiple backtest_trades*.csv files and produces a single comparison
table with IS / OOS / per-month metrics for each. Used to decide whether
mean-rev's edge is genuinely robust cross-regime, or just bigger IS overfit.

Default: compares the Kronos 15m result + top-3 mean-rev sweep cells.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BOUNDARY = "2026-03-13"

DEFAULT_FILES = {
    "kronos_15m_h15": "reports/backtest_trades_15m_kronos_strat2k.csv",
    "meanrev_e0.10_tp0.08_sl0.20": "reports/backtest_trades_mr_e0.10_tp0.08_sl0.20.csv",
    "meanrev_e0.08_tp0.08_sl0.20": "reports/backtest_trades_mr_e0.08_tp0.08_sl0.20.csv",
    "meanrev_e0.08_tp0.08_sl0.15": "reports/backtest_trades_mr_e0.08_tp0.08_sl0.15.csv",
}


def _stats(sub: pd.DataFrame) -> dict[str, float | int]:
    if sub.empty:
        return {"n": 0, "win": float("nan"), "pnl": 0.0, "avg": 0.0, "dd": 0.0}
    cum = sub["pnl_usd"].cumsum()
    drawdown = float((cum - cum.cummax()).min())
    return {
        "n": int(len(sub)),
        "win": float((sub["pnl_usd"] > 0).mean()),
        "pnl": float(sub["pnl_usd"].sum()),
        "avg": float(sub["pnl_usd"].mean()),
        "dd": drawdown,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Cross-strategy OOS comparison")
    parser.add_argument("--boundary", default=DEFAULT_BOUNDARY,
                        help="IS/OOS split date (Kronos train_end)")
    parser.add_argument("--out", default=str(PROJECT_ROOT / "reports" / "oos_compare.md"))
    args = parser.parse_args()

    boundary = pd.Timestamp(args.boundary, tz="UTC")
    md = ["# Cross-strategy OOS comparison", "",
          f"- IS/OOS boundary: **{args.boundary}**", ""]

    md.append("## Headline (per strategy)")
    md.append("")
    md.append("| Strategy | n | Win | PnL | Avg/trade | DD | Slice |")
    md.append("|---|---:|---:|---:|---:|---:|---|")

    rows = []
    for label, path in DEFAULT_FILES.items():
        full = PROJECT_ROOT / path
        if not full.exists():
            md.append(f"| {label} | — | — | — | — | — | (file missing: `{path}`) |")
            continue
        df = pd.read_csv(full)
        df["entry_ts"] = pd.to_datetime(df["entry_ts"], utc=True)

        is_df = df[df["entry_ts"] < boundary]
        oos_df = df[df["entry_ts"] >= boundary]
        all_s = _stats(df)
        is_s = _stats(is_df)
        oos_s = _stats(oos_df)
        rows.append((label, all_s, is_s, oos_s))

        md.append(f"| {label} | {all_s['n']} | {all_s['win']:.3f} | ${all_s['pnl']:.2f} | ${all_s['avg']:.4f} | ${all_s['dd']:.2f} | ALL |")
        md.append(f"| {label} (IS) | {is_s['n']} | {is_s['win']:.3f} | ${is_s['pnl']:.2f} | ${is_s['avg']:.4f} | ${is_s['dd']:.2f} | IS |")
        md.append(f"| {label} (OOS) | {oos_s['n']} | {oos_s['win']:.3f} | ${oos_s['pnl']:.2f} | ${oos_s['avg']:.4f} | ${oos_s['dd']:.2f} | OOS |")
    md.append("")

    # OOS / IS ratio per strategy + cross-strategy ranking on OOS
    md.append("## OOS / IS edge ratio (avg/trade)")
    md.append("")
    md.append("| Strategy | IS avg | OOS avg | Ratio | Verdict |")
    md.append("|---|---:|---:|---:|---|")
    for label, _all, is_s, oos_s in rows:
        if is_s["avg"] == 0:
            verdict = "—"
            ratio_str = "—"
        else:
            r = oos_s["avg"] / is_s["avg"]
            ratio_str = f"{r:.3f}"
            if r < 0:
                verdict = "⛔ flipped sign"
            elif r < 0.30:
                verdict = "⚠️ <30% — IS-fit"
            elif r < 0.70:
                verdict = "⚠️ 30–70% — decay"
            else:
                verdict = "✅ ≥70% — robust"
        md.append(f"| {label} | ${is_s['avg']:.4f} | ${oos_s['avg']:.4f} | {ratio_str} | {verdict} |")
    md.append("")

    md.append("## OOS-only ranking")
    md.append("")
    md.append("| Strategy | OOS n | OOS win | OOS PnL | OOS Avg/trade | OOS DD |")
    md.append("|---|---:|---:|---:|---:|---:|")
    rows_sorted = sorted(rows, key=lambda r: r[3]["pnl"], reverse=True)
    for label, _all, _is, oos_s in rows_sorted:
        md.append(f"| {label} | {oos_s['n']} | {oos_s['win']:.3f} | ${oos_s['pnl']:.2f} | ${oos_s['avg']:.4f} | ${oos_s['dd']:.2f} |")
    md.append("")

    md.append("## Per-month PnL (each strategy)")
    md.append("")
    for label, *_ in rows:
        full = PROJECT_ROOT / DEFAULT_FILES[label]
        df = pd.read_csv(full)
        df["entry_ts"] = pd.to_datetime(df["entry_ts"], utc=True)
        df["month"] = df["entry_ts"].dt.to_period("M")
        by_m = df.groupby("month").agg(n=("pnl_usd", "size"), pnl=("pnl_usd", "sum"),
                                       win=("pnl_usd", lambda x: (x > 0).mean())).reset_index()
        md.append(f"### {label}")
        md.append("")
        md.append("| Month | n | Win | PnL |")
        md.append("|---|---:|---:|---:|")
        for _, r in by_m.iterrows():
            md.append(f"| {r['month']} | {int(r['n'])} | {r['win']:.3f} | ${r['pnl']:.2f} |")
        md.append("")

    md.append("## Senior-quant verdict")
    md.append("")
    md.append("- **OOS PnL** is what matters for live deploy economics, not IS PnL.")
    md.append("- **OOS/IS ratio ≥ 0.70** = robust strategy; 0.30–0.70 = thin OOS edge; <0.30 = mostly IS-fit.")
    md.append("- A model with OOS PnL > Kronos's OOS PnL on the same boundary is a better candidate.")
    md.append("")
    out = Path(args.out)
    out.write_text("\n".join(md), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
