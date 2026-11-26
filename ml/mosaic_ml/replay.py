"""Held-out journey replay backtest comparing MOSAIC vs Timetable & Historical Median (§9.4)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from mosaic_ml.arrival_model import ArrivalModelBundle
from mosaic_ml.contracts import ProvenanceLabel, assert_observed_only
from mosaic_ml.metrics import interval_coverage, mae


def run_journey_replay_backtest(
    stop_events: pd.DataFrame,
    arrival_bundle: ArrivalModelBundle,
    *,
    max_queries: int = 200,
    seed: int = 42,
) -> dict[str, Any]:
    """Replay historical multi-stop trips using only departure-time information (§9.4).

    Compares predicted arrival run time from:
      1) Timetable baseline (low-trust)
      2) Historical median baseline
      3) MOSAIC Model A
    against actual archived arrival times, plus probability interval calibration.
    """
    assert_observed_only(stop_events, context="run_journey_replay_backtest")
    work = stop_events.copy()
    work["actual_arrival"] = pd.to_datetime(work["actual_arrival"], utc=True)
    if "scheduled_arrival" in work.columns:
        work["scheduled_arrival"] = pd.to_datetime(work["scheduled_arrival"], utc=True, errors="coerce")

    trips = []
    excluded_count = 0
    for (tid, vid), grp in work.groupby(["trip_id", "vehicle_id"], sort=False):
        grp = grp.sort_values("stop_sequence")
        valid_legs = grp[grp["run_time_seconds"].notna() & (grp["run_time_seconds"] > 0)]
        if len(valid_legs) < 2:
            excluded_count += 1
            continue
        actual_total = float((grp["actual_arrival"].iloc[-1] - grp["actual_arrival"].iloc[0]).total_seconds())
        if actual_total <= 0:
            excluded_count += 1
            continue
        sched_total = np.nan
        if {"scheduled_arrival"}.issubset(grp.columns) and grp["scheduled_arrival"].notna().iloc[0] and grp["scheduled_arrival"].notna().iloc[-1]:
            sched_total = float((grp["scheduled_arrival"].iloc[-1] - grp["scheduled_arrival"].iloc[0]).total_seconds())
        trips.append(
            {
                "trip_id": str(tid),
                "route_id": str(grp["route_id"].iloc[0]),
                "from_stop_id": str(grp["stop_id"].iloc[0]),
                "to_stop_id": str(grp["stop_id"].iloc[-1]),
                "observed_at": grp["actual_arrival"].iloc[0],
                "distance_remaining_m": float(pd.to_numeric(valid_legs["segment_length_m"], errors="coerce").fillna(450.0).sum()),
                "stop_seq": int(grp["stop_sequence"].iloc[0]),
                "stops_remaining": len(valid_legs),
                "scheduled_run_time_s": sched_total if pd.notna(sched_total) and sched_total > 0 else actual_total,
                "actual_total_s": actual_total,
                "source_type": "observed",
            }
        )

    if not trips:
        return {
            "evaluated_journeys": 0,
            "excluded_journeys": excluded_count,
            "message": "Insufficient multi-stop archived trips for replay.",
            "provenance": {"source_type": ProvenanceLabel("estimated", "replay_backtest").source_type},
        }

    replay_df = pd.DataFrame(trips).sort_values("observed_at").reset_index(drop=True)
    # Use chronological later half to mirror held-out evaluation when single-day
    if len(replay_df) >= 20:
        replay_df = replay_df.iloc[int(len(replay_df) * 0.5) :].reset_index(drop=True)
    if len(replay_df) > max_queries:
        rng = np.random.default_rng(seed)
        idx = np.sort(rng.choice(len(replay_df), size=max_queries, replace=False))
        replay_df = replay_df.iloc[idx].reset_index(drop=True)

    y_true = replay_df["actual_total_s"].to_numpy(dtype=float)
    tt_pred = replay_df["scheduled_run_time_s"].to_numpy(dtype=float)

    # Scale segment-level model predictions across stops_remaining
    seg_df = replay_df.copy()
    seg_df["distance_remaining_m"] = seg_df["distance_remaining_m"] / np.maximum(1, seg_df["stops_remaining"])
    med_seg = arrival_bundle.median_baseline.predict(seg_df)
    med_pred = med_seg * seg_df["stops_remaining"].to_numpy(dtype=float)

    mos_seg = arrival_bundle.predict_frame(seg_df)
    mos_pred = mos_seg["p50_s"].to_numpy(dtype=float) * seg_df["stops_remaining"].to_numpy(dtype=float)
    mos_p10 = mos_seg["p10_s"].to_numpy(dtype=float) * seg_df["stops_remaining"].to_numpy(dtype=float)
    mos_p90 = mos_seg["p90_s"].to_numpy(dtype=float) * seg_df["stops_remaining"].to_numpy(dtype=float)

    # Calibration curve bins for empirical transfer-like hit rate (within predicted P90 threshold)
    half_widths = np.maximum(15.0, (mos_p90 - mos_p10) / 2.0)
    calibration_bins = []
    for mult, nom_prob in [(0.0, 0.50), (0.67, 0.75), (1.28, 0.90)]:
        thresh = mos_pred + mult * half_widths
        empirical = float(np.mean(y_true <= thresh))
        calibration_bins.append(
            {
                "predicted_probability": nom_prob,
                "observed_success_rate": round(empirical, 4),
                "n_samples": int(len(y_true)),
            }
        )

    return {
        "evaluated_journeys": int(len(replay_df)),
        "excluded_journeys": int(excluded_count),
        "baselines": {
            "timetable_mae_s": round(mae(y_true, tt_pred), 2),
            "historical_median_mae_s": round(mae(y_true, med_pred), 2),
            "mosaic_mae_s": round(mae(y_true, mos_pred), 2),
        },
        "interval_coverage_80pct": round(interval_coverage(y_true, mos_p10, mos_p90), 4),
        "transfer_success_rate_at_p90": round(float(np.mean(y_true <= mos_p90)), 4),
        "probability_calibration": calibration_bins,
        "provenance": {
            "outcomes": ProvenanceLabel("observed", "archived_stop_events").source_type,
            "metrics": ProvenanceLabel("estimated", "replay_backtest").source_type,
        },
    }

