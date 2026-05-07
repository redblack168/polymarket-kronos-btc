# Backtest summary

- Model: `kronos` (variant=kronos-small, samples=2)
- Aligned windows used: 2250 (only_closed=True)
- Trades: **2249**
- Win rate: **0.5558** (NaN if 0 trades)
- Total PnL: **$1260.4002**
- Avg PnL / trade: $0.5604
- Sharpe-like (mean/std): 0.0436
- Max drawdown: $-118.9197 (-10.74%)
- Ending equity: $2260.4002 (start $1000.00)
- Exit reasons: TP:923, EDGE_GONE:906, SL:391, TIMESTOP:28, RESOLVE:1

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

- Trades CSV: `reports/backtest_trades_15m_kronos_strat2k.csv`
- Equity CSV: `reports/backtest_equity_15m_kronos_strat2k.csv`
- Summary JSON: `reports/backtest_summary_15m_kronos_strat2k.json`