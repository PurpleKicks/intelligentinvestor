from __future__ import annotations

import logging
from datetime import date
from math import sqrt
from typing import Any

import numpy as np
import pandas as pd
import yaml

from .. import db
from ..config import get_settings

log = logging.getLogger(__name__)

WEEKLY_FREQ = "W-FRI"

# feature name -> macro series id
MACRO_FEATURES = {
    "unrate_chg_13w": "UNRATE",
    "curve_10y2y": "T10Y2Y",
    "credit_spread": "BAA10Y",
    "cpi_yoy": "CPIAUCSL",
    "core_pce_yoy": "PCEPILFE",
    "gdp_yoy": "GDPC1",
    "dollar_chg_13w": "DTWEXBGS",
    "vix": "VIXCLS",
}


def load_config(path: str | None = None) -> dict[str, Any]:
    config_path = get_settings().config_dir / "regime.yaml" if path is None else path
    return yaml.safe_load(open(config_path))


def _load_macro(conn) -> pd.DataFrame:
    rows = db.fetch_all(
        conn,
        """
        select series_id, observation_date, value
          from macro_series
         order by series_id, observation_date
        """,
    )
    if not rows:
        raise RuntimeError("macro_series is empty; run 'ii ingest fred' first")
    frame = pd.DataFrame(rows)
    frame["value"] = frame["value"].astype(float)
    pivot = frame.pivot(index="observation_date", columns="series_id", values="value")
    pivot.index = pd.to_datetime(pivot.index)
    return pivot.sort_index()


def _load_prices(conn, symbols: list[str]) -> pd.DataFrame:
    rows = db.fetch_all(
        conn,
        """
        select symbol, date, adj_close
          from prices_daily
         where symbol = any(%s)
         order by date
        """,
        (symbols,),
    )
    if not rows:
        raise RuntimeError("prices_daily is empty; run 'ii prices ingest' first")
    frame = pd.DataFrame(rows)
    frame["adj_close"] = frame["adj_close"].astype(float)
    pivot = frame.pivot(index="date", columns="symbol", values="adj_close")
    pivot.index = pd.to_datetime(pivot.index)
    return pivot.sort_index()


def _known_on(series: pd.Series, lag_days: int, weekly: pd.DatetimeIndex) -> pd.Series:
    """Shift an observation to the date it could first be known, then as-of join to weekly.

    Only real observations are kept before the as-of reindex: the macro frame is daily and
    otherwise carries thousands of NaN rows, which ``reindex(method="ffill")`` would copy
    forward instead of the last observed value.
    """
    clean = series.dropna()
    index = pd.to_datetime(clean.index) + pd.Timedelta(days=lag_days)
    shifted = pd.Series(clean.to_numpy(dtype=float), index=index).sort_index()
    shifted = shifted[~shifted.index.duplicated(keep="last")]
    return shifted.reindex(weekly, method="ffill")


def _pct_change(series: pd.Series, weeks: int) -> pd.Series:
    return series / series.shift(weeks) - 1.0


def _drawdown(series: pd.Series, weeks: int = 52, min_periods: int = 26) -> pd.Series:
    return series / series.rolling(weeks, min_periods=min_periods).max() - 1.0


def _realised_vol(series: pd.Series, weeks: int = 13) -> pd.Series:
    return series.pct_change().rolling(weeks, min_periods=max(4, weeks // 2)).std() * sqrt(52)


def forward_labels(
    prices: pd.Series,
    *,
    horizon: int,
    drawdown_threshold: float,
    peak_to_trough_threshold: float,
) -> pd.DataFrame:
    """Causal forward labels: what happens *after* each week, never at or before it."""
    values = prices.to_numpy(dtype=float)
    n = len(values)
    fwd_ret = np.full(n, np.nan)
    fwd_dd = np.full(n, np.nan)
    fwd_ptt = np.full(n, np.nan)
    for index in range(n - horizon):
        base = values[index]
        window = values[index + 1 : index + 1 + horizon]
        if not np.isfinite(base) or not np.all(np.isfinite(window)):
            continue
        low = float(np.min(window))
        high = float(np.max(window))
        fwd_ret[index] = window[-1] / base - 1.0
        fwd_dd[index] = low / base - 1.0
        fwd_ptt[index] = low / high - 1.0
    crash = (
        (fwd_dd <= -drawdown_threshold) | (fwd_ptt <= -peak_to_trough_threshold)
    ).astype(float)
    crash[~np.isfinite(fwd_dd)] = np.nan
    return pd.DataFrame(
        {"fwd_ret": fwd_ret, "fwd_drawdown": fwd_dd, "fwd_peak_to_trough": fwd_ptt, "fwd_crash": crash},
        index=prices.index,
    )


def build_panel(conn, config: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    macro = _load_macro(conn)
    symbols = sorted(
        {entity["price_symbol"] for entity in config["entities"].values()} | {"SPY"}
    )
    prices = _load_prices(conn, symbols)

    missing = [symbol for symbol in symbols if symbol not in prices.columns]
    if missing:
        raise RuntimeError(f"missing prices for {missing}; run 'ii prices ingest'")
    required_macro = set(MACRO_FEATURES.values())
    missing_macro = sorted(required_macro - set(macro.columns))
    if missing_macro:
        raise RuntimeError(f"missing macro series {missing_macro}; run 'ii ingest fred'")

    start = min(macro.index.min(), prices.index.min())
    end = max(macro.index.max(), prices.index.max())
    weekly = pd.date_range(start=start, end=end, freq=WEEKLY_FREQ)

    # Each entity can define its own crash threshold; the global block is the default.
    crash_by_symbol = {
        entity["price_symbol"]: {**config["crash"], **(entity.get("crash") or {})}
        for entity in config["entities"].values()
    }

    panel = pd.DataFrame(index=weekly)
    panel.index.name = "as_of"

    aligned: dict[str, pd.Series] = {}
    lags = config["publication_lags_days"]
    for series_id in MACRO_FEATURES.values():
        aligned[series_id] = _known_on(macro[series_id], int(lags.get(series_id, 0)), weekly)

    panel["unrate_chg_13w"] = aligned["UNRATE"] - aligned["UNRATE"].shift(13)
    panel["curve_10y2y"] = aligned["T10Y2Y"]
    panel["credit_spread"] = aligned["BAA10Y"]
    panel["cpi_yoy"] = _pct_change(aligned["CPIAUCSL"], 52)
    panel["core_pce_yoy"] = _pct_change(aligned["PCEPILFE"], 52)
    panel["gdp_yoy"] = _pct_change(aligned["GDPC1"], 52)
    panel["dollar_chg_13w"] = _pct_change(aligned["DTWEXBGS"], 13)
    panel["vix"] = aligned["VIXCLS"]

    for symbol in symbols:
        series = prices[symbol].reindex(weekly, method="ffill")
        prefix = symbol.lower()
        panel[f"{prefix}_mom_13w"] = _pct_change(series, 13)
        panel[f"{prefix}_drawdown_52w"] = _drawdown(series)
        panel[f"{prefix}_vol_13w"] = _realised_vol(series)
        if symbol != "SPY":
            panel[f"{prefix}_rel_13w"] = panel[f"{prefix}_mom_13w"] - panel["spy_mom_13w"]

        crash_cfg = crash_by_symbol.get(symbol, config["crash"])
        labels = forward_labels(
            series,
            horizon=int(crash_cfg["horizon_weeks"]),
            drawdown_threshold=float(crash_cfg["drawdown_threshold"]),
            peak_to_trough_threshold=float(crash_cfg["peak_to_trough_threshold"]),
        )
        for column in labels.columns:
            panel[f"{column}_{prefix}"] = labels[column]

    coverage = {
        "start": panel.index.min().date().isoformat(),
        "end": panel.index.max().date().isoformat(),
        "weeks": len(panel),
        "symbols": symbols,
        "feature_missing_pct": {
            feature: round(float(panel[feature].isna().mean()), 4)
            for feature in config["features"]
            if feature in panel.columns
        },
    }
    return panel, coverage


def entity_frame(
    panel: pd.DataFrame, config: dict[str, Any], entity: str
) -> tuple[pd.DataFrame, list[str], list[str], str]:
    """Return the frame plus the state-model inputs, crash-model inputs and price symbol."""
    cfg = config["entities"][entity]
    state_features = list(cfg.get("state_features") or cfg["features"])
    crash_features = list(cfg.get("crash_features") or state_features)
    needed = sorted({*state_features, *crash_features})
    missing = [feature for feature in needed if feature not in panel.columns]
    if missing:
        raise RuntimeError(f"entity {entity}: missing features {missing}")
    prefix = cfg["price_symbol"].lower()
    columns = [
        *needed,
        f"fwd_ret_{prefix}",
        f"fwd_drawdown_{prefix}",
        f"fwd_crash_{prefix}",
    ]
    frame = panel[columns].copy()
    frame["label_ret"] = panel[f"fwd_ret_{prefix}"]
    frame["label_crash"] = panel[f"fwd_crash_{prefix}"]
    return frame, state_features, crash_features, cfg["price_symbol"]


def add_feature(
    panel: pd.DataFrame,
    name: str,
    values: pd.Series,
) -> None:
    panel[name] = values


def coverage_summary(frame: pd.DataFrame, features: list[str]) -> dict[str, Any]:
    usable = frame.dropna(subset=features)
    return {
        "rows": len(frame),
        "usable_feature_rows": len(usable),
        "first_usable": usable.index.min().date().isoformat() if len(usable) else None,
        "last_row": frame.index.max().date().isoformat() if len(frame) else None,
        "label_rows": int(frame["label_crash"].notna().sum()),
        "crash_base_rate": round(float(frame["label_crash"].mean(skipna=True)), 4)
        if frame["label_crash"].notna().any()
        else None,
    }


def stress_window(
    frame: pd.DataFrame, start: date, end: date, probability_column: str
) -> dict[str, Any]:
    window = frame.loc[str(start) : str(end)]
    if window.empty:
        return {"start": str(start), "end": str(end), "rows": 0}
    return {
        "start": str(start),
        "end": str(end),
        "rows": len(window),
        "mean_crash_prob": round(float(window[probability_column].mean()), 4),
        "max_crash_prob": round(float(window[probability_column].max()), 4),
        "dominant_state": str(window["state"].mode().iloc[0]),
    }
