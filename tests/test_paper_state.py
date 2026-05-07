"""Smoke tests for the paper bot's state + guards."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.paper.state import ClosedTrade, OpenPosition, PaperState
from src.risk.guards import GuardContext, RiskCfg, evaluate_guards


def test_paper_state_open_position_roundtrip(tmp_path: Path) -> None:
    db = PaperState(tmp_path / "state.sqlite")
    pos = OpenPosition(
        slug="btc-updown-15m-1234567890",
        side="UP",
        entry_ts="2026-04-15T10:00:00+00:00",
        entry_token_price=0.51,
        size_usd=10.0,
        entry_p_up_model=0.62,
        entry_p_up_market=0.51,
        btc_at_entry=80000.0,
    )
    db.insert_open_position(pos)
    got = db.get_open_position(pos.slug)
    assert got is not None
    assert got.slug == pos.slug
    assert got.side == "UP"
    assert got.size_usd == 10.0
    db.remove_open_position(pos.slug)
    assert db.get_open_position(pos.slug) is None
    db.close()


def test_paper_state_daily_pnl_accumulation(tmp_path: Path) -> None:
    db = PaperState(tmp_path / "state.sqlite")
    today = datetime.now(timezone.utc).date()
    iso = today.isoformat() + "T12:00:00+00:00"
    for pnl in (1.5, -0.25, 0.75, 2.0, -1.0):
        db.insert_closed_trade(ClosedTrade(
            slug=f"btc-updown-15m-{int(pnl*1000)}",
            side="UP", entry_ts=iso, exit_ts=iso,
            entry_token_price=0.5, exit_token_price=0.5,
            exit_reason="TP", pnl_usd=pnl, holding_seconds=120,
            btc_at_entry=80000.0, btc_at_exit=80000.0, size_usd=10.0,
        ))
    assert abs(db.daily_realized() - 3.0) < 1e-6
    assert db.daily_trade_count() == 5
    db.close()


def test_guards_block_when_kill_switch_set(monkeypatch) -> None:
    monkeypatch.setenv("PAPER_ONLY", "true")
    monkeypatch.setenv("KILL_SWITCH", "1")
    cfg = RiskCfg()
    ctx = GuardContext(
        now_utc=datetime.now(timezone.utc),
        last_data_ts=datetime.now(timezone.utc),
        daily_realized_pnl_usd=0.0,
        daily_trade_count=0,
        open_position_count=0,
        open_position_usd=0.0,
        p_up_model=0.65,
        edge=0.10,
    )
    res = evaluate_guards(cfg, ctx)
    assert not res.allow
    assert "KILL_SWITCH" in res.reason


def test_guards_block_on_stale_data(monkeypatch) -> None:
    monkeypatch.setenv("PAPER_ONLY", "true")
    monkeypatch.setenv("KILL_SWITCH", "0")
    cfg = RiskCfg(stale_data_seconds=120)
    now = datetime.now(timezone.utc)
    ctx = GuardContext(
        now_utc=now,
        last_data_ts=now - timedelta(seconds=300),  # 5 min stale
        daily_realized_pnl_usd=0.0,
        daily_trade_count=0,
        open_position_count=0,
        open_position_usd=0.0,
        p_up_model=0.65,
        edge=0.10,
    )
    res = evaluate_guards(cfg, ctx)
    assert not res.allow
    assert "stale" in res.reason


def test_guards_block_on_max_daily_loss(monkeypatch) -> None:
    monkeypatch.setenv("PAPER_ONLY", "true")
    monkeypatch.setenv("KILL_SWITCH", "0")
    cfg = RiskCfg(max_daily_loss_usd=50.0)
    now = datetime.now(timezone.utc)
    ctx = GuardContext(
        now_utc=now,
        last_data_ts=now,
        daily_realized_pnl_usd=-55.0,  # over the limit
        daily_trade_count=10,
        open_position_count=0,
        open_position_usd=0.0,
        p_up_model=0.65,
        edge=0.10,
    )
    res = evaluate_guards(cfg, ctx)
    assert not res.allow
    assert "daily loss" in res.reason


def test_guards_block_below_min_edge(monkeypatch) -> None:
    monkeypatch.setenv("PAPER_ONLY", "true")
    monkeypatch.setenv("KILL_SWITCH", "0")
    # Disable confidence floor so we exercise edge gate specifically
    cfg = RiskCfg(min_edge=0.05, min_model_confidence=0.5)
    now = datetime.now(timezone.utc)
    ctx = GuardContext(
        now_utc=now,
        last_data_ts=now,
        daily_realized_pnl_usd=0.0,
        daily_trade_count=0,
        open_position_count=0,
        open_position_usd=0.0,
        p_up_model=0.70,  # confident in direction
        edge=0.02,        # but only 2% edge over market
    )
    res = evaluate_guards(cfg, ctx)
    assert not res.allow
    assert "edge" in res.reason


def test_guards_allow_happy_path(monkeypatch) -> None:
    monkeypatch.setenv("PAPER_ONLY", "true")
    monkeypatch.setenv("KILL_SWITCH", "0")
    cfg = RiskCfg(min_edge=0.05, min_model_confidence=0.55)
    now = datetime.now(timezone.utc)
    ctx = GuardContext(
        now_utc=now,
        last_data_ts=now,
        daily_realized_pnl_usd=0.0,
        daily_trade_count=0,
        open_position_count=0,
        open_position_usd=0.0,
        p_up_model=0.65,
        edge=0.10,
    )
    res = evaluate_guards(cfg, ctx)
    assert res.allow, f"expected allow, got block: {res.reason}"
