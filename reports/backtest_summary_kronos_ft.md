# Backtest summary

- Model: `kronos` (variant=kronos-small, samples=4)
- Aligned windows used: 30 (only_closed=True)
- Trades: **30**
- Win rate: **0.5000** (NaN if 0 trades)
- Total PnL: **$-15.3564**
- Avg PnL / trade: $-0.5119
- Sharpe-like (mean/std): -0.1016
- Max drawdown: $-46.3172 (-4.52%)
- Ending equity: $984.6436 (start $1000.00)
- Exit reasons: TP:14, SL:10, EDGE_GONE:5, RESOLVE:1

## Strategy parameters

- min_edge: 0.05
- no_trade_zone: 0.02
- slippage_bps: 5
- fees_bps: 0
- TP / SL token move: 0.05 / 0.1
- time_stop_seconds: 240
- decision_interval_seconds: 60
- max_trades_per_window: 2

## Outputs

- Trades CSV: `reports/backtest_trades_kronos_ft.csv`
- Equity CSV: `reports/backtest_equity_kronos_ft.csv`
- Summary JSON: `reports/backtest_summary_kronos_ft.json`