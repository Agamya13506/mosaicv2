"""GTFS-RT position to static GTFS stop-arrival and headway matching pipeline (§5.4)."""

from __future__ import annotations

from dataclasses import dataclass, field
import math

import numpy as np
import pandas as pd

EARTH_RADIUS_M = 6_371_000.0


@dataclass(frozen=True, slots=True)
class MatchSummary:
    """Daily validation and coverage report for position-to-stop matching."""

    total_positions: int
    total_trips_seen: int
    matched_trips: int
    low_confidence_trips: int
    discarded_trips: int
    discard_reasons: dict[str, int]
    coverage_by_route: dict[str, float]
    stop_events: pd.DataFrame
    headways: pd.DataFrame
    notes: list[str] = field(default_factory=list)


def parse_gtfs_time_seconds(value: str | float | int | None) -> int | None:
    """Parse GTFS HH:MM:SS (supporting hours >= 24 past midnight) into seconds."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    text = str(value).strip()
    if not text:
        return None
    parts = text.split(":")
    if len(parts) != 3:
        raise ValueError(f"Invalid GTFS time string {value!r}")
    hours, minutes, seconds = (int(p) for p in parts)
    return hours * 3600 + minutes * 60 + seconds


def haversine_meters(
    lat1: np.ndarray | float,
    lon1: np.ndarray | float,
    lat2: np.ndarray | float,
    lon2: np.ndarray | float,
) -> np.ndarray:
    """Great-circle distance in meters between WGS84 coordinate pairs."""
    lat1_r = np.radians(lat1)
    lon1_r = np.radians(lon1)
    lat2_r = np.radians(lat2)
    lon2_r = np.radians(lon2)
    dlat = lat2_r - lat1_r
    dlon = lon2_r - lon1_r
    a = np.sin(dlat / 2.0) ** 2 + np.cos(lat1_r) * np.cos(lat2_r) * np.sin(dlon / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_M * np.arcsin(np.minimum(1.0, np.sqrt(a)))


def _cumulative_stop_distances(stop_rows: pd.DataFrame) -> np.ndarray:
    """Compute cumulative route distance along ordered stops using shape_dist_traveled or Haversine."""
    if (
        "shape_dist_traveled" in stop_rows.columns
        and stop_rows["shape_dist_traveled"].notna().all()
    ):
        dists = stop_rows["shape_dist_traveled"].to_numpy(dtype=float)
        if np.all(np.diff(dists) >= 0):
            return dists
    lats = stop_rows["stop_lat"].to_numpy(dtype=float)
    lons = stop_rows["stop_lon"].to_numpy(dtype=float)
    cum = np.zeros(len(stop_rows), dtype=float)
    if len(stop_rows) > 1:
        step = haversine_meters(lats[:-1], lons[:-1], lats[1:], lons[1:])
        cum[1:] = np.cumsum(step)
    return cum


def _project_positions_along_stops(
    pos_lats: np.ndarray,
    pos_lons: np.ndarray,
    stop_lats: np.ndarray,
    stop_lons: np.ndarray,
    stop_cum_dist: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Project each GPS observation onto the stop polyline segments.

    Returns (distance_along_route_m, min_cross_track_distance_m).
    """
    n_pos = len(pos_lats)
    if len(stop_lats) == 1:
        dist_to_stop = haversine_meters(pos_lats, pos_lons, stop_lats[0], stop_lons[0])
        return np.zeros(n_pos, dtype=float), dist_to_stop

    best_along = np.zeros(n_pos, dtype=float)
    best_perp = np.full(n_pos, np.inf, dtype=float)
    ref_lat_cos = math.cos(math.radians(float(np.mean(stop_lats))))

    for i in range(len(stop_lats) - 1):
        ax = (stop_lons[i] * ref_lat_cos) * 111_320.0
        ay = stop_lats[i] * 110_540.0
        bx = (stop_lons[i + 1] * ref_lat_cos) * 111_320.0
        by = stop_lats[i + 1] * 110_540.0
        px = (pos_lons * ref_lat_cos) * 111_320.0
        py = pos_lats * 110_540.0

        vx, vy = bx - ax, by - ay
        seg_len_sq = vx * vx + vy * vy
        if seg_len_sq <= 1e-9:
            t = np.zeros(n_pos, dtype=float)
        else:
            t = np.clip(((px - ax) * vx + (py - ay) * vy) / seg_len_sq, 0.0, 1.0)

        proj_x = ax + t * vx
        proj_y = ay + t * vy
        perp = np.hypot(px - proj_x, py - proj_y)
        seg_span = stop_cum_dist[i + 1] - stop_cum_dist[i]
        along = stop_cum_dist[i] + t * seg_span

        better = perp < best_perp
        best_perp = np.where(better, perp, best_perp)
        best_along = np.where(better, along, best_along)

    return best_along, best_perp


def _interpolate_stop_arrivals(
    pos_times: np.ndarray,
    pos_along: np.ndarray,
    stop_cum_dist: np.ndarray,
    max_gap_seconds: float,
) -> list[tuple[int, float | None, str | None]]:
    """Interpolate crossing timestamp at each stop index.

    Returns list of (stop_idx, epoch_seconds | None, discard_reason | None).
    """
    results: list[tuple[int, float | None, str | None]] = []
    if len(pos_times) < 2:
        return [(idx, None, "insufficient_positions") for idx in range(len(stop_cum_dist))]

    # Enforce monotonic progression so brief GPS jitter doesn't move backwards
    mono_along = np.maximum.accumulate(pos_along)

    for idx, target_d in enumerate(stop_cum_dist):
        if target_d < mono_along[0] - 1e-6 or target_d > mono_along[-1] + 1e-6:
            results.append((idx, None, "outside_observed_span"))
            continue

        # Locate bracketing observations around target_d
        after_mask = mono_along >= target_d
        after_pos = int(np.argmax(after_mask))
        if after_pos == 0:
            results.append((idx, float(pos_times[0]), None))
            continue

        before_pos = after_pos - 1
        dt = float(pos_times[after_pos] - pos_times[before_pos])
        if dt > max_gap_seconds:
            results.append((idx, None, "gps_gap_exceeded"))
            continue

        dd = float(mono_along[after_pos] - mono_along[before_pos])
        frac = 0.0 if dd <= 1e-6 else (float(target_d - mono_along[before_pos]) / dd)
        est_ts = float(pos_times[before_pos]) + frac * dt
        results.append((idx, est_ts, None))

    return results


def _fallback_trip_match(
    group: pd.DataFrame,
    route_patterns: dict[str, list[tuple[str, pd.DataFrame, np.ndarray]]],
    route_trip_times: dict[str, list[tuple[str, float]]],
    max_cross_track_m: float,
) -> str | None:
    """Fast route + stop-pattern + start-time fallback when trip_id does not match static GTFS."""
    route_id = group["route_id"].iloc[0] if "route_id" in group.columns else None
    if route_id is None or pd.isna(route_id):
        return None
    patterns = route_patterns.get(str(route_id))
    if not patterns:
        return None

    pos_lats = group["lat"].to_numpy(dtype=float)
    pos_lons = group["lon"].to_numpy(dtype=float)
    best_trip: str | None = None
    best_med_dist = float("inf")
    for tid, t_stops, cum in patterns:
        _, perp = _project_positions_along_stops(
            pos_lats,
            pos_lons,
            t_stops["stop_lat"].to_numpy(dtype=float),
            t_stops["stop_lon"].to_numpy(dtype=float),
            cum,
        )
        med = float(np.median(perp))
        if med < best_med_dist and med <= max_cross_track_m:
            best_med_dist = med
            best_trip = tid

    if best_trip is None:
        return None

    # Refine choice among trips on the same route by nearest start time if available
    candidates_time = route_trip_times.get(str(route_id), [])
    if len(candidates_time) > 1:
        first_ist = group["_ts"].iloc[0].tz_convert("Asia/Kolkata")
        obs_sec = first_ist.hour * 3600 + first_ist.minute * 60 + first_ist.second
        best_trip = min(candidates_time, key=lambda item: abs(item[1] - obs_sec))[0]
    return best_trip


def match_positions_to_stops(
    positions: pd.DataFrame,
    trips: pd.DataFrame,
    stop_times: pd.DataFrame,
    stops: pd.DataFrame,
    *,
    shapes: pd.DataFrame | None = None,
    max_gap_seconds: float = 300.0,
    max_cross_track_m: float = 250.0,
    service_date: str | None = None,
) -> MatchSummary:
    """Match archived GTFS-RT vehicle positions to static GTFS stop events (§5.4).

    Produces observed `stop_event` rows with `actual_arrival`, `run_time_seconds`,
    low-trust `schedule_deviation_seconds`, confidence flag, and `source_type='observed'`.
    """
    required_pos = {"vehicle_id", "lat", "lon"}
    missing = required_pos - set(positions.columns)
    if missing:
        raise ValueError(f"positions missing required columns: {sorted(missing)}")

    ts_col = "feed_ts" if "feed_ts" in positions.columns else "poll_ts"
    if ts_col not in positions.columns:
        raise ValueError("positions must include 'feed_ts' or 'poll_ts'")

    pos = positions.copy()
    pos["_ts"] = pd.to_datetime(pos[ts_col], utc=True)
    pos = pos.sort_values("_ts", kind="mergesort")

    trips_cols = ["trip_id", "route_id"] + (["shape_id"] if "shape_id" in trips.columns else [])
    trips_clean = trips[trips_cols].copy()
    trips_clean["trip_id"] = trips_clean["trip_id"].astype(str)
    trips_clean["route_id"] = trips_clean["route_id"].astype(str)

    # Pre-index GTFS shapes.txt polylines for curved-corridor projection when supplied
    shape_index: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    if shapes is not None and not shapes.empty and "shape_id" in trips_clean.columns:
        valid_shapes = set(trips_clean["shape_id"].dropna().astype(str))
        sh_sub = shapes[shapes["shape_id"].astype(str).isin(valid_shapes)].copy()
        sh_sub["shape_pt_sequence"] = pd.to_numeric(sh_sub["shape_pt_sequence"], errors="coerce")
        sh_sub = sh_sub.sort_values(["shape_id", "shape_pt_sequence"])
        for sh_id, sh_grp in sh_sub.groupby("shape_id", sort=False):
            slats = sh_grp["shape_pt_lat"].to_numpy(dtype=float)
            slons = sh_grp["shape_pt_lon"].to_numpy(dtype=float)
            scum = np.zeros(len(slats), dtype=float)
            if len(slats) > 1:
                scum[1:] = np.cumsum(haversine_meters(slats[:-1], slons[:-1], slats[1:], slons[1:]))
            shape_index[str(sh_id)] = (slats, slons, scum)

    # Filter static stop_times to routes/trips relevant to this batch for fast indexing
    pos_trips = set(pos["trip_id"].dropna().astype(str)) if "trip_id" in pos.columns else set()
    pos_routes = set(pos["route_id"].dropna().astype(str)) if "route_id" in pos.columns else set()
    if pos_routes or pos_trips:
        relevant_trips = trips_clean[
            trips_clean["trip_id"].isin(pos_trips) | trips_clean["route_id"].isin(pos_routes)
        ]
    else:
        relevant_trips = trips_clean

    st_sub = stop_times[stop_times["trip_id"].astype(str).isin(set(relevant_trips["trip_id"]))].copy()
    st_sub["trip_id"] = st_sub["trip_id"].astype(str)
    st_sub["stop_id"] = st_sub["stop_id"].astype(str)
    stops_sub = stops[["stop_id", "stop_lat", "stop_lon"]].copy()
    stops_sub["stop_id"] = stops_sub["stop_id"].astype(str)

    st_merged = st_sub.merge(stops_sub, on="stop_id", how="inner").merge(
        relevant_trips, on="trip_id", how="inner"
    )

    trip_stop_map: dict[str, pd.DataFrame] = {}
    route_patterns: dict[str, list[tuple[str, pd.DataFrame, np.ndarray]]] = {}
    seen_sigs: dict[str, set[tuple[str, ...]]] = {}
    route_trip_times: dict[str, list[tuple[str, float]]] = {}

    for tid, grp in st_merged.groupby("trip_id", sort=False):
        ordered = grp.sort_values("stop_sequence").reset_index(drop=True)
        tid_str = str(tid)
        r_str = str(ordered["route_id"].iloc[0])
        trip_stop_map[tid_str] = ordered
        sig = tuple(ordered["stop_id"].astype(str).tolist())
        seen_sigs.setdefault(r_str, set())
        if sig not in seen_sigs[r_str]:
            seen_sigs[r_str].add(sig)
            cum = _cumulative_stop_distances(ordered)
            route_patterns.setdefault(r_str, []).append((tid_str, ordered, cum))
        first_arr = parse_gtfs_time_seconds(ordered["arrival_time"].iloc[0]) if "arrival_time" in ordered.columns else None
        if first_arr is not None:
            route_trip_times.setdefault(r_str, []).append((tid_str, float(first_arr)))

    discard_reasons: dict[str, int] = {}
    events: list[dict[str, object]] = []
    matched_trip_ids: set[str] = set()
    low_conf_trip_ids: set[str] = set()
    discarded_trips = 0

    group_cols = ["vehicle_id", "trip_id"] if "trip_id" in pos.columns else ["vehicle_id"]
    trips_seen = 0

    for key, grp in pos.groupby(group_cols, dropna=False, sort=False):
        trips_seen += 1
        grp = grp.sort_values("_ts", kind="mergesort")
        raw_trip = None if len(group_cols) == 1 else key[1]
        trip_id_str = "" if raw_trip is None or pd.isna(raw_trip) else str(raw_trip).strip()

        trip_stops = trip_stop_map.get(trip_id_str, pd.DataFrame()) if trip_id_str else pd.DataFrame()
        confidence = "high"

        if trip_stops.empty:
            fallback_tid = _fallback_trip_match(
                grp, route_patterns, route_trip_times, max_cross_track_m
            )
            if fallback_tid is None:
                discarded_trips += 1
                reason = "unmatched_trip_id" if trip_id_str else "missing_trip_id"
                discard_reasons[reason] = discard_reasons.get(reason, 0) + 1
                continue
            trip_id_str = fallback_tid
            trip_stops = trip_stop_map[trip_id_str]
            confidence = "low_confidence"

        trip_stops = trip_stops.sort_values("stop_sequence").reset_index(drop=True)
        sh_id = str(trip_stops["shape_id"].iloc[0]) if "shape_id" in trip_stops.columns and pd.notna(trip_stops["shape_id"].iloc[0]) else ""
        if sh_id and sh_id in shape_index:
            sh_lats, sh_lons, sh_cum = shape_index[sh_id]
            stop_along, _ = _project_positions_along_stops(
                trip_stops["stop_lat"].to_numpy(dtype=float),
                trip_stops["stop_lon"].to_numpy(dtype=float),
                sh_lats,
                sh_lons,
                sh_cum,
            )
            stop_cum = np.maximum.accumulate(stop_along)
            along, perp = _project_positions_along_stops(
                grp["lat"].to_numpy(dtype=float),
                grp["lon"].to_numpy(dtype=float),
                sh_lats,
                sh_lons,
                sh_cum,
            )
        else:
            stop_cum = _cumulative_stop_distances(trip_stops)
            along, perp = _project_positions_along_stops(
                grp["lat"].to_numpy(dtype=float),
                grp["lon"].to_numpy(dtype=float),
                trip_stops["stop_lat"].to_numpy(dtype=float),
                trip_stops["stop_lon"].to_numpy(dtype=float),
                stop_cum,
            )

        if float(np.median(perp)) > max_cross_track_m:
            discarded_trips += 1
            discard_reasons["off_route_exceeded"] = (
                discard_reasons.get("off_route_exceeded", 0) + 1
            )
            continue

        pos_epochs = (
            grp["_ts"] - pd.Timestamp("1970-01-01T00:00:00Z")
        ).dt.total_seconds().to_numpy(dtype=float)
        interpolated = _interpolate_stop_arrivals(
            pos_epochs, along, stop_cum, max_gap_seconds=max_gap_seconds
        )

        # Anchor service midnight in IST (UTC+05:30) unless explicitly specified
        if service_date is not None:
            day_start = pd.Timestamp(f"{service_date} 00:00:00", tz="Asia/Kolkata").tz_convert("UTC")
        else:
            first_ist = grp["_ts"].iloc[0].tz_convert("Asia/Kolkata")
            day_start = first_ist.normalize().tz_convert("UTC")

        route_id = str(trip_stops["route_id"].iloc[0])
        vehicle_id = str(grp["vehicle_id"].iloc[0])
        prev_arrival: float | None = None
        prev_stop_id: str | None = None
        prev_cum_dist: float | None = None
        trip_matched_any = False

        for stop_idx, est_epoch, reason in interpolated:
            row_meta = trip_stops.iloc[stop_idx]
            if est_epoch is None:
                if reason:
                    discard_reasons[reason] = discard_reasons.get(reason, 0) + 1
                prev_arrival = None
                prev_stop_id = None
                prev_cum_dist = None
                continue

            trip_matched_any = True
            actual_ts = pd.Timestamp(est_epoch, unit="s", tz="UTC")
            sched_sec = parse_gtfs_time_seconds(row_meta.get("arrival_time"))
            sched_ts = (
                day_start + pd.Timedelta(seconds=sched_sec)
                if sched_sec is not None
                else None
            )
            sched_dev = (
                float((actual_ts - sched_ts).total_seconds())
                if sched_ts is not None
                else None
            )
            run_time = (
                float(est_epoch - prev_arrival)
                if prev_arrival is not None and est_epoch >= prev_arrival
                else None
            )
            seg_len = (
                float(stop_cum[stop_idx] - prev_cum_dist)
                if prev_cum_dist is not None
                else None
            )

            events.append(
                {
                    "trip_id": trip_id_str,
                    "route_id": route_id,
                    "vehicle_id": vehicle_id,
                    "stop_id": str(row_meta["stop_id"]),
                    "from_stop_id": prev_stop_id,
                    "stop_sequence": int(row_meta["stop_sequence"]),
                    "segment_length_m": seg_len,
                    "scheduled_arrival": sched_ts,
                    "actual_arrival": actual_ts,
                    "run_time_seconds": run_time,
                    "schedule_deviation_seconds": sched_dev,
                    "confidence": confidence,
                    "source_type": "observed",
                    "source_id": "otd_gtfs_rt_matched",
                }
            )
            prev_arrival = est_epoch
            prev_stop_id = str(row_meta["stop_id"])
            prev_cum_dist = float(stop_cum[stop_idx])

        if trip_matched_any:
            matched_trip_ids.add(trip_id_str)
            if confidence == "low_confidence":
                low_conf_trip_ids.add(trip_id_str)
        else:
            discarded_trips += 1

    stop_events_df = pd.DataFrame(events)
    headways_df = compute_headways(stop_events_df)

    coverage_by_route: dict[str, float] = {}
    for route_id, r_trips in trips.groupby("route_id"):
        r_str = str(route_id)
        scheduled_set = set(r_trips["trip_id"].astype(str))
        if not scheduled_set:
            coverage_by_route[r_str] = 0.0
            continue
        matched_here = len(scheduled_set & matched_trip_ids)
        coverage_by_route[r_str] = round(matched_here / len(scheduled_set), 4)

    notes = [
        "schedule_deviation_seconds is a low-trust diagnostic because OTD static stop times assume constant speed."
    ]
    if shape_index:
        notes.append(f"Projected stops and GPS pings onto {len(shape_index)} GTFS shapes.txt polyline(s).")

    return MatchSummary(
        total_positions=len(pos),
        total_trips_seen=trips_seen,
        matched_trips=len(matched_trip_ids),
        low_confidence_trips=len(low_conf_trip_ids),
        discarded_trips=discarded_trips,
        discard_reasons=discard_reasons,
        coverage_by_route=coverage_by_route,
        stop_events=stop_events_df,
        headways=headways_df,
        notes=notes,
    )


def compute_headways(stop_events: pd.DataFrame) -> pd.DataFrame:
    """Compute observed headways in seconds between consecutive buses per (route_id, stop_id)."""
    if stop_events.empty:
        return pd.DataFrame(
            columns=[
                "route_id",
                "stop_id",
                "trip_id",
                "vehicle_id",
                "actual_arrival",
                "headway_seconds",
                "source_type",
            ]
        )

    ordered = stop_events.copy()
    ordered["actual_arrival"] = pd.to_datetime(ordered["actual_arrival"], utc=True)
    ordered = ordered.sort_values(
        ["route_id", "stop_id", "actual_arrival"], kind="mergesort"
    ).reset_index(drop=True)

    prev_ts = ordered.groupby(["route_id", "stop_id"])["actual_arrival"].shift(1)
    ordered["headway_seconds"] = (ordered["actual_arrival"] - prev_ts).dt.total_seconds()
    valid = ordered[ordered["headway_seconds"].notna() & (ordered["headway_seconds"] > 0)].copy()

    return valid[
        [
            "route_id",
            "stop_id",
            "trip_id",
            "vehicle_id",
            "actual_arrival",
            "headway_seconds",
            "source_type",
        ]
    ].reset_index(drop=True)
