"""Backtest engine for Polymarket BTC Up/Down 5m strategy.

Implements the trade-lifecycle FSM described in CLAUDE.md (Trade lifecycle):

    SCANNING -> ENTER -> HOLDING -> CLOSE_{TP,SL,EDGE_GONE,TIMESTOP,RESOLVE}

Per 5m window, the engine walks intra-window decision ticks (default 60s) and
asks the model for P(up). When |p_up - market_up_price| > min_edge and we are
not in the no-trade zone around 0.5, it ENTERs. Once in a position, every
subsequent tick checks TP / SL / time-stop / edge-collapse exits. At
window_end the position closes at the resolution price (which equals the
binary outcome 1.0 or 0.0 if we were holding the winning side, else 0.0/1.0).

Inputs:
  - aligned: data/processed/btc5m_polymarket_aligned.parquet
  - 1m candles: data/raw/binance/btcusdt_1m/*.parquet  (decision-tick price)
  - token history: data/raw/polymarket/btc5m_token_history/<slug>.parquet
                   (intra-window token price; if missing, fall back to a linear
                    interpolation between open and resolution)
  - model: anything implementing predict(candles_1m, ...) -> KronosForecast
           (or a lightweight Bernoulli-style baseline for engine tests)

Outputs:
  - list[Trade]
  - equity curve dataframe
  - metrics dict

Costs:
  - slippage_bps applied to entry and exit (separately)
  - polymarket_taker_bps applied per fill (default 0; placeholder)
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

import pandas as pd

from src.utils.config import BacktestIntraWindowCfg
from src.utils.logging import get_logger

LOG = get_logger("backtest.engine")


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------


class ModelPredictor(Protocol):
    def p_up(self, candles_1m: pd.DataFrame, *, anchor_ts: pd.Timestamp) -> float:
        ...


@dataclass
class Trade:
    slug: str
    side: str                       # "UP" or "DOWN"
    entry_ts: datetime
    entry_token_price: float
    entry_p_up_model: float
    entry_p_up_market: float
    exit_ts: datetime | None = None
    exit_token_price: float | None = None
    exit_reason: str | None = None  # TP / SL / TIMESTOP / EDGE_GONE / RESOLVE
    size_usd: float = 0.0           # USD nominal at entry
    pnl_usd: float = 0.0
    holding_seconds: int = 0
    btc_start_close: float = 0.0
    btc_at_exit: float = 0.0


@dataclass
class WindowResult:
    slug: str
    window_start: datetime
    window_end: datetime
    decisions: int = 0
    entered: int = 0
    trades: list[Trade] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _load_1m(parquet_dir: Path) -> pd.DataFrame:
    files = sorted(parquet_dir.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"no 1m parquet under {parquet_dir}")
    df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    return df.sort_values("timestamp").reset_index(drop=True)


def _norm_cdf(x: float) -> float:
    """Standard-normal CDF without scipy."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


# Default 1m return std for BTC, used by the BTC-derived fallback. Calibrated from
# our 7-day EDA: σ(1m return) ≈ 4.65 bps. See reports/baseline_eda.md.
DEFAULT_SIGMA_1M_BPS = 4.65


def _btc_implied_up_price(
    *,
    btc_now: float,
    btc_start: float,
    seconds_remaining: float,
    sigma_1m_bps: float,
) -> float:
    """Black-Scholes-style P(BTC ends above start | path so far).

    Treats the remaining-window drift as N(0, σ_remaining). With σ scaled by sqrt(t),
    P(end > start) = Φ(drift_so_far / σ_remaining). This is a *proxy* for the real
    Polymarket Up token price when CLOB history is missing.
    """
    if btc_start <= 0 or seconds_remaining <= 0:
        return 1.0 if btc_now > btc_start else (0.0 if btc_now < btc_start else 0.5)
    drift_so_far_bps = (btc_now / btc_start - 1.0) * 1e4
    minutes_remaining = max(seconds_remaining / 60.0, 1e-3)
    sigma_remaining_bps = sigma_1m_bps * math.sqrt(minutes_remaining)
    if sigma_remaining_bps <= 0:
        return 1.0 if drift_so_far_bps > 0 else (0.0 if drift_so_far_bps < 0 else 0.5)
    return max(0.01, min(0.99, _norm_cdf(drift_so_far_bps / sigma_remaining_bps)))


def _interpolated_token_price(
    history: pd.DataFrame | None,
    *,
    anchor_ts: pd.Timestamp,
    fallback_open: float,
    fallback_close: float,
    window_start: datetime,
    window_end: datetime,
    btc_now: float,
    btc_start: float,
    sigma_1m_bps: float = DEFAULT_SIGMA_1M_BPS,
) -> float:
    """Token Up price at `anchor_ts`. Real CLOB history if present, else a
    Black-Scholes-style proxy from BTC drift so far.

    The proxy isn't perfect — Polymarket's actual Up price may diverge from
    a Brownian-motion implied probability due to liquidity, sentiment, market-
    maker quoting. With real CLOB price history (--token-history), the engine
    uses the recorded series instead.
    """
    if history is not None and not history.empty and "up_price" in history.columns:
        sub = history[history["timestamp"] <= anchor_ts]
        if not sub.empty:
            v = sub["up_price"].iloc[-1]
            if pd.notna(v):
                return float(v)
    seconds_remaining = (window_end - anchor_ts.to_pydatetime()).total_seconds()
    return _btc_implied_up_price(
        btc_now=btc_now,
        btc_start=btc_start,
        seconds_remaining=seconds_remaining,
        sigma_1m_bps=sigma_1m_bps,
    )


# ---------------------------------------------------------------------------
# Trade-lifecycle FSM (per window)
# ---------------------------------------------------------------------------


@dataclass
class _Position:
    side: str                       # UP or DOWN
    entry_ts: datetime
    entry_token_price: float        # price of the token we BOUGHT (Up or Down)
    entry_p_up_model: float
    entry_p_up_market: float
    btc_at_entry: float
    size_usd: float


def _token_price_for_side(side: str, up_price: float) -> float:
    return up_price if side == "UP" else 1.0 - up_price


def _bps(x: float) -> float:
    return x / 1e4


def simulate_window(
    *,
    aligned_row: pd.Series,
    candles_1m: pd.DataFrame,
    token_history: pd.DataFrame | None,
    model: ModelPredictor,
    intra: BacktestIntraWindowCfg,
    min_edge: float,
    no_trade_zone: float,
    slippage_bps: int,
    fees_bps: int,
    size_usd: float,
) -> WindowResult:
    """Walk a single 5m window with the trade-lifecycle FSM."""
    slug = str(aligned_row["slug"])
    ws = pd.Timestamp(aligned_row["window_start"]).tz_convert("UTC").to_pydatetime()
    we = pd.Timestamp(aligned_row["window_end"]).tz_convert("UTC").to_pydatetime()
    btc_start = float(aligned_row["start_close"])
    btc_end = float(aligned_row["end_close"])
    market_up_open = float(aligned_row.get("market_up_price_open") or 0.5) or 0.5
    market_up_close = float(aligned_row.get("market_up_price_close") or 0.5) or 0.5

    res = WindowResult(slug=slug, window_start=ws, window_end=we)
    pos: _Position | None = None
    closed_via_resolution = False
    trades_this_window = 0

    decision_step = timedelta(seconds=intra.decision_interval_seconds)
    cursor = ws
    while cursor < we:
        # Build context: 1m candles up to and including the bar at `cursor`.
        ctx = candles_1m[candles_1m["timestamp"] <= pd.Timestamp(cursor)]
        if len(ctx) < 32:
            cursor += decision_step
            continue
        res.decisions += 1

        # Token Up price at this tick
        btc_now = float(ctx["close"].iloc[-1])
        up_price = _interpolated_token_price(
            token_history,
            anchor_ts=pd.Timestamp(cursor),
            fallback_open=market_up_open,
            fallback_close=market_up_close,
            window_start=ws,
            window_end=we,
            btc_now=btc_now,
            btc_start=btc_start,
        )

        try:
            p_up_model = float(model.p_up(ctx, anchor_ts=pd.Timestamp(cursor)))
        except Exception as exc:  # noqa: BLE001
            LOG.warning("model.p_up failed", extra={"slug": slug, "ts": str(cursor), "err": repr(exc)})
            cursor += decision_step
            continue

        # If holding, check exits FIRST.
        if pos is not None:
            holding_secs = int((cursor - pos.entry_ts).total_seconds())
            cur_token_price = _token_price_for_side(pos.side, up_price)
            entry_token_price = pos.entry_token_price
            move = cur_token_price - entry_token_price  # favourable if positive

            tp_threshold = intra.tp_token_move
            sl_threshold = intra.sl_token_move
            edge_now = abs(p_up_model - 0.5)

            should_exit = False
            reason = ""
            if holding_secs >= intra.min_hold_seconds:
                if tp_threshold is not None and move >= tp_threshold:
                    should_exit, reason = True, "TP"
                elif sl_threshold is not None and move <= -sl_threshold:
                    should_exit, reason = True, "SL"
                elif edge_now < intra.edge_collapse_threshold:
                    should_exit, reason = True, "EDGE_GONE"
                elif holding_secs >= intra.time_stop_seconds and move <= 0:
                    should_exit, reason = True, "TIMESTOP"

            if should_exit:
                exit_token = cur_token_price * (1.0 - _bps(slippage_bps + fees_bps))
                pnl = (exit_token - pos.entry_token_price) * (pos.size_usd / pos.entry_token_price)
                res.trades.append(Trade(
                    slug=slug,
                    side=pos.side,
                    entry_ts=pos.entry_ts,
                    entry_token_price=pos.entry_token_price,
                    entry_p_up_model=pos.entry_p_up_model,
                    entry_p_up_market=pos.entry_p_up_market,
                    exit_ts=cursor,
                    exit_token_price=exit_token,
                    exit_reason=reason,
                    size_usd=pos.size_usd,
                    pnl_usd=pnl,
                    holding_seconds=holding_secs,
                    btc_start_close=pos.btc_at_entry,
                    btc_at_exit=float(ctx["close"].iloc[-1]),
                ))
                pos = None
                if intra.re_entry_blocked:
                    break  # skip rest of window
            cursor += decision_step
            continue

        # Not holding: consider entry.
        if trades_this_window >= intra.max_trades_per_window:
            cursor += decision_step
            continue
        edge = abs(p_up_model - up_price)
        in_no_trade = abs(p_up_model - 0.5) < no_trade_zone
        if edge >= min_edge and not in_no_trade:
            side = "UP" if p_up_model > up_price else "DOWN"
            entry_token_price = _token_price_for_side(side, up_price)
            entry_token_price *= 1.0 + _bps(slippage_bps + fees_bps)  # taker pays up
            if entry_token_price <= 0 or entry_token_price >= 1:
                cursor += decision_step
                continue
            pos = _Position(
                side=side,
                entry_ts=cursor,
                entry_token_price=entry_token_price,
                entry_p_up_model=p_up_model,
                entry_p_up_market=up_price,
                btc_at_entry=float(ctx["close"].iloc[-1]),
                size_usd=size_usd,
            )
            res.entered += 1
            trades_this_window += 1
        cursor += decision_step

    # Window-end: close any open position at resolution price.
    if pos is not None:
        if pos.side == "UP":
            resolved_token_price = 1.0 if btc_end > btc_start else 0.0
        else:
            resolved_token_price = 1.0 if btc_end <= btc_start else 0.0
        # No fee/slippage on resolution payout (Polymarket settles internally).
        pnl = (resolved_token_price - pos.entry_token_price) * (pos.size_usd / pos.entry_token_price)
        res.trades.append(Trade(
            slug=slug,
            side=pos.side,
            entry_ts=pos.entry_ts,
            entry_token_price=pos.entry_token_price,
            entry_p_up_model=pos.entry_p_up_model,
            entry_p_up_market=pos.entry_p_up_market,
            exit_ts=we,
            exit_token_price=resolved_token_price,
            exit_reason="RESOLVE",
            size_usd=pos.size_usd,
            pnl_usd=pnl,
            holding_seconds=int((we - pos.entry_ts).total_seconds()),
            btc_start_close=pos.btc_at_entry,
            btc_at_exit=btc_end,
        ))
        closed_via_resolution = True
        del closed_via_resolution  # silence vulture; semantic flag for clarity

    return res


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------


@dataclass
class BacktestResult:
    trades: pd.DataFrame
    equity: pd.DataFrame
    summary: dict[str, object]


def run_backtest(
    *,
    aligned: pd.DataFrame,
    candles_1m_dir: Path,
    token_history_dir: Path | None,
    model: ModelPredictor,
    intra: BacktestIntraWindowCfg,
    min_edge: float = 0.05,
    no_trade_zone: float = 0.02,
    slippage_bps: int = 5,
    fees_bps: int = 0,
    size_usd: float = 10.0,
    start_balance: float = 1000.0,
    only_closed: bool = True,
) -> BacktestResult:
    """Run the backtest over an aligned window list, returning trades + equity."""
    if only_closed:
        aligned = aligned[aligned["closed"]].copy()
    aligned = aligned.sort_values("window_start").reset_index(drop=True)
    LOG.info("backtest start", extra={"windows": int(len(aligned)), "size_usd": size_usd})

    candles_1m = _load_1m(candles_1m_dir)

    all_trades: list[Trade] = []
    iterated = entered = 0
    for _, row in aligned.iterrows():
        slug = str(row["slug"])
        token_hist = None
        if token_history_dir is not None:
            p = token_history_dir / f"{slug}.parquet"
            if p.exists():
                token_hist = pd.read_parquet(p)
        wr = simulate_window(
            aligned_row=row,
            candles_1m=candles_1m,
            token_history=token_hist,
            model=model,
            intra=intra,
            min_edge=min_edge,
            no_trade_zone=no_trade_zone,
            slippage_bps=slippage_bps,
            fees_bps=fees_bps,
            size_usd=size_usd,
        )
        all_trades.extend(wr.trades)
        iterated += 1
        entered += wr.entered

    trades_df = _trades_to_df(all_trades)
    equity_df, summary = _build_equity_and_summary(
        trades_df, start_balance=start_balance, n_windows=iterated
    )
    LOG.info(
        "backtest done",
        extra={
            "windows": iterated, "entered": entered, "trades": len(trades_df),
            "pnl_usd": summary.get("total_pnl_usd"),
            "win_rate": summary.get("win_rate"),
        },
    )
    return BacktestResult(trades=trades_df, equity=equity_df, summary=summary)


def _trades_to_df(trades: Iterable[Trade]) -> pd.DataFrame:
    return pd.DataFrame([
        {
            "slug": t.slug,
            "side": t.side,
            "entry_ts": t.entry_ts,
            "entry_token_price": t.entry_token_price,
            "entry_p_up_model": t.entry_p_up_model,
            "entry_p_up_market": t.entry_p_up_market,
            "exit_ts": t.exit_ts,
            "exit_token_price": t.exit_token_price,
            "exit_reason": t.exit_reason,
            "size_usd": t.size_usd,
            "pnl_usd": t.pnl_usd,
            "holding_seconds": t.holding_seconds,
            "btc_start_close": t.btc_start_close,
            "btc_at_exit": t.btc_at_exit,
        }
        for t in trades
    ])


def _build_equity_and_summary(
    trades: pd.DataFrame, *, start_balance: float, n_windows: int
) -> tuple[pd.DataFrame, dict[str, object]]:
    if trades.empty:
        equity = pd.DataFrame({"ts": [datetime.now(timezone.utc)], "equity_usd": [start_balance]})
        return equity, {
            "n_windows": int(n_windows),
            "n_trades": 0,
            "win_rate": float("nan"),
            "avg_pnl_usd": 0.0,
            "total_pnl_usd": 0.0,
            "ending_equity_usd": float(start_balance),
            "max_drawdown_usd": 0.0,
            "max_drawdown_pct": 0.0,
            "sharpe_like": float("nan"),
            "exit_reason_breakdown": "",
        }
    trades = trades.sort_values("exit_ts").reset_index(drop=True)
    cumulative = trades["pnl_usd"].cumsum() + start_balance
    equity = pd.DataFrame({"ts": trades["exit_ts"], "equity_usd": cumulative})

    # PnL stats
    win_rate = float((trades["pnl_usd"] > 0).mean())
    total_pnl = float(trades["pnl_usd"].sum())
    avg = float(trades["pnl_usd"].mean())
    std = float(trades["pnl_usd"].std(ddof=0)) if len(trades) > 1 else float("nan")
    sharpe_like = float(avg / std) if std and std == std else float("nan")  # noqa: PLR0124

    # Drawdown on equity
    running_max = equity["equity_usd"].cummax()
    drawdown = equity["equity_usd"] - running_max
    max_dd_usd = float(drawdown.min())
    max_dd_pct = float((drawdown / running_max).min()) if (running_max > 0).all() else float("nan")

    breakdown = trades["exit_reason"].value_counts(dropna=False).to_dict()
    breakdown_str = ", ".join(f"{k}:{v}" for k, v in breakdown.items())

    summary = {
        "n_windows": int(n_windows),
        "n_trades": int(len(trades)),
        "win_rate": win_rate,
        "avg_pnl_usd": avg,
        "total_pnl_usd": total_pnl,
        "ending_equity_usd": float(equity["equity_usd"].iloc[-1]),
        "max_drawdown_usd": max_dd_usd,
        "max_drawdown_pct": max_dd_pct,
        "sharpe_like": sharpe_like,
        "exit_reason_breakdown": breakdown_str,
    }
    return equity, summary
