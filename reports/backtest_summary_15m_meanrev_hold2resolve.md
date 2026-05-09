# Backtest summary

- Model: `mean-rev`
- Aligned windows used: 2250 (only_closed=True)
- Trades: **2250**
- Win rate: **0.3649** (NaN if 0 trades)
- Total PnL: **$4001.2255**
- Avg PnL / trade: $1.7783
- Sharpe-like (mean/std): 0.0769
- Max drawdown: $-244.4465 (-9.15%)
- Ending equity: $5001.2255 (start $1000.00)
- Exit reasons: TIMESTOP:1374, RESOLVE:876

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

- Trades CSV: `reports/backtest_trades_15m_meanrev_hold2resolve.csv`
- Equity CSV: `reports/backtest_equity_15m_meanrev_hold2resolve.csv`
- Summary JSON: `reports/backtest_summary_15m_meanrev_hold2resolve.json`