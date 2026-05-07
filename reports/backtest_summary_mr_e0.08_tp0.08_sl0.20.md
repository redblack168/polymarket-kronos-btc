# Backtest summary

- Model: `mean-rev`
- Aligned windows used: 2250 (only_closed=True)
- Trades: **2250**
- Win rate: **0.6031** (NaN if 0 trades)
- Total PnL: **$1993.2984**
- Avg PnL / trade: $0.8859
- Sharpe-like (mean/std): 0.0643
- Max drawdown: $-227.5325 (-22.71%)
- Ending equity: $2993.2984 (start $1000.00)
- Exit reasons: TP:1353, SL:758, TIMESTOP:134, RESOLVE:5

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

- Trades CSV: `reports/backtest_trades_mr_e0.08_tp0.08_sl0.20.csv`
- Equity CSV: `reports/backtest_equity_mr_e0.08_tp0.08_sl0.20.csv`
- Summary JSON: `reports/backtest_summary_mr_e0.08_tp0.08_sl0.20.json`