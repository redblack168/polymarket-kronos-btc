# Backtest summary

- Model: `momentum`
- Aligned windows used: 200 (only_closed=True)
- Trades: **200**
- Win rate: **0.5600** (NaN if 0 trades)
- Total PnL: **$-0.6997**
- Avg PnL / trade: $-0.0035
- Sharpe-like (mean/std): -0.0009
- Max drawdown: $-71.2312 (-7.00%)
- Ending equity: $999.3003 (start $1000.00)
- Exit reasons: TP:106, SL:52, TIMESTOP:35, RESOLVE:7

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

- Trades CSV: `reports/backtest_trades_15m_v2_momentum.csv`
- Equity CSV: `reports/backtest_equity_15m_v2_momentum.csv`
- Summary JSON: `reports/backtest_summary_15m_v2_momentum.json`