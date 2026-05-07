"""Config loader. Reads YAML, resolves `extends:` chains, validates with pydantic."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class PathsCfg(BaseModel):
    data_raw: str
    data_processed: str
    data_features: str
    data_labels: str
    models: str
    checkpoints: str
    logs: str
    reports: str
    vendor: str


class LoggingCfg(BaseModel):
    level: str = "INFO"
    json_file: bool = True
    console_rich: bool = True


class RiskCfg(BaseModel):
    paper_only: bool = True
    kill_switch_env: str = "KILL_SWITCH"
    stale_data_seconds: int = 120
    min_model_confidence: float = 0.55


class CadenceCfg(BaseModel):
    decision_interval_seconds: int = 60
    data_refresh_interval_seconds: int = 60


class BinanceCfg(BaseModel):
    symbol: str = "BTCUSDT"
    intervals: list[str] = Field(default_factory=lambda: ["1m", "5m"])
    lookback_days: int = 180
    page_size: int = 1000


class PolymarketSearchCfg(BaseModel):
    keyword: str = "bitcoin-up-or-down"
    timeframe_minutes: int = 5


class PolymarketCfg(BaseModel):
    gamma_url: str
    clob_url: str
    clob_mode: str = "read_only"
    market_search: PolymarketSearchCfg = Field(default_factory=PolymarketSearchCfg)


class KronosCfg(BaseModel):
    variant: str = "kronos-mini"
    context_length: int = 512
    horizon_minutes: int = 5
    device: str = "auto"
    checkpoint_path: str = ""
    finetune_host: str = ""
    finetune_user: str = ""
    finetune_remote_dir: str = ""


class TradeLifecycleCfg(BaseModel):
    tp_token_move: float | None = 0.05
    tp_fraction_of_edge: float = 0.5
    sl_token_move: float | None = 0.10
    sl_fraction_of_edge: float = 1.0
    time_stop_seconds: int = 240
    edge_collapse_threshold: float = 0.02
    min_hold_seconds: int = 30
    re_entry_blocked: bool = True


class PaperCfg(BaseModel):
    start_balance_usd: float = 1000.0
    min_edge: float = 0.05
    max_trades_per_day: int = 50
    max_trades_per_window: int = 2
    max_sim_position_usd: float = 100.0
    max_daily_loss_usd: float = 50.0
    state_db: str = "data/processed/paper_state.sqlite"
    trade_log: str = "logs/paper_bot.jsonl"
    decision_log: str = "logs/paper_decisions.jsonl"
    trade_lifecycle: TradeLifecycleCfg = Field(default_factory=TradeLifecycleCfg)


class BacktestWalkForwardCfg(BaseModel):
    train_days: int = 120
    test_days: int = 30


class BacktestFeesCfg(BaseModel):
    polymarket_taker_bps: int = 0


class BacktestIntraWindowCfg(BaseModel):
    enabled: bool = True
    decision_interval_seconds: int = 60
    max_trades_per_window: int = 2
    tp_token_move: float | None = 0.05
    tp_fraction_of_edge: float = 0.5
    sl_token_move: float | None = 0.10
    sl_fraction_of_edge: float = 1.0
    time_stop_seconds: int = 240
    edge_collapse_threshold: float = 0.02
    min_hold_seconds: int = 30
    re_entry_blocked: bool = True


class BacktestReportsCfg(BaseModel):
    summary_md: str = "reports/backtest_summary.md"
    trades_csv: str = "reports/backtest_trades.csv"
    calibration_md: str = "reports/backtest_calibration.md"


class BacktestCfg(BaseModel):
    start_date: str
    end_date: str
    walk_forward: BacktestWalkForwardCfg = Field(default_factory=BacktestWalkForwardCfg)
    fees: BacktestFeesCfg = Field(default_factory=BacktestFeesCfg)
    slippage_bps: int = 5
    min_edge: float = 0.05
    no_trade_zone: float = 0.02
    intra_window: BacktestIntraWindowCfg = Field(default_factory=BacktestIntraWindowCfg)
    reports: BacktestReportsCfg = Field(default_factory=BacktestReportsCfg)


class AppConfig(BaseModel):
    project_name: str
    time_zone: str = "UTC"
    paths: PathsCfg
    logging: LoggingCfg = Field(default_factory=LoggingCfg)
    risk: RiskCfg = Field(default_factory=RiskCfg)
    cadence: CadenceCfg = Field(default_factory=CadenceCfg)
    binance: BinanceCfg = Field(default_factory=BinanceCfg)
    polymarket: PolymarketCfg
    kronos: KronosCfg = Field(default_factory=KronosCfg)
    paper: PaperCfg | None = None
    backtest: BacktestCfg | None = None


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if key in out and isinstance(out[key], dict) and isinstance(value, dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Config root must be a mapping: {path}")
    return data


def load_config(path: str | Path) -> AppConfig:
    """Load a config file, resolving `extends:` (relative to the config dir)."""
    path = Path(path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"Config not found: {path}")

    raw = _read_yaml(path)
    visited: set[Path] = set()
    while "extends" in raw:
        parent_rel = raw.pop("extends")
        parent_path = (path.parent / parent_rel).resolve()
        if parent_path in visited:
            raise ValueError(f"Cyclic extends chain detected at {parent_path}")
        visited.add(parent_path)
        parent = _read_yaml(parent_path)
        raw = _deep_merge(parent, raw)

    return AppConfig.model_validate(raw)
