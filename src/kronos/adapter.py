"""Wrapper around the Kronos foundation model for BTC 5m direction forecasting.

We feed Kronos the most recent N=512 *one-minute* candles, ask it to predict the
next H minutes (default 5), and convert the sampled paths into:
  - p_up: P(terminal close > start close) across sample paths
  - expected_terminal: mean predicted close at end of the prediction horizon
  - confidence: 1 - 2 * |p_up - 0.5|? no — we report the per-sample std of the
    terminal close (volatility-of-prediction) and let the caller decide.

The Kronos repo lives in vendor/Kronos and is loaded via sys.path injection
(it is not installable as a package). Source of truth for the API is the
example at vendor/Kronos/examples/prediction_example.py.

Required input columns: open, high, low, close, volume, amount. Binance fetcher
already aliases `quote_asset_volume` to `amount`, so input from
data/raw/binance/btcusdt_1m/*.parquet is plug-and-play.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.utils.logging import get_logger

LOG = get_logger("kronos.adapter")
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
VENDOR_KRONOS = PROJECT_ROOT / "vendor" / "Kronos"
if str(VENDOR_KRONOS) not in sys.path:
    sys.path.insert(0, str(VENDOR_KRONOS))


# Default HuggingFace repos per Kronos README table.
VARIANT_TO_HF: dict[str, dict[str, str]] = {
    "kronos-mini": {
        "model": "NeoQuasar/Kronos-mini",
        "tokenizer": "NeoQuasar/Kronos-Tokenizer-2k",
        "max_context": "2048",
    },
    "kronos-small": {
        "model": "NeoQuasar/Kronos-small",
        "tokenizer": "NeoQuasar/Kronos-Tokenizer-base",
        "max_context": "512",
    },
    "kronos-base": {
        "model": "NeoQuasar/Kronos-base",
        "tokenizer": "NeoQuasar/Kronos-Tokenizer-base",
        "max_context": "512",
    },
}

REQUIRED_COLS = ("open", "high", "low", "close", "volume", "amount")


@dataclass(frozen=True)
class KronosForecast:
    p_up: float                     # share of sample paths where terminal_close > start_close
    expected_terminal: float        # mean predicted close at end of horizon
    start_close: float              # last observed close (anchor for direction)
    horizon_minutes: int
    sample_count: int
    terminal_std: float             # std of terminal close across samples (uncertainty proxy)
    sample_terminals: np.ndarray    # raw per-sample terminal closes


def _ensure_columns(df: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in REQUIRED_COLS if c not in df.columns]
    if missing:
        raise ValueError(f"missing required Kronos columns: {missing}; got {list(df.columns)}")
    return df[list(REQUIRED_COLS)].copy()


def _coerce_timestamps(ts: pd.Series) -> pd.Series:
    out = pd.to_datetime(ts, utc=True)
    return out.dt.tz_convert(None)  # KronosPredictor expects naive timestamps


class KronosBTC5mPredictor:
    """Inference-only wrapper over KronosPredictor for BTC 5m direction.

    Build once (loads model from HF), then call .predict() per decision tick.
    """

    def __init__(
        self,
        variant: str = "kronos-small",
        device: str = "auto",
        max_context: int | None = None,
        local_files_only: bool = False,
        tokenizer_path: str | None = None,
        model_path: str | None = None,
    ) -> None:
        """Load a Kronos predictor.

        - With both `tokenizer_path` and `model_path` set, loads fine-tuned
          weights from local dirs (e.g. `checkpoints/kronos_btc5m/...`).
        - Otherwise loads `variant` from the HuggingFace Hub.
        """
        if variant not in VARIANT_TO_HF:
            raise ValueError(f"unknown Kronos variant: {variant!r}; choose from {list(VARIANT_TO_HF)}")
        self.variant = variant
        cfg = VARIANT_TO_HF[variant]
        self.max_context = int(max_context or cfg["max_context"])

        # Late imports — we only want to require torch/huggingface when a
        # KronosBTC5mPredictor is constructed.
        import torch
        from model import Kronos, KronosPredictor, KronosTokenizer  # type: ignore[import-not-found]

        if device == "auto":
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
        else:
            self.device = device

        # Local path overrides take priority. Check both must be provided
        # together — using a local fine-tuned predictor with a stock
        # tokenizer (or vice versa) is unsafe because the tokenizer's
        # vocabulary depends on the data it was trained on.
        if (tokenizer_path is None) != (model_path is None):
            raise ValueError("tokenizer_path and model_path must both be set or both omitted")

        tok_src = tokenizer_path or cfg["tokenizer"]
        mod_src = model_path or cfg["model"]
        LOG.info(
            "kronos load",
            extra={
                "variant": variant,
                "tokenizer_src": tok_src,
                "model_src": mod_src,
                "device": self.device,
                "max_context": self.max_context,
                "local_finetune": tokenizer_path is not None,
            },
        )

        self._tokenizer = KronosTokenizer.from_pretrained(tok_src, local_files_only=local_files_only)
        self._model = Kronos.from_pretrained(mod_src, local_files_only=local_files_only)
        self._predictor = KronosPredictor(
            self._model,
            self._tokenizer,
            device=self.device,
            max_context=self.max_context,
        )

    def predict(
        self,
        candles_1m: pd.DataFrame,
        *,
        timestamp_col: str = "timestamp",
        horizon_minutes: int = 5,
        sample_count: int = 32,
        temperature: float = 1.0,
        top_p: float = 0.9,
        verbose: bool = False,
    ) -> KronosForecast:
        """Predict the BTC terminal close at the end of the next `horizon_minutes`.

        Input must be a 1-minute kline DataFrame with columns
        (timestamp, open, high, low, close, volume, amount). The most recent
        `max_context` rows are used as context; older rows are ignored.
        """
        if timestamp_col not in candles_1m.columns:
            raise ValueError(f"missing timestamp column {timestamp_col!r}")
        if len(candles_1m) < 32:
            raise ValueError(f"need at least 32 candles, got {len(candles_1m)}")

        df = candles_1m.sort_values(timestamp_col).copy()
        df = df.tail(self.max_context).reset_index(drop=True)
        x_ts = _coerce_timestamps(df[timestamp_col])
        x_df = _ensure_columns(df)

        last_ts = x_ts.iloc[-1]
        y_ts = pd.Series(
            pd.date_range(start=last_ts + pd.Timedelta(minutes=1), periods=horizon_minutes, freq="1min")
        )
        start_close = float(x_df["close"].iloc[-1])

        LOG.info(
            "kronos predict",
            extra={
                "ctx_rows": len(x_df),
                "last_ctx_ts": str(last_ts),
                "horizon": horizon_minutes,
                "sample_count": sample_count,
                "temperature": temperature,
                "top_p": top_p,
                "start_close": start_close,
            },
        )

        # KronosPredictor.predict averages internally across the sample_count
        # dimension (model/kronos.py line 467: preds = np.mean(preds, axis=1)).
        # To get a usable distribution for P(up), we loop with sample_count=1
        # and rely on temperature + top_p stochasticity per call.
        terminals_list: list[float] = []
        for i in range(sample_count):
            result: Any = self._predictor.predict(
                df=x_df,
                x_timestamp=x_ts,
                y_timestamp=y_ts,
                pred_len=horizon_minutes,
                T=temperature,
                top_p=top_p,
                sample_count=1,
                verbose=verbose and i == 0,
            )
            t = self._extract_terminals(result, horizon_minutes)
            if t.size == 0:
                raise RuntimeError("Kronos returned an empty prediction")
            terminals_list.append(float(t[-1]))
        terminals = np.asarray(terminals_list, dtype=np.float64)

        p_up = float((terminals > start_close).mean())
        expected_terminal = float(terminals.mean())
        terminal_std = float(terminals.std(ddof=0))

        return KronosForecast(
            p_up=p_up,
            expected_terminal=expected_terminal,
            start_close=start_close,
            horizon_minutes=horizon_minutes,
            sample_count=int(terminals.size),
            terminal_std=terminal_std,
            sample_terminals=terminals,
        )

    @staticmethod
    def _extract_terminals(result: Any, horizon_minutes: int) -> np.ndarray:
        """Pull terminal closes out of whatever shape KronosPredictor returned."""
        # Case 1: single DataFrame with `close` column
        if isinstance(result, pd.DataFrame):
            if "close" not in result.columns:
                raise RuntimeError(f"prediction df missing 'close' column: {list(result.columns)}")
            return np.asarray([float(result["close"].iloc[-1])])
        # Case 2: list/tuple of DataFrames (one per sample)
        if isinstance(result, (list, tuple)):
            vals: list[float] = []
            for item in result:
                if isinstance(item, pd.DataFrame) and "close" in item.columns:
                    vals.append(float(item["close"].iloc[-1]))
                else:
                    raise RuntimeError(f"unexpected item type in result list: {type(item).__name__}")
            return np.asarray(vals)
        # Case 3: numpy ndarray (sample_count, horizon, n_features) — unlikely for current API
        if isinstance(result, np.ndarray):
            arr = result
            if arr.ndim == 3:
                # assume close is the 4th feature index (open, high, low, close, volume, amount)
                return arr[:, -1, 3].astype(float)
            if arr.ndim == 2:
                return arr[-1].astype(float)
        raise RuntimeError(f"unexpected KronosPredictor result type: {type(result).__name__}")


def load_btc1m_window(parquet_dir: str | Path, last_n: int = 512) -> pd.DataFrame:
    """Helper: load the last N 1-minute candles from data/raw/binance/btcusdt_1m/."""
    base = Path(parquet_dir)
    files = sorted(base.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"no parquet files under {base}")
    df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    df = df.sort_values("timestamp").tail(last_n).reset_index(drop=True)
    return df
