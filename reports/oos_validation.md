# Out-of-sample validation — 15m Kronos

- Trades file: `/home/cola/polymarket/reports/backtest_trades_15m_kronos_strat2k.csv`
- IS / OOS boundary: **2026-03-13** (Kronos train_end)
- Model: kronos-small fine-tuned, predict_window=15, samples=2

## Headline

| Slice | n | Win rate | Total PnL | Avg / trade | Std / trade | Slice DD |
|---|---:|---:|---:|---:|---:|---:|
| IS  (< 2026-03-13) | 1594 | 0.5527 | $1186.90 | $0.7446 | 15.035 | $-118.92 |
| OOS (>= 2026-03-13) | 655 | 0.5634 | $73.50 | $0.1122 | 3.972 | $-83.06 |

**OOS / IS edge ratio:** 0.151 (15.1%)

⚠️ OOS edge is <30% of IS edge — alpha is mostly in-sample fitting.

## Per-month detail

| Month | n | Win | PnL | Avg | Slice |
|---|---:|---:|---:|---:|---|
| 2025-09 | 250 | 0.584 | $88.54 | $0.3542 | IS |
| 2025-10 | 250 | 0.504 | $-87.89 | $-0.3516 | IS |
| 2025-11 | 250 | 0.576 | $679.09 | $2.7163 | IS |
| 2025-12 | 250 | 0.532 | $32.96 | $0.1318 | IS |
| 2026-01 | 250 | 0.604 | $133.11 | $0.5325 | IS |
| 2026-02 | 249 | 0.506 | $17.29 | $0.0695 | IS |
| 2026-03 | 250 | 0.600 | $375.36 | $1.5014 | IS |
| 2026-04 | 250 | 0.592 | $25.17 | $0.1007 | OOS |
| 2026-05 | 250 | 0.504 | $-3.23 | $-0.0129 | OOS |

## Senior-quant interpretation

- IS performance is the *upper bound*: the model fitted these patterns.
- OOS performance is the *honest estimate* of live edge.
- A live deploy will track OOS, not IS. Sizing should reflect OOS economics.
