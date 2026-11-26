"""Dataset builders turning matched observed records into Model A & Model C training frames."""

from __future__ import annotations

import numpy as np
import pandas as pd

from mosaic_ml.contracts import assert_observed_only
from mosaic_ml.matching import haversine_meters


def build_arrival_training_frame(
    stop_events: pd.DataFrame,
    headways: pd.DataFrame | None = None,
    weather: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Build observed stop-to-stop arrival training rows from matched `stop_events` (§6.1).

    Creates consecutive-stop and multi-stop downstream samples strictly from
    observed timestamps (never synthetic or timetable targets).
    """
    assert_observed_only(stop_events, context="build_arrival_training_frame")
    work = stop_events.copy()
    work["actual_arrival"] = pd.to_datetime(work["actual_arrival"], utc=True)
    if "scheduled_arrival" in work.columns:
        work["scheduled_arrival"] = pd.to_datetime(work["scheduled_arrival"], utc=True, errors="coerce")

    work = work.sort_values(["trip_id", "vehicle_id", "stop_sequence"], kind="mergesort").reset_index(drop=True)

    # Previous segment run time & implied speed within the same observed trip traversal
    grp = work.groupby(["trip_id", "vehicle_id"], sort=False)
    work["prev_segment_run_time_s"] = grp["run_time_seconds"].shift(1)
    work["prev_actual_arrival"] = grp["actual_arrival"].shift(1)
    work["prev_scheduled_arrival"] = (
        grp["scheduled_arrival"].shift(1) if "scheduled_arrival" in work.columns else pd.NaT
    )

    valid = work[work["run_time_seconds"].notna() & (work["run_time_seconds"] > 0)].copy()
    if valid.empty:
        return pd.DataFrame()

    valid["to_stop_id"] = valid["stop_id"].astype(str)
    valid["stop_seq"] = pd.to_numeric(valid["stop_sequence"], errors="coerce").fillna(1)
    valid["stops_remaining"] = 1.0
    valid["distance_remaining_m"] = pd.to_numeric(
        valid["segment_length_m"], errors="coerce"
    ).fillna(400.0)

    # Scheduled run time (used ONLY as low-trust Baseline 1 comparison, never as label)
    if {"scheduled_arrival", "prev_scheduled_arrival"}.issubset(valid.columns):
        sched_rt = (valid["scheduled_arrival"] - valid["prev_scheduled_arrival"]).dt.total_seconds()
        valid["scheduled_run_time_s"] = sched_rt.where(sched_rt > 0)
    else:
        valid["scheduled_run_time_s"] = np.nan

    # Observed speed on prior segment (causal: uses only past segment before current leg)
    prev_len = valid.groupby(["trip_id", "vehicle_id"])["distance_remaining_m"].shift(1)
    prev_rt = valid["prev_segment_run_time_s"]
    prev_speed = np.where(
        (prev_rt > 0) & (prev_len > 0),
        np.clip((prev_len / prev_rt) * 3.6, 1.0, 80.0),
        18.0,
    )
    valid["current_speed_kmh"] = prev_speed
    valid["recent_speed_kmh"] = prev_speed
    valid["time_since_last_stop_s"] = valid["prev_segment_run_time_s"].fillna(60.0)

    # Timestamp at origin of the segment (when prediction is made — causal anchor)
    valid["observed_at"] = valid["prev_actual_arrival"].fillna(valid["actual_arrival"])

    # Join observed headway strictly at or before origin prediction time (never destination time)
    if headways is not None and not headways.empty:
        hw = headways.copy()
        hw["observed_at"] = pd.to_datetime(hw["actual_arrival"], utc=True)
        hw = hw.sort_values("observed_at")
        valid = pd.merge_asof(
            valid.sort_values("observed_at"),
            hw[["route_id", "stop_id", "observed_at", "headway_seconds"]].rename(
                columns={"stop_id": "from_stop_id", "headway_seconds": "recent_headway_s"}
            ),
            on="observed_at",
            by=["route_id", "from_stop_id"],
            direction="backward",
            tolerance=pd.Timedelta(minutes=90),
        )
    else:
        valid["recent_headway_s"] = np.nan

    # Join observed weather strictly backward (never forecast hours or future observations)
    if weather is not None and not weather.empty:
        w = weather[weather["source_type"] == "observed"].copy()
        if not w.empty:
            w["observed_at"] = pd.to_datetime(w["ts"], utc=True)
            w = w.sort_values("observed_at")
            valid = pd.merge_asof(
                valid.sort_values("observed_at"),
                w[["observed_at", "rain_mm", "temp_c", "wind_kmh", "visibility_km"]],
                on="observed_at",
                direction="backward",
                tolerance=pd.Timedelta(hours=1),
            )

    valid["source_type"] = "observed"
    return valid.reset_index(drop=True)


def build_anomaly_telemetry_frame(
    positions: pd.DataFrame,
    stops: pd.DataFrame | None = None,
    headways: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Build observed behavioral telemetry features for Model C AnomalyDetector (§6.3)."""
    assert_observed_only(positions, context="build_anomaly_telemetry_frame")
    ts_col = "feed_ts" if "feed_ts" in positions.columns else "poll_ts"
    work = positions.copy()
    work["observed_at"] = pd.to_datetime(work[ts_col], utc=True)
    work = work.sort_values(["vehicle_id", "observed_at"], kind="mergesort").reset_index(drop=True)

    prev_ts = work.groupby("vehicle_id")["observed_at"].shift(1)
    prev_lat = work.groupby("vehicle_id")["lat"].shift(1)
    prev_lon = work.groupby("vehicle_id")["lon"].shift(1)
    dt_s = (work["observed_at"] - prev_ts).dt.total_seconds()
    step_m = haversine_meters(
        prev_lat.fillna(work["lat"]).to_numpy(dtype=float),
        prev_lon.fillna(work["lon"]).to_numpy(dtype=float),
        work["lat"].to_numpy(dtype=float),
        work["lon"].to_numpy(dtype=float),
    )

    # Derive speed from consecutive GPS positions when dt_s is within a single active session (<= 300s).
    # OTD GTFS-RT sets position.speed = 0.0 on all entities, so raw_speed == 0 is only trusted if the feed emits >0 speeds.
    raw_speed = pd.to_numeric(work.get("speed", np.nan), errors="coerce")
    feed_emits_speed = bool((raw_speed > 0).any())
    gps_valid = (dt_s > 0) & (dt_s <= 300.0) & np.isfinite(step_m)
    gps_speed_kmh = np.where(gps_valid, (step_m / dt_s) * 3.6, np.nan)

    if feed_emits_speed:
        work["speed_kmh"] = np.where(raw_speed.notna(), raw_speed * 3.6, gps_speed_kmh)
    else:
        work["speed_kmh"] = gps_speed_kmh

    # Fill vehicles with only a single GPS ping using route median (or network default 18 km/h)
    if "route_id" in work.columns:
        route_gps_med = work.groupby("route_id")["speed_kmh"].transform("median")
        work["speed_kmh"] = work["speed_kmh"].fillna(route_gps_med)
    work["speed_kmh"] = work["speed_kmh"].fillna(18.0).clip(0.0, 100.0)

    # Route median speed baseline -> speed drop & run_time_ratio proxy
    if "route_id" in work.columns:
        route_med_spd = work.groupby("route_id")["speed_kmh"].transform("median").clip(lower=5.0)
    else:
        route_med_spd = pd.Series(18.0, index=work.index)
    work["segment_speed_drop"] = np.clip((route_med_spd - work["speed_kmh"]) / route_med_spd, 0.0, 1.0)
    work["run_time_ratio"] = np.clip(route_med_spd / np.maximum(work["speed_kmh"], 3.0), 0.2, 6.0)

    # Consecutive low-speed minutes only where GPS speed was actively observed (gps_valid)
    is_stopped = gps_valid & (work["speed_kmh"] <= 1.0)
    stopped_dt = np.where(is_stopped, dt_s / 60.0, 0.0)
    work["stopped_minutes"] = (
        pd.Series(stopped_dt, index=work.index)
        .groupby((~is_stopped).cumsum())
        .cumsum()
    )

    # True telemetry staleness = poll_ts - feed_ts when both columns exist
    if "poll_ts" in work.columns and "feed_ts" in work.columns:
        poll_dt = pd.to_datetime(work["poll_ts"], utc=True)
        feed_dt = pd.to_datetime(work["feed_ts"], utc=True)
        work["telemetry_age_s"] = np.maximum(0.0, (poll_dt - feed_dt).dt.total_seconds())
    else:
        work["telemetry_age_s"] = 30.0

    # Nearest stop distance (sampled vectorized check if stops provided)
    if stops is not None and not stops.empty:
        s_lats = stops["stop_lat"].to_numpy(dtype=float)
        s_lons = stops["stop_lon"].to_numpy(dtype=float)
        # Approximate Euclidean in meters around Delhi (28.6N) for fast nearest-stop check
        cos_lat = 0.878
        v_x = work["lon"].to_numpy(dtype=float)[:, None] * cos_lat * 111_320.0
        v_y = work["lat"].to_numpy(dtype=float)[:, None] * 110_540.0
        s_x = s_lons[None, :] * cos_lat * 111_320.0
        s_y = s_lats[None, :] * 110_540.0
        # Chunk over rows to keep memory small
        min_dists = np.empty(len(work), dtype=float)
        chunk = 500
        for start in range(0, len(work), chunk):
            end = min(len(work), start + chunk)
            dx = v_x[start:end] - s_x
            dy = v_y[start:end] - s_y
            min_dists[start:end] = np.sqrt(np.min(dx * dx + dy * dy, axis=1))
        work["dist_to_nearest_stop_m"] = min_dists
    else:
        work["dist_to_nearest_stop_m"] = 0.0

    # Headway ratio if headways available
    if headways is not None and not headways.empty and "route_id" in work.columns:
        route_hw_med = (
            headways.groupby("route_id")["headway_seconds"]
            .median()
            .rename("_med_hw")
        )
        hw_work = headways.merge(route_hw_med, on="route_id", how="left")
        hw_work["headway_ratio"] = hw_work["headway_seconds"] / hw_work["_med_hw"].clip(lower=60.0)
        hw_route = hw_work.groupby("route_id")["headway_ratio"].median()
        work["headway_ratio"] = work["route_id"].map(hw_route).fillna(1.0)
    else:
        work["headway_ratio"] = 1.0

    work["source_type"] = "observed"
    return work

