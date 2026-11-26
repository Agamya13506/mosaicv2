"""Evaluation metrics and timetable-independent reliability calculations (§6.1, §6.5)."""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike


def mae(y_true: ArrayLike, y_pred: ArrayLike) -> float:
    """Mean Absolute Error."""
    t = np.asarray(y_true, dtype=float)
    p = np.asarray(y_pred, dtype=float)
    if t.size == 0:
        raise ValueError("Cannot compute MAE on empty arrays.")
    return float(np.mean(np.abs(t - p)))


def rmse(y_true: ArrayLike, y_pred: ArrayLike) -> float:
    """Root Mean Squared Error."""
    t = np.asarray(y_true, dtype=float)
    p = np.asarray(y_pred, dtype=float)
    if t.size == 0:
        raise ValueError("Cannot compute RMSE on empty arrays.")
    return float(np.sqrt(np.mean((t - p) ** 2)))


def interval_coverage(
    y_true: ArrayLike, lower: ArrayLike, upper: ArrayLike
) -> float:
    """Fraction of observed outcomes falling inside [lower, upper]."""
    t = np.asarray(y_true, dtype=float)
    lo = np.asarray(lower, dtype=float)
    hi = np.asarray(upper, dtype=float)
    if t.size == 0:
        raise ValueError("Cannot compute interval coverage on empty arrays.")
    return float(np.mean((t >= lo) & (t <= hi)))


def random_arrival_expected_wait(headways_seconds: ArrayLike) -> float | None:
    """Compute random-arrival expected wait E[H^2] / (2 * E[H]) in seconds (§6.5).

    Returns None when headways are empty or mean headway is non-positive.
    """
    h = np.asarray(headways_seconds, dtype=float)
    h = h[np.isfinite(h) & (h > 0)]
    if h.size == 0:
        return None
    mean_h = float(np.mean(h))
    if mean_h <= 0:
        return None
    return float(np.mean(h ** 2) / (2.0 * mean_h))


def headway_cv(headways_seconds: ArrayLike) -> float | None:
    """Coefficient of variation (std / mean) of observed headways (§6.5)."""
    h = np.asarray(headways_seconds, dtype=float)
    h = h[np.isfinite(h) & (h > 0)]
    if h.size < 2:
        return None
    mean_h = float(np.mean(h))
    if mean_h <= 0:
        return None
    return float(np.std(h, ddof=1) / mean_h)


def bunching_rate(
    headways_seconds: ArrayLike,
    scheduled_headways_seconds: ArrayLike | float,
    *,
    threshold_fraction: float = 0.25,
) -> float | None:
    """Share of observed headways below threshold_fraction * scheduled headway (§6.5)."""
    h = np.asarray(headways_seconds, dtype=float)
    sched = np.asarray(scheduled_headways_seconds, dtype=float)
    if sched.ndim == 0:
        sched = np.full_like(h, float(sched))
    valid = np.isfinite(h) & np.isfinite(sched) & (h > 0) & (sched > 0)
    if not np.any(valid):
        return None
    bunched = h[valid] < (threshold_fraction * sched[valid])
    return float(np.mean(bunched))

