# Out-of-sample validation — 15m Kronos

- Trades file: `reports/backtest_trades_15m_meanrev_hold2resolve.csv`
- IS / OOS boundary: **2026-03-13** (Kronos train_end)
- Model: kronos-small fine-tuned, predict_window=15, samples=2

## Headline

| Slice | n | Win rate | Total PnL | Avg / trade | Std / trade | Slice DD |
|---|---:|---:|---:|---:|---:|---:|
| IS  (< 2026-03-13) | 1595 | 0.3699 | $3537.44 | $2.2178 | 26.513 | $-160.10 |
| OOS (>= 2026-03-13) | 655 | 0.3527 | $463.79 | $0.7081 | 11.088 | $-244.45 |

**OOS / IS edge ratio:** 0.319 (31.9%)

⚠️ OOS edge is 30–70% of IS edge — meaningful decay, but signal still positive.

## Per-month detail

| Month | n | Win | PnL | Avg | Slice |
|---|---:|---:|---:|---:|---|
| 2025-09 | 250 | 0.380 | $170.61 | $0.6824 | IS |
| 2025-10 | 250 | 0.372 | $480.82 | $1.9233 | IS |
| 2025-11 | 250 | 0.392 | $1391.73 | $5.5669 | IS |
| 2025-12 | 250 | 0.364 | $333.41 | $1.3337 | IS |
| 2026-01 | 250 | 0.368 | $729.63 | $2.9185 | IS |
| 2026-02 | 250 | 0.364 | $421.57 | $1.6863 | IS |
| 2026-03 | 250 | 0.352 | $164.33 | $0.6573 | IS |
| 2026-04 | 250 | 0.336 | $139.99 | $0.5599 | OOS |
| 2026-05 | 250 | 0.356 | $169.14 | $0.6766 | OOS |

## Senior-quant interpretation

- IS performance is the *upper bound*: the model fitted these patterns.
- OOS performance is the *honest estimate* of live edge.
- A live deploy will track OOS, not IS. Sizing should reflect OOS economics.
