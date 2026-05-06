# Kronos walk-forward calibration

- Variant: `kronos-small` (samples=8, lookback=512)
- Windows: **100** | actual up-rate: **0.440**
- Data range: 2025-11-07 16:43:00+00:00 → 2026-05-06 16:42:00+00:00

## Accuracy & Brier (lower Brier = better)

| Predictor | Accuracy | Brier |
|---|---:|---:|
| **Kronos** | 0.5000 | 0.3033 |
| Majority (0.5) | 0.5600 | 0.2500 |
| Momentum (last 5m) | 0.4300 | 0.5700 |
| Mean-reversion | 0.5700 | 0.4300 |

## Kronos P(up) distribution

- mean: 0.379
- std: 0.206

## Reading the result

- A senior-quant rule of thumb: **a model that doesn't beat the best naive baseline by a clear margin (≥1pp accuracy and lower Brier) is not adding value** — fine-tuning effort should focus on closing that gap.
- Brier score is more robust than accuracy here because the model predicts probabilities, not just direction. Lower is better; 0.25 is the trivial 0.5-everywhere score.
- Sample size is small at 100; do NOT take a 1-2pp accuracy difference as significant. Re-run on the 180-day fetch once it lands.
