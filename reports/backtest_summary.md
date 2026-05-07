# Backtest summary

- Model: `perfect-foresight`
- Aligned windows used: 30 (only_closed=True)
- Trades: **30**
- Win rate: **0.7333** (NaN if 0 trades)
- Total PnL: **$50.9505**
- Avg PnL / trade: $1.6983
- Sharpe-like (mean/std): 0.3043
- Max drawdown: $-21.5323 (-2.08%)
- Ending equity: $1050.9505 (start $1000.00)
- Exit reasons: TP:22, SL:8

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

- Trades CSV: `reports/backtest_trades.csv`
- Equity CSV: `reports/backtest_equity.csv`
- Summary JSON: `reports/backtest_summary.json`