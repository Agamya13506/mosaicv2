"""Feature extraction from observed transit records (no synthetic features or leakage)."""

from __future__ import annotations

import numpy as np
import pandas as pd

ARRIVAL_FEATURE_COLUMNS: tuple[str, ...] = (
    "distance_remaining_m",
    "stop_seq",
    "stops_remaining",
    "hour_of_day",
    "day_of_week",
    "is_weekend",
    "is_holiday",
    "current_speed_kmh",
    "recent_speed_kmh",
    "time_since_last_stop_s",
    "prev_segment_run_time_s",
    "recent_headway_s",
    "hist_median_remaining_s",
    "rain_mm",
)

ANOMALY_FEATURE_COLUMNS: tuple[str, ...] = (
    "speed_kmh",
    "run_time_ratio",
    "headway_ratio",
    "segment_speed_drop",
)


def extract_arrival_features(
    df: pd.DataFrame,
    *,
    hist_median_col: str = "hist_median_remaining_s",
    fallback_median_s: float = 0.0,
) -> pd.DataFrame:
    """Build deterministic numeric feature matrix for Model A arrival/run-time prediction.

    Missing optional measurements are imputed ONLY inside the feature matrix with
    explicit neutral/fallback indicators — never written back as observed values.
    """
    if df.empty:
        return pd.DataFrame(columns=list(ARRIVAL_FEATURE_COLUMNS))

    ts = pd.to_datetime(
        df["observed_at"] if "observed_at" in df.columns else df["actual_arrival"],
        utc=True,
    ).dt.tz_convert("Asia/Kolkata")

    out = pd.DataFrame(index=df.index)
    out["distance_remaining_m"] = _num(df, "distance_remaining_m", 0.0)
    out["stop_seq"] = _num(df, "stop_seq", 1.0)
    out["stops_remaining"] = _num(df, "stops_remaining", 1.0)
    out["hour_of_day"] = ts.dt.hour.astype(float)
    out["day_of_week"] = ts.dt.day_of_week.astype(float)
    out["is_weekend"] = (ts.dt.day_of_week >= 5).astype(float)
    out["is_holiday"] = _num(df, "is_holiday", 0.0)
    out["current_speed_kmh"] = _num(df, "current_speed_kmh", 18.0)
    out["recent_speed_kmh"] = _num(df, "recent_speed_kmh", out["current_speed_kmh"])
    out["time_since_last_stop_s"] = _num(df, "time_since_last_stop_s", 0.0)
    out["prev_segment_run_time_s"] = _num(df, "prev_segment_run_time_s", 0.0)
    out["recent_headway_s"] = _num(df, "recent_headway_s", 600.0)
    out["hist_median_remaining_s"] = _num(df, hist_median_col, fallback_median_s)
    out["rain_mm"] = _num(df, "rain_mm", 0.0)

    return out[list(ARRIVAL_FEATURE_COLUMNS)].astype(float)


def extract_anomaly_features(df: pd.DataFrame) -> pd.DataFrame:
    """Build numeric feature matrix for Model C Isolation Forest anomaly detection."""
    if df.empty:
        return pd.DataFrame(columns=list(ANOMALY_FEATURE_COLUMNS))

    out = pd.DataFrame(index=df.index)
    out["speed_kmh"] = _num(df, "speed_kmh", 18.0)
    out["run_time_ratio"] = _num(df, "run_time_ratio", 1.0)
    out["headway_ratio"] = _num(df, "headway_ratio", 1.0)
    out["segment_speed_drop"] = _num(df, "segment_speed_drop", 0.0)
    return out[list(ANOMALY_FEATURE_COLUMNS)].astype(float)


def _num(
    df: pd.DataFrame, col: str, default: float | pd.Series
) -> pd.Series:
    if col not in df.columns:
        if isinstance(default, pd.Series):
            return default.astype(float)
        return pd.Series(float(default), index=df.index, dtype=float)
    series = pd.to_numeric(df[col], errors="coerce")
    if isinstance(default, pd.Series):
        return series.fillna(default).astype(float)
    return series.fillna(float(default)).astype(float)


def hour_band(hour: pd.Series | np.ndarray) -> pd.Series:
    """Map IST hour (0-23) into coarse Delhi service time bands."""
    h = np.asarray(hour, dtype=int)
    labels = np.where(
        (h >= 7) & (h < 11),
        "am_peak",
        np.where(
            (h >= 11) & (h < 17),
            "midday",
            np.where((h >= 17) & (h < 21), "pm_peak", "off_peak"),
        ),
    )
    return pd.Series(labels, index=hour.index if isinstance(hour, pd.Series) else None)
