# Backtest summary

- Model: `mean-rev`
- Aligned windows used: 2250 (only_closed=True)
- Trades: **2250**
- Win rate: **0.3604** (NaN if 0 trades)
- Total PnL: **$3330.7548**
- Avg PnL / trade: $1.4803
- Sharpe-like (mean/std): 0.0653
- Max drawdown: $-260.1752 (-11.28%)
- Ending equity: $4330.7548 (start $1000.00)
- Exit reasons: TIMESTOP:1386, RESOLVE:864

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

- Trades CSV: `reports/backtest_trades_15m_meanrev_ts_real_slip.csv`
- Equity CSV: `reports/backtest_equity_15m_meanrev_ts_real_slip.csv`
- Summary JSON: `reports/backtest_summary_15m_meanrev_ts_real_slip.json`