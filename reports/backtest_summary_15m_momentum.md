# Backtest summary

- Model: `momentum`
- Aligned windows used: 200 (only_closed=True)
- Trades: **200**
- Win rate: **0.4050** (NaN if 0 trades)
- Total PnL: **$-50.3315**
- Avg PnL / trade: $-0.2517
- Sharpe-like (mean/std): -0.1093
- Max drawdown: $-62.5626 (-6.23%)
- Ending equity: $949.6685 (start $1000.00)
- Exit reasons: TIMESTOP:93, TP:81, SL:26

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

- Trades CSV: `reports/backtest_trades_15m_momentum.csv`
- Equity CSV: `reports/backtest_equity_15m_momentum.csv`
- Summary JSON: `reports/backtest_summary_15m_momentum.json`