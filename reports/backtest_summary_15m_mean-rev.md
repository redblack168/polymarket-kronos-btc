# Backtest summary

- Model: `mean-rev`
- Aligned windows used: 200 (only_closed=True)
- Trades: **200**
- Win rate: **0.3850** (NaN if 0 trades)
- Total PnL: **$-73.2574**
- Avg PnL / trade: $-0.3663
- Sharpe-like (mean/std): -0.1680
- Max drawdown: $-85.1889 (-8.45%)
- Ending equity: $926.7426 (start $1000.00)
- Exit reasons: TIMESTOP:101, TP:77, SL:22

## Strategy parameters

- min_edge: 0.05
- no_trade_zone: 0.02
- slippage_bps: 5
- fees_bps: 0
- TP / SL token move: 0.05 / 0.15
- time_stop_seconds: 240
- decision_interval_seconds: 60
- max_trades_per_window: 2

## Outputs

- Trades CSV: `reports/backtest_trades_15m_mean-rev.csv`
- Equity CSV: `reports/backtest_equity_15m_mean-rev.csv`
- Summary JSON: `reports/backtest_summary_15m_mean-rev.json`