# Backtest summary

- Model: `mean-rev`
- Aligned windows used: 2250 (only_closed=True)
- Trades: **2250**
- Win rate: **0.5924** (NaN if 0 trades)
- Total PnL: **$2046.3487**
- Avg PnL / trade: $0.9095
- Sharpe-like (mean/std): 0.0642
- Max drawdown: $-249.8391 (-24.87%)
- Ending equity: $3046.3487 (start $1000.00)
- Exit reasons: TP:1327, SL:786, TIMESTOP:126, RESOLVE:11

## Strategy parameters

- min_edge: 0.05
- no_trade_zone: 0.02
- slippage_bps: 5
- fees_bps: 0
- TP / SL token move: 0.08 / 0.2
- time_stop_seconds: 720
- decision_interval_seconds: 60
- max_trades_per_window: 1

## Outputs

- Trades CSV: `reports/backtest_trades_mr_e0.10_tp0.08_sl0.20.csv`
- Equity CSV: `reports/backtest_equity_mr_e0.10_tp0.08_sl0.20.csv`
- Summary JSON: `reports/backtest_summary_mr_e0.10_tp0.08_sl0.20.json`