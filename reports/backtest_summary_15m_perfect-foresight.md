# Backtest summary

- Model: `perfect-foresight`
- Aligned windows used: 200 (only_closed=True)
- Trades: **200**
- Win rate: **0.7800** (NaN if 0 trades)
- Total PnL: **$237.3302**
- Avg PnL / trade: $1.1867
- Sharpe-like (mean/std): 0.8171
- Max drawdown: $-5.3030 (-0.50%)
- Ending equity: $1237.3302 (start $1000.00)
- Exit reasons: TP:156, TIMESTOP:41, SL:3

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

- Trades CSV: `reports/backtest_trades_15m_perfect-foresight.csv`
- Equity CSV: `reports/backtest_equity_15m_perfect-foresight.csv`
- Summary JSON: `reports/backtest_summary_15m_perfect-foresight.json`