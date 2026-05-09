# Backtest summary

- Model: `mean-rev`
- Aligned windows used: 2250 (only_closed=True)
- Trades: **2250**
- Win rate: **0.4044** (NaN if 0 trades)
- Total PnL: **$1576.9836**
- Avg PnL / trade: $0.7009
- Sharpe-like (mean/std): 0.0293
- Max drawdown: $-638.4348 (-64.21%)
- Ending equity: $2576.9836 (start $1000.00)
- Exit reasons: RESOLVE:2250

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

- Trades CSV: `reports/backtest_trades_15m_meanrev_h2r_pure.csv`
- Equity CSV: `reports/backtest_equity_15m_meanrev_h2r_pure.csv`
- Summary JSON: `reports/backtest_summary_15m_meanrev_h2r_pure.json`