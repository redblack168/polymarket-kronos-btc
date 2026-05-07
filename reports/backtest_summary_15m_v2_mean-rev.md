# Backtest summary

- Model: `mean-rev`
- Aligned windows used: 200 (only_closed=True)
- Trades: **200**
- Win rate: **0.4800** (NaN if 0 trades)
- Total PnL: **$-142.5133**
- Avg PnL / trade: $-0.7126
- Sharpe-like (mean/std): -0.1980
- Max drawdown: $-147.7612 (-14.76%)
- Ending equity: $857.4867 (start $1000.00)
- Exit reasons: TP:96, SL:59, TIMESTOP:45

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

- Trades CSV: `reports/backtest_trades_15m_v2_mean-rev.csv`
- Equity CSV: `reports/backtest_equity_15m_v2_mean-rev.csv`
- Summary JSON: `reports/backtest_summary_15m_v2_mean-rev.json`