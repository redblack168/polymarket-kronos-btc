# Backtest summary

- Model: `perfect-foresight`
- Aligned windows used: 200 (only_closed=True)
- Trades: **200**
- Win rate: **0.8600** (NaN if 0 trades)
- Total PnL: **$350.8699**
- Avg PnL / trade: $1.7543
- Sharpe-like (mean/std): 0.7096
- Max drawdown: $-12.7158 (-1.27%)
- Ending equity: $1350.8699 (start $1000.00)
- Exit reasons: TP:168, TIMESTOP:20, SL:8, RESOLVE:4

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

- Trades CSV: `reports/backtest_trades_15m_v2_perfect-foresight.csv`
- Equity CSV: `reports/backtest_equity_15m_v2_perfect-foresight.csv`
- Summary JSON: `reports/backtest_summary_15m_v2_perfect-foresight.json`