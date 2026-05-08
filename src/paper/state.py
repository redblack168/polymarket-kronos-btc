"""SQLite-backed state for the paper bot.

Single tiny DB to track:
  - open_positions: at most one per market slug (we set max_trades_per_window=1)
  - closed_trades: append-only ledger
  - daily_pnl: rolling daily PnL for the circuit breaker
  - bot_runs: heartbeat / restart trace

Schema is tiny and stable; we accept "paper-only" semantics (no FK
discipline, no sharding). This is research infrastructure, not prod.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator


@dataclass
class OpenPosition:
    slug: str
    side: str            # "UP" or "DOWN"
    entry_ts: str        # ISO UTC
    entry_token_price: float
    size_usd: float
    entry_p_up_model: float
    entry_p_up_market: float
    btc_at_entry: float
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ClosedTrade:
    slug: str
    side: str
    entry_ts: str
    exit_ts: str
    entry_token_price: float
    exit_token_price: float
    exit_reason: str
    pnl_usd: float
    holding_seconds: int
    btc_at_entry: float
    btc_at_exit: float
    size_usd: float


SCHEMA = """
CREATE TABLE IF NOT EXISTS open_positions (
    slug TEXT PRIMARY KEY,
    side TEXT NOT NULL,
    entry_ts TEXT NOT NULL,
    entry_token_price REAL NOT NULL,
    size_usd REAL NOT NULL,
    entry_p_up_model REAL NOT NULL,
    entry_p_up_market REAL NOT NULL,
    btc_at_entry REAL NOT NULL,
    raw_json TEXT
);
CREATE TABLE IF NOT EXISTS closed_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL,
    side TEXT NOT NULL,
    entry_ts TEXT NOT NULL,
    exit_ts TEXT NOT NULL,
    entry_token_price REAL NOT NULL,
    exit_token_price REAL NOT NULL,
    exit_reason TEXT NOT NULL,
    pnl_usd REAL NOT NULL,
    holding_seconds INTEGER NOT NULL,
    btc_at_entry REAL NOT NULL,
    btc_at_exit REAL NOT NULL,
    size_usd REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_pnl (
    date TEXT PRIMARY KEY,
    realized_usd REAL NOT NULL,
    n_trades INTEGER NOT NULL,
    n_wins INTEGER NOT NULL,
    last_updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bot_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_ts TEXT NOT NULL,
    config_path TEXT,
    pid INTEGER
);
"""


class PaperState:
    """Thin wrapper around a sqlite3 connection. Use as a context manager."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)

    def close(self) -> None:
        self._conn.close()

    @contextmanager
    def cursor(self) -> Iterator[sqlite3.Cursor]:
        cur = self._conn.cursor()
        try:
            yield cur
        finally:
            cur.close()

    # --- positions -----------------------------------------------------

    def get_open_position(self, slug: str) -> OpenPosition | None:
        with self.cursor() as cur:
            row = cur.execute("SELECT * FROM open_positions WHERE slug=?", (slug,)).fetchone()
        if row is None:
            return None
        import json as _json
        return OpenPosition(
            slug=row["slug"], side=row["side"], entry_ts=row["entry_ts"],
            entry_token_price=row["entry_token_price"], size_usd=row["size_usd"],
            entry_p_up_model=row["entry_p_up_model"], entry_p_up_market=row["entry_p_up_market"],
            btc_at_entry=row["btc_at_entry"],
            raw=_json.loads(row["raw_json"] or "{}"),
        )

    def list_open_positions(self) -> list[OpenPosition]:
        with self.cursor() as cur:
            rows = cur.execute("SELECT slug FROM open_positions").fetchall()
        return [pos for r in rows if (pos := self.get_open_position(r["slug"])) is not None]

    def insert_open_position(self, pos: OpenPosition) -> None:
        import json as _json
        with self.cursor() as cur:
            cur.execute(
                """
                INSERT OR REPLACE INTO open_positions
                (slug, side, entry_ts, entry_token_price, size_usd,
                 entry_p_up_model, entry_p_up_market, btc_at_entry, raw_json)
                VALUES (?,?,?,?,?,?,?,?,?)
                """,
                (pos.slug, pos.side, pos.entry_ts, pos.entry_token_price, pos.size_usd,
                 pos.entry_p_up_model, pos.entry_p_up_market, pos.btc_at_entry,
                 _json.dumps(pos.raw)),
            )

    def remove_open_position(self, slug: str) -> None:
        with self.cursor() as cur:
            cur.execute("DELETE FROM open_positions WHERE slug=?", (slug,))

    # --- trades --------------------------------------------------------

    def closed_trade_exists_for_slug(self, slug: str) -> bool:
        """True if any trade has been closed for this market slug.
        Used to enforce re_entry_blocked semantics — once a window's been
        traded and exited, the bot should not re-enter on the same slug.
        """
        with self.cursor() as cur:
            row = cur.execute(
                "SELECT 1 FROM closed_trades WHERE slug=? LIMIT 1", (slug,)
            ).fetchone()
        return row is not None

    def insert_closed_trade(self, t: ClosedTrade) -> None:
        with self.cursor() as cur:
            cur.execute(
                """
                INSERT INTO closed_trades
                (slug, side, entry_ts, exit_ts, entry_token_price, exit_token_price,
                 exit_reason, pnl_usd, holding_seconds, btc_at_entry, btc_at_exit, size_usd)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (t.slug, t.side, t.entry_ts, t.exit_ts, t.entry_token_price, t.exit_token_price,
                 t.exit_reason, t.pnl_usd, t.holding_seconds, t.btc_at_entry, t.btc_at_exit,
                 t.size_usd),
            )
        self._update_daily_pnl(t)

    def _update_daily_pnl(self, t: ClosedTrade) -> None:
        d = datetime.fromisoformat(t.exit_ts.replace("Z", "+00:00")).date().isoformat()
        with self.cursor() as cur:
            row = cur.execute("SELECT * FROM daily_pnl WHERE date=?", (d,)).fetchone()
            now = datetime.now(timezone.utc).isoformat()
            if row is None:
                cur.execute(
                    "INSERT INTO daily_pnl (date, realized_usd, n_trades, n_wins, last_updated) VALUES (?,?,?,?,?)",
                    (d, t.pnl_usd, 1, 1 if t.pnl_usd > 0 else 0, now),
                )
            else:
                cur.execute(
                    "UPDATE daily_pnl SET realized_usd=?, n_trades=?, n_wins=?, last_updated=? WHERE date=?",
                    (row["realized_usd"] + t.pnl_usd, row["n_trades"] + 1,
                     row["n_wins"] + (1 if t.pnl_usd > 0 else 0), now, d),
                )

    def daily_realized(self, d: date | None = None) -> float:
        d = d or datetime.now(timezone.utc).date()
        with self.cursor() as cur:
            row = cur.execute("SELECT realized_usd FROM daily_pnl WHERE date=?", (d.isoformat(),)).fetchone()
        return float(row["realized_usd"]) if row else 0.0

    def daily_trade_count(self, d: date | None = None) -> int:
        d = d or datetime.now(timezone.utc).date()
        with self.cursor() as cur:
            row = cur.execute("SELECT n_trades FROM daily_pnl WHERE date=?", (d.isoformat(),)).fetchone()
        return int(row["n_trades"]) if row else 0

    # --- run trace -----------------------------------------------------

    def record_run(self, *, config_path: str, pid: int) -> int:
        with self.cursor() as cur:
            cur.execute(
                "INSERT INTO bot_runs (started_ts, config_path, pid) VALUES (?,?,?)",
                (datetime.now(timezone.utc).isoformat(), config_path, pid),
            )
            return int(cur.lastrowid or 0)
