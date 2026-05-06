# Kronos fine-tune data prep — report

- Input: `/home/cola/polymarket/data/raw/binance/btcusdt_1m`
- Output CSV: `/home/cola/polymarket/data/features/kronos/btcusdt_1m_kronos.csv`
- Config: `/home/cola/polymarket/configs/kronos_finetune.yaml`

**Rows:** 259,200 | **First:** 2025-11-07 16:43:00 | **Last:** 2026-05-06 16:42:00

## Validation

- ✅ All validators pass.

- duplicates: 0
- gaps: 0 (missing minutes total: 0, biggest: 0m)
- nan rows: 0
- OHLC violations: 0
- negative volume / amount: 0 / 0

## Walk-forward split (temporal, oldest -> newest)

- train (0.70): rows=181,440 | 2025-11-07 16:43:00 -> 2026-03-13 16:42:00 | windows=180,924
- val   (0.15): rows=38,880 | 2026-03-13 16:43:00 -> 2026-04-09 16:42:00 | windows=38,364
- test  (0.15): rows=38,880 | 2026-04-09 16:43:00 -> 2026-05-06 16:42:00 | windows=38,364

- lookback_window: 512 (1m bars per training context)
- predict_window: 5 (1m bars predicted per sample)

## Senior-quant notes

- Test set is the **most recent** slice (last 15%); model never trains or early-stops on it. This is the only honest accuracy gate.
- After fine-tune, re-run `scripts/kronos_calibration.py` against the test slice ONLY (use `--candles-dir <test slice>`); compare to baseline 0.57 acc / 0.25 Brier from the zero-shot run.
- Do not retune hyperparameters on the test set — that turns it into a second val set.
- If train/val/test ratios change in the config, re-run this script — Kronos uses the same ratios at training time on the same CSV row count.
