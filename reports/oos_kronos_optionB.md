# Out-of-sample validation — 15m Kronos

- Trades file: `reports/backtest_trades_kronos_optionB.csv`
- IS / OOS boundary: **2026-03-13** (Kronos train_end)
- Model: kronos-small fine-tuned, predict_window=15, samples=2

## Headline

| Slice | n | Win rate | Total PnL | Avg / trade | Std / trade | Slice DD |
|---|---:|---:|---:|---:|---:|---:|
| IS  (< 2026-03-13) | 1593 | 0.4827 | $1047.44 | $0.6575 | 15.069 | $-167.74 |
| OOS (>= 2026-03-13) | 655 | 0.4550 | $103.34 | $0.1578 | 5.890 | $-123.66 |

**OOS / IS edge ratio:** 0.240 (24.0%)

⚠️ OOS edge is <30% of IS edge — alpha is mostly in-sample fitting.

## Per-month detail

| Month | n | Win | PnL | Avg | Slice |
|---|---:|---:|---:|---:|---|
| 2025-09 | 250 | 0.500 | $99.25 | $0.3970 | IS |
| 2025-10 | 249 | 0.458 | $-10.01 | $-0.0402 | IS |
| 2025-11 | 250 | 0.492 | $535.22 | $2.1409 | IS |
| 2025-12 | 250 | 0.452 | $-68.84 | $-0.2754 | IS |
| 2026-01 | 250 | 0.476 | $198.37 | $0.7935 | IS |
| 2026-02 | 250 | 0.500 | $217.74 | $0.8710 | IS |
| 2026-03 | 249 | 0.514 | $171.87 | $0.6902 | IS |
| 2026-04 | 250 | 0.504 | $99.78 | $0.3991 | OOS |
| 2026-05 | 250 | 0.376 | $-92.60 | $-0.3704 | OOS |

## Senior-quant interpretation

- IS performance is the *upper bound*: the model fitted these patterns.
- OOS performance is the *honest estimate* of live edge.
- A live deploy will track OOS, not IS. Sizing should reflect OOS economics.
