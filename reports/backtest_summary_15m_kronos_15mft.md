# Backtest summary

- Model: `kronos` (variant=kronos-small, samples=4)
- Aligned windows used: 200 (only_closed=True)
- Trades: **200**
- Win rate: **0.5350** (NaN if 0 trades)
- Total PnL: **$17.2093**
- Avg PnL / trade: $0.0860
- Sharpe-like (mean/std): 0.0303
- Max drawdown: $-34.2154 (-3.33%)
- Ending equity: $1017.2093 (start $1000.00)
- Exit reasons: EDGE_GONE:90, TP:72, SL:29, TIMESTOP:8, RESOLVE:1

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

- Trades CSV: `reports/backtest_trades_15m_kronos_15mft.csv`
- Equity CSV: `reports/backtest_equity_15m_kronos_15mft.csv`
- Summary JSON: `reports/backtest_summary_15m_kronos_15mft.json`