# Hyperparameter sweep — backtest results

- Aligned windows: 2250 (2250 closed)
- Models: `mean-rev`
- min_edge × tp × sl = 3 × 2 × 3 = 18 cells per model

## mean-rev

Top-5 cells by total PnL:

| min_edge | tp | sl | trades | win | pnl | dd | exits |
|---:|---:|---:|---:|---:|---:|---:|---|
| 0.100 | 0.080 | 0.200 | 2250 | 0.592 | $2046.35 | $-249.84 | TP:1327, SL:786, TIMESTOP:126, RESOLVE:11 |
| 0.080 | 0.080 | 0.200 | 2250 | 0.603 | $1993.30 | $-227.53 | TP:1353, SL:758, TIMESTOP:134, RESOLVE:5 |
| 0.100 | 0.080 | 0.150 | 2250 | 0.555 | $1928.58 | $-198.62 | TP:1242, SL:926, TIMESTOP:73, RESOLVE:9 |
| 0.080 | 0.080 | 0.150 | 2250 | 0.567 | $1868.22 | $-162.77 | TP:1271, SL:898, TIMESTOP:76, RESOLVE:5 |
| 0.100 | 0.080 | 0.100 | 2250 | 0.504 | $1847.73 | $-190.58 | TP:1129, SL:1074, TIMESTOP:40, RESOLVE:7 |

Bottom-3 cells:

| min_edge | tp | sl | trades | win | pnl | dd |
|---:|---:|---:|---:|---:|---:|---:|
| 0.050 | 0.050 | 0.200 | 2250 | 0.647 | $1471.26 | $-221.51 |
| 0.050 | 0.050 | 0.150 | 2250 | 0.608 | $1384.16 | $-198.71 |
| 0.050 | 0.050 | 0.100 | 2250 | 0.560 | $1376.85 | $-180.25 |

- Cells profitable (PnL > 0): 18 / 18
- Median PnL across grid: $1723.26
- Median trades per cell: 2250

## Senior-quant notes

- A cell that wins big with N=2 trades is overfit, not signal. Look at trades count alongside PnL.
- If the same (tp, sl) ranking shows up across BOTH models, that's a strategy-level finding (not model-specific).
- The sample is 30 closed windows on the smoke fetch — re-run after a richer Polymarket pull.
