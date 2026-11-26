"""Timetable-independent route reliability analytics (§6.5)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from mosaic_ml.contracts import ProvenanceLabel
from mosaic_ml.metrics import bunching_rate, headway_cv, random_arrival_expected_wait


def scheduled_headway_for_route(
    route_id: str,
    trips_df: pd.DataFrame | None = None,
    *,
    fallback_s: float = 900.0,
) -> tuple[float, bool]:
    """Estimate a route's typical scheduled headway (seconds) from trip start times.

    Returns (headway_seconds, is_route_specific).
    """
    if trips_df is None or trips_df.empty or "route_id" not in trips_df.columns:
        return fallback_s, False
    sub = trips_df[trips_df["route_id"].astype(str) == str(route_id)]
    if len(sub) < 2:
        return fallback_s, False

    # Parse HH_MM from OTD/MobilityDatabase trip_id (e.g. '295_FULL_06_00')
    parts = sub["trip_id"].astype(str).str.extract(r"_(\d{2})_(\d{2})$")
    mins = pd.to_numeric(parts[0], errors="coerce") * 60 + pd.to_numeric(parts[1], errors="coerce")
    mins = mins.dropna().sort_values().drop_duplicates()
    if len(mins) < 2:
        return fallback_s, False
    diffs = mins.diff().dropna() * 60.0
    diffs = diffs[(diffs > 60.0) & (diffs <= 7200.0)]
    if diffs.empty:
        return fallback_s, False
    return float(diffs.median()), True


def compute_route_reliability(
    route_id: str,
    *,
    stop_events: pd.DataFrame,
    headways: pd.DataFrame,
    scheduled_headway_s: float | None = None,
    trips_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Compute observed/estimated reliability metrics for a single Delhi bus route."""
    se = stop_events[stop_events["route_id"].astype(str) == str(route_id)]
    hw = headways[headways["route_id"].astype(str) == str(route_id)]

    if scheduled_headway_s is None:
        sched_hw, is_route_specific = scheduled_headway_for_route(route_id, trips_df)
    else:
        sched_hw, is_route_specific = float(scheduled_headway_s), True

    rt = pd.to_numeric(se.get("run_time_seconds"), errors="coerce").dropna()
    rt = rt[rt > 0]
    hw_vals = pd.to_numeric(hw.get("headway_seconds"), errors="coerce").dropna()
    hw_vals = hw_vals[hw_vals > 0]

    rt_stats = None
    if not rt.empty:
        p10, p50, p90 = np.quantile(rt.to_numpy(dtype=float), [0.10, 0.50, 0.90])
        rt_stats = {
            "p10_s": round(float(p10), 2),
            "p50_s": round(float(p50), 2),
            "p90_s": round(float(p90), 2),
            "std_s": round(float(np.std(rt, ddof=1)), 2) if len(rt) > 1 else 0.0,
            "n_segments": int(len(rt)),
        }

    exp_wait = random_arrival_expected_wait(hw_vals) if not hw_vals.empty else None
    cv = headway_cv(hw_vals) if len(hw_vals) >= 2 else None
    bunch = bunching_rate(hw_vals, sched_hw) if not hw_vals.empty else None

    return {
        "route_id": str(route_id),
        "matched_stop_events": int(len(se)),
        "headway_observations": int(len(hw_vals)),
        "scheduled_headway_s": round(sched_hw, 1),
        "scheduled_headway_source": "route_trips" if is_route_specific else "default_fallback",
        "headway_cv": round(cv, 4) if cv is not None else None,
        "bunching_rate": round(bunch, 4) if bunch is not None else None,
        "expected_random_wait_s": round(exp_wait, 2) if exp_wait is not None else None,
        "run_time_spread": rt_stats,
        "provenance": {
            "counts": ProvenanceLabel("observed", "matched_stop_events").source_type,
            "metrics": ProvenanceLabel("estimated", "headway_analytics").source_type,
        },
    }

