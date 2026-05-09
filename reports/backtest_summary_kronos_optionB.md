# Backtest summary

- Model: `kronos` (variant=kronos-small, samples=2)
- Aligned windows used: 2250 (only_closed=True)
- Trades: **2248**
- Win rate: **0.4746** (NaN if 0 trades)
- Total PnL: **$1150.7824**
- Avg PnL / trade: $0.5119
- Sharpe-like (mean/std): 0.0391
- Max drawdown: $-167.7410 (-14.99%)
- Ending equity: $2150.7824 (start $1000.00)
- Exit reasons: EDGE_GONE:1789, TIMESTOP:313, RESOLVE:146

## Strategy parameters

- min_edge: 0.05
- no_trade_zone: 0.02
- slippage_bps: 100
- fees_bps: 0
- TP / SL token move: 0.08 / 0.2
- time_stop_seconds: 720
- decision_interval_seconds: 60
- max_trades_per_window: 1

## Outputs

- Trades CSV: `reports/backtest_trades_kronos_optionB.csv`
- Equity CSV: `reports/backtest_equity_kronos_optionB.csv`
- Summary JSON: `reports/backtest_summary_kronos_optionB.json`