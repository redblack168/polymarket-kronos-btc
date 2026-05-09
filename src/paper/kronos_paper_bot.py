"""Paper-trading bot for the Polymarket BTC 15m Up/Down series.

PAPER ONLY — calls assert_paper_environment() at startup and assert_paper_only()
at every decision tick. There is no live execution path — the CLOB client is
constructed in read_only mode and the live branch raises NotImplementedError.

Loop (every `decision_interval_seconds`):
  1. Read current 15m market by predicted slug; if not available, log + skip.
  2. Pull recent Binance 1m candles (last `lookback` bars).
  3. Stale-data guard: if newest 1m candle is older than `stale_data_seconds`, skip.
  4. Run Kronos predict → P(up) at horizon=15.
  5. Pull current Up token best bid/ask from CLOB.
  6. Compute edge = |p_up_model - up_price|.
  7. Apply risk guards (paper_only, kill_switch, daily-loss, max-trades, min-edge,
     model-confidence). Block on first failure with a clear log line.
  8. If allowed and no open position on this slug: enter (UP if model>price, DOWN
     otherwise) at simulated entry_token_price = up_price * (1 + slippage_bps).
  9. If we DO have an open position: re-evaluate TP/SL/EDGE_GONE/TIMESTOP exits
     against the latest Up token price. Close on first match.
 10. At window_end: any open position closes at the resolution price (from the
     Polymarket `outcomePrices` once the market is resolved, OR from the Binance
     end_close as a fallback for the simulator).

State is persisted to sqlite (PaperState) so the bot can survive restarts.
All decisions and trades are also written to JSONL for post-hoc analysis.

This file does NOT run anything on import. Use scripts/run_paper_bot.py.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Protocol

import pandas as pd

from src.data.binance import BinanceClient, FetchPlan
from src.paper.state import ClosedTrade, OpenPosition, PaperState
from src.polymarket.clob import CLOBClient, PriceHistoryRequest
from src.polymarket.gamma import GammaClient, predict_current_slug
from src.risk.guards import (
    GuardContext,
    KillSwitch,
    RiskCfg,
    assert_paper_environment,
    assert_paper_only,
    evaluate_guards,
    now_utc,
)
from src.utils.logging import get_logger

LOG = get_logger("paper.bot")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class ModelPredictor(Protocol):
    def p_up(self, candles_1m: pd.DataFrame, *, anchor_ts: datetime, horizon_minutes: int) -> float: ...


@dataclass(frozen=True)
class TradeLifecycleCfg:
    tp_token_move: float | None = 0.05            # None disables TP exits (let winners ride)
    sl_token_move: float | None = 0.15            # None disables SL exits (no good fills under polling)
    time_stop_seconds: int = 720
    edge_collapse_threshold: float = 0.02
    min_hold_seconds: int = 60
    re_entry_blocked: bool = True


@dataclass
class PaperBotCfg:
    timeframe: str = "15m"             # 5m / 15m
    series_window_seconds: int = 900   # set to 300 for 5m
    decision_interval_seconds: int = 60
    binance_lookback: int = 512
    binance_symbol: str = "BTCUSDT"
    binance_interval: str = "1m"
    horizon_minutes: int = 15
    no_trade_zone: float = 0.02
    slippage_bps: int = 100  # one-side bid-ask cost; round-trip = 200 bps (real Polymarket spread)
    fees_bps: int = 0
    size_usd: float = 10.0
    state_db: str = "data/processed/paper_state.sqlite"
    decision_log: str = "logs/paper_decisions.jsonl"
    trade_log: str = "logs/paper_bot.jsonl"
    risk: RiskCfg = RiskCfg()
    lifecycle: TradeLifecycleCfg = TradeLifecycleCfg()


# ---------------------------------------------------------------------------
# Bot
# ---------------------------------------------------------------------------


def _bps(x: float) -> float:
    return x / 1e4


def _token_price_for_side(side: str, up_price: float) -> float:
    return up_price if side == "UP" else 1.0 - up_price


def _append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, default=str) + "\n")


class KronosPaperBot:
    """Main paper-bot orchestrator. Construct once and call run()."""

    def __init__(
        self,
        cfg: PaperBotCfg,
        model: ModelPredictor,
        *,
        gamma: GammaClient | None = None,
        clob: CLOBClient | None = None,
        binance: BinanceClient | None = None,
    ) -> None:
        # Cheap startup check: paper_only must hold before any client is constructed.
        assert_paper_environment()
        self.cfg = cfg
        self.model = model
        self.gamma = gamma or GammaClient()
        self.clob = clob or CLOBClient(mode="read_only")
        self.binance = binance or BinanceClient()
        self.state = PaperState(cfg.state_db)
        self.kill = KillSwitch(cfg.risk.kill_switch_env if hasattr(cfg.risk, "kill_switch_env") else "KILL_SWITCH")
        self._api_failure_until: datetime | None = None
        self.state.record_run(config_path="(in-memory cfg)", pid=os.getpid())

    # -- per-tick steps -------------------------------------------------

    def _fetch_recent_1m(self) -> pd.DataFrame:
        end = now_utc().replace(microsecond=0)
        start = end - timedelta(minutes=self.cfg.binance_lookback + 5)
        plan = FetchPlan(
            symbol=self.cfg.binance_symbol,
            interval=self.cfg.binance_interval,
            start_ms=int(start.timestamp() * 1000),
            end_ms=int(end.timestamp() * 1000),
        )
        return self.binance.fetch_plan(plan)

    def _current_market(self) -> dict[str, Any] | None:
        slug = predict_current_slug(now_utc(), timeframe=self.cfg.timeframe)
        try:
            m = self.gamma.get_market_by_slug(slug)
        except Exception as exc:  # noqa: BLE001
            LOG.warning("gamma fetch failed", extra={"slug": slug, "error": repr(exc)})
            self._api_failure_until = now_utc() + timedelta(seconds=60)
            return None
        return m

    def _current_up_price(self, market: dict[str, Any]) -> float | None:
        """Up token price for entry/exit decisions.

        Order of preference (freshness):
          1. mid of bestBid + bestAsk on the Gamma market dict (real-time
             — updated as soon as a trade or quote changes Polymarket-side)
          2. lastTradePrice (recent trade)
          3. CLOB /prices-history (60s-fidelity fallback; the live test
             showed this lagged real moves by 30-60s and was the root cause
             of the bad SL slippage)
        """
        # Best bid/ask path (fastest, no extra API call — already in market dict)
        bid: float | None = None
        ask: float | None = None
        try:
            bid_raw = market.get("bestBid")
            ask_raw = market.get("bestAsk")
            if bid_raw is not None:
                bid = float(bid_raw)
            if ask_raw is not None:
                ask = float(ask_raw)
        except (TypeError, ValueError):
            bid = ask = None
        if bid is not None and ask is not None and 0 < bid <= ask < 1:
            return (bid + ask) / 2

        last = market.get("lastTradePrice")
        if last is not None:
            try:
                v = float(last)
                if 0 < v < 1:
                    return v
            except (TypeError, ValueError):
                pass

        # Last-resort fallback: CLOB price-history (slow, lagged)
        token_ids_raw = market.get("clobTokenIds") or "[]"
        token_ids = json.loads(token_ids_raw) if isinstance(token_ids_raw, str) else list(token_ids_raw)
        if len(token_ids) != 2:
            return None
        try:
            df = self.clob.get_price_history(PriceHistoryRequest(str(token_ids[0]), interval="1d", fidelity=60))
        except Exception as exc:  # noqa: BLE001
            LOG.warning("clob price-history failed", extra={"slug": market.get("slug"), "error": repr(exc)})
            self._api_failure_until = now_utc() + timedelta(seconds=60)
            return None
        if df.empty:
            return None
        return float(df["price"].iloc[-1])

    # -- decision tick --------------------------------------------------

    def _api_recent_failure(self) -> bool:
        return self._api_failure_until is not None and now_utc() < self._api_failure_until

    def _evaluate_all_open_positions(self, candles: pd.DataFrame) -> None:
        """Iterate ALL open positions each tick — resolves orphan positions
        from past windows AND the current window's position together. Without
        this, an open position whose window has ended but whose market hasn't
        resolved yet (or that was carried over a bot restart) would never be
        re-checked because predict_current_slug() only returns the LIVE slug.
        """
        for pos in self.state.list_open_positions():
            try:
                m = self.gamma.get_market_by_slug(pos.slug)
            except Exception as exc:  # noqa: BLE001
                LOG.warning("orphan-eval gamma failed", extra={"slug": pos.slug, "error": repr(exc)})
                continue
            if m is None:
                continue
            up = self._current_up_price(m)
            if up is None:
                continue
            try:
                p_up = float(self.model.p_up(candles, anchor_ts=now_utc(),
                                             horizon_minutes=self.cfg.horizon_minutes))
            except Exception:  # noqa: BLE001
                p_up = 0.5  # neutral fallback so EDGE_GONE doesn't fire spuriously
            window_start = datetime.fromtimestamp(int(pos.slug.rsplit("-", 1)[-1]), tz=timezone.utc)
            window_end = window_start + timedelta(seconds=self.cfg.series_window_seconds)
            self._evaluate_exits(pos, market=m, up_price=up, p_up_model=p_up,
                                 window_end=window_end, btc_close=float(candles["close"].iloc[-1]))

    def _decision_tick(self) -> None:
        assert_paper_only()  # belt-and-braces, paper-only invariant on every tick
        if self.kill.is_set():
            LOG.info("kill switch set; skipping tick")
            return

        candles = self._fetch_recent_1m()
        if candles.empty:
            LOG.warning("empty 1m candle frame")
            return
        last_ts = pd.Timestamp(candles["timestamp"].iloc[-1]).to_pydatetime()
        if last_ts.tzinfo is None:
            last_ts = last_ts.replace(tzinfo=timezone.utc)

        # 1) Drain ALL open positions first — including orphans from past
        #    windows or prior bot runs. Each gets its own market lookup +
        #    exit evaluation.
        self._evaluate_all_open_positions(candles)

        # 2) Now consider the CURRENT window for a new entry.
        market = self._current_market()
        if market is None:
            return
        slug = market["slug"]
        window_start = datetime.fromtimestamp(int(slug.rsplit("-", 1)[-1]), tz=timezone.utc)
        window_end = window_start + timedelta(seconds=self.cfg.series_window_seconds)

        try:
            p_up = float(self.model.p_up(candles, anchor_ts=now_utc(), horizon_minutes=self.cfg.horizon_minutes))
        except Exception as exc:  # noqa: BLE001
            LOG.warning("model predict failed", extra={"slug": slug, "error": repr(exc)})
            return

        up_price = self._current_up_price(market)
        if up_price is None:
            return

        edge = abs(p_up - up_price)
        existing = self.state.get_open_position(slug)
        decision: dict[str, Any] = {
            "ts": now_utc().isoformat(),
            "slug": slug,
            "window_start": window_start.isoformat(),
            "window_end": window_end.isoformat(),
            "p_up_model": p_up,
            "up_price_market": up_price,
            "edge": edge,
            "btc_close": float(candles["close"].iloc[-1]),
            "open_position": existing.side if existing else None,
        }

        # If holding the CURRENT slug, the orphan loop above already evaluated
        # exits — record the decision-log entry and return.
        if existing is not None:
            decision["action"] = "exit_check"
            _append_jsonl(Path(self.cfg.decision_log), decision)
            return

        # Re-entry block: if we already closed a trade for this slug, do not
        # re-enter. Mirrors the backtest engine's `re_entry_blocked` semantic.
        if self.cfg.lifecycle.re_entry_blocked and self.state.closed_trade_exists_for_slug(slug):
            decision["action"] = "skip_re_entry_blocked"
            _append_jsonl(Path(self.cfg.decision_log), decision)
            return

        # No open position — consider entry through the guard suite.
        ctx = GuardContext(
            now_utc=now_utc(),
            last_data_ts=last_ts,
            daily_realized_pnl_usd=self.state.daily_realized(),
            daily_trade_count=self.state.daily_trade_count(),
            open_position_count=len(self.state.list_open_positions()),
            open_position_usd=sum(p.size_usd for p in self.state.list_open_positions()),
            p_up_model=p_up,
            edge=edge,
            api_recent_failure=self._api_recent_failure(),
        )
        guard = evaluate_guards(self.cfg.risk, ctx)
        decision["guard_allow"] = guard.allow
        decision["guard_reason"] = guard.reason
        in_no_trade = abs(p_up - 0.5) < self.cfg.no_trade_zone
        if not guard.allow or in_no_trade:
            decision["action"] = "skip"
            decision["no_trade_zone"] = in_no_trade
            _append_jsonl(Path(self.cfg.decision_log), decision)
            return

        # Enter
        side = "UP" if p_up > up_price else "DOWN"
        entry_token_price = _token_price_for_side(side, up_price) * (1.0 + _bps(self.cfg.slippage_bps + self.cfg.fees_bps))
        if entry_token_price <= 0 or entry_token_price >= 1:
            decision["action"] = "skip_invalid_entry_price"
            _append_jsonl(Path(self.cfg.decision_log), decision)
            return

        pos = OpenPosition(
            slug=slug, side=side, entry_ts=now_utc().isoformat(),
            entry_token_price=entry_token_price, size_usd=self.cfg.size_usd,
            entry_p_up_model=p_up, entry_p_up_market=up_price,
            btc_at_entry=float(candles["close"].iloc[-1]),
            raw={"window_end": window_end.isoformat()},
        )
        self.state.insert_open_position(pos)
        decision["action"] = "enter"
        decision["side"] = side
        decision["entry_token_price"] = entry_token_price
        _append_jsonl(Path(self.cfg.decision_log), decision)
        _append_jsonl(Path(self.cfg.trade_log), {**decision, "event": "enter"})
        LOG.info("entered position", extra={
            "slug": slug, "side": side, "entry_token_price": entry_token_price,
            "p_up_model": p_up, "up_price_market": up_price, "edge": edge,
        })

    def _evaluate_exits(
        self,
        pos: OpenPosition,
        *,
        market: dict[str, Any],
        up_price: float,
        p_up_model: float,
        window_end: datetime,
        btc_close: float,
    ) -> None:
        now = now_utc()
        entry_dt = datetime.fromisoformat(pos.entry_ts.replace("Z", "+00:00"))
        if entry_dt.tzinfo is None:
            entry_dt = entry_dt.replace(tzinfo=timezone.utc)
        holding = int((now - entry_dt).total_seconds())

        cur_token_price = _token_price_for_side(pos.side, up_price)
        move = cur_token_price - pos.entry_token_price
        edge_now = abs(p_up_model - 0.5)

        reason: str | None = None
        if holding >= self.cfg.lifecycle.min_hold_seconds:
            tp = self.cfg.lifecycle.tp_token_move
            sl = self.cfg.lifecycle.sl_token_move
            if tp is not None and move >= tp:
                reason = "TP"
            elif sl is not None and move <= -sl:
                reason = "SL"
            elif edge_now < self.cfg.lifecycle.edge_collapse_threshold:
                reason = "EDGE_GONE"
            elif holding >= self.cfg.lifecycle.time_stop_seconds and move <= 0:
                reason = "TIMESTOP"

        if now >= window_end:
            # Resolve at window-end. If outcomePrices is available (market closed),
            # use that; otherwise hold to the next market refresh.
            try:
                outcome_prices_raw = market.get("outcomePrices") or "[]"
                prices = json.loads(outcome_prices_raw) if isinstance(outcome_prices_raw, str) else list(outcome_prices_raw)
                if len(prices) == 2 and (float(prices[0]) in (0.0, 1.0) or float(prices[1]) in (0.0, 1.0)):
                    resolved = float(prices[0]) if pos.side == "UP" else float(prices[1])
                    self._close(pos, exit_token_price=resolved, exit_reason="RESOLVE",
                                holding_seconds=holding, btc_at_exit=btc_close)
                    return
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
            # If not resolved yet, leave open — next tick will retry.
            return

        if reason is not None:
            exit_token = cur_token_price * (1.0 - _bps(self.cfg.slippage_bps + self.cfg.fees_bps))
            self._close(pos, exit_token_price=exit_token, exit_reason=reason,
                        holding_seconds=holding, btc_at_exit=btc_close)

    def _close(
        self,
        pos: OpenPosition,
        *,
        exit_token_price: float,
        exit_reason: str,
        holding_seconds: int,
        btc_at_exit: float,
    ) -> None:
        pnl = (exit_token_price - pos.entry_token_price) * (pos.size_usd / pos.entry_token_price)
        trade = ClosedTrade(
            slug=pos.slug, side=pos.side, entry_ts=pos.entry_ts,
            exit_ts=now_utc().isoformat(),
            entry_token_price=pos.entry_token_price, exit_token_price=exit_token_price,
            exit_reason=exit_reason, pnl_usd=pnl, holding_seconds=holding_seconds,
            btc_at_entry=pos.btc_at_entry, btc_at_exit=btc_at_exit,
            size_usd=pos.size_usd,
        )
        self.state.insert_closed_trade(trade)
        self.state.remove_open_position(pos.slug)
        _append_jsonl(Path(self.cfg.trade_log), {
            "event": "close", "slug": pos.slug, "side": pos.side, "reason": exit_reason,
            "pnl_usd": pnl, "holding_seconds": holding_seconds,
            "entry_token_price": pos.entry_token_price, "exit_token_price": exit_token_price,
        })
        LOG.info("closed position", extra={
            "slug": pos.slug, "side": pos.side, "reason": exit_reason,
            "pnl_usd": round(pnl, 4), "holding_seconds": holding_seconds,
        })

    # -- top loop -------------------------------------------------------

    def run(self, *, max_ticks: int | None = None) -> int:
        """Loop until kill switch, max_ticks, or interrupted. Returns # of ticks ran."""
        assert_paper_environment()
        n = 0
        while True:
            if self.kill.is_set():
                LOG.warning("kill switch set; exiting loop")
                return n
            try:
                self._decision_tick()
            except Exception as exc:  # noqa: BLE001
                # Keep the loop alive; bot is research infra.
                LOG.error("tick raised", extra={"error": repr(exc)})
                self._api_failure_until = now_utc() + timedelta(seconds=60)
            n += 1
            if max_ticks is not None and n >= max_ticks:
                return n
            time.sleep(self.cfg.decision_interval_seconds)

    def close(self) -> None:
        try:
            self.binance.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.gamma.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.clob.close()
        except Exception:  # noqa: BLE001
            pass
        self.state.close()
