# Backtest summary

- Model: `kronos` (variant=kronos-small, samples=4)
- Aligned windows used: 50 (only_closed=True)
- Trades: **50**
- Win rate: **0.5400** (NaN if 0 trades)
- Total PnL: **$-12.3710**
- Avg PnL / trade: $-0.2474
- Sharpe-like (mean/std): -0.0915
- Max drawdown: $-12.6553 (-1.27%)
- Ending equity: $987.6290 (start $1000.00)
- Exit reasons: EDGE_GONE:30, TP:13, SL:7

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

- Trades CSV: `reports/backtest_trades_15m_kronos_50.csv`
- Equity CSV: `reports/backtest_equity_15m_kronos_50.csv`
- Summary JSON: `reports/backtest_summary_15m_kronos_50.json`