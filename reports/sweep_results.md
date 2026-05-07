# Hyperparameter sweep — backtest results

- Aligned windows: 46 (30 closed)
- Models: `mean-rev, kronos`
- min_edge × tp × sl = 3 × 2 × 3 = 18 cells per model

## mean-rev

Top-5 cells by total PnL:

| min_edge | tp | sl | trades | win | pnl | dd | exits |
|---:|---:|---:|---:|---:|---:|---:|---|
| 0.080 | 0.080 | 0.200 | 30 | 0.600 | $39.75 | $-26.85 | TP:18, SL:10, TIMESTOP:2 |
| 0.080 | 0.080 | 0.100 | 30 | 0.567 | $39.31 | $-25.92 | TP:17, SL:13 |
| 0.080 | 0.080 | 0.150 | 30 | 0.567 | $38.36 | $-25.92 | TP:17, SL:13 |
| 0.080 | 0.050 | 0.200 | 30 | 0.633 | $29.18 | $-26.85 | TP:19, SL:9, TIMESTOP:2 |
| 0.080 | 0.050 | 0.100 | 30 | 0.600 | $28.74 | $-25.92 | TP:18, SL:12 |

Bottom-3 cells:

| min_edge | tp | sl | trades | win | pnl | dd |
|---:|---:|---:|---:|---:|---:|---:|
| 0.100 | 0.050 | 0.100 | 30 | 0.500 | $-4.35 | $-31.32 |
| 0.100 | 0.050 | 0.150 | 30 | 0.500 | $-7.94 | $-31.32 |
| 0.100 | 0.050 | 0.200 | 30 | 0.533 | $-9.72 | $-35.60 |

- Cells profitable (PnL > 0): 13 / 18
- Median PnL across grid: $20.29
- Median trades per cell: 30

## kronos

Top-5 cells by total PnL:

| min_edge | tp | sl | trades | win | pnl | dd | exits |
|---:|---:|---:|---:|---:|---:|---:|---|
| 0.050 | 0.050 | 0.150 | 30 | 0.667 | $47.79 | $-12.83 | TP:15, SL:9, EDGE_GONE:6 |
| 0.100 | 0.050 | 0.150 | 30 | 0.600 | $16.38 | $-25.15 | TP:15, SL:9, EDGE_GONE:5, RESOLVE:1 |
| 0.050 | 0.050 | 0.200 | 30 | 0.533 | $15.08 | $-40.48 | TP:13, EDGE_GONE:10, SL:4, RESOLVE:2, TIMESTOP:1 |
| 0.080 | 0.050 | 0.200 | 30 | 0.533 | $10.87 | $-26.50 | TP:15, EDGE_GONE:8, SL:5, RESOLVE:2 |
| 0.080 | 0.080 | 0.200 | 30 | 0.533 | $9.11 | $-17.11 | TP:11, EDGE_GONE:10, SL:7, RESOLVE:1, TIMESTOP:1 |

Bottom-3 cells:

| min_edge | tp | sl | trades | win | pnl | dd |
|---:|---:|---:|---:|---:|---:|---:|
| 0.100 | 0.050 | 0.200 | 30 | 0.367 | $-35.83 | $-57.92 |
| 0.080 | 0.080 | 0.100 | 30 | 0.467 | $-36.87 | $-63.46 |
| 0.100 | 0.050 | 0.100 | 29 | 0.345 | $-41.50 | $-39.78 |

- Cells profitable (PnL > 0): 7 / 18
- Median PnL across grid: $-7.22
- Median trades per cell: 30

## Senior-quant notes

- A cell that wins big with N=2 trades is overfit, not signal. Look at trades count alongside PnL.
- If the same (tp, sl) ranking shows up across BOTH models, that's a strategy-level finding (not model-specific).
- The sample is 30 closed windows on the smoke fetch — re-run after a richer Polymarket pull.
