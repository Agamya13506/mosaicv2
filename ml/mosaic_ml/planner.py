"""Multimodal Delhi journey planner (Bus + Metro + Walk) with Model A uncertainty (§9)."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from mosaic_ml.arrival_model import ArrivalModelBundle
from mosaic_ml.contracts import ProvenanceLabel
from mosaic_ml.matching import haversine_meters, parse_gtfs_time_seconds

WALK_SPEED_MPS = 1.25  # ~4.5 km/h urban walking speed
MAX_WALK_TRANSFER_M = 650.0


@dataclass(frozen=True, slots=True)
class PlannerNetwork:
    """In-memory indexed Delhi static GTFS network (Bus + Metro) for fast routing."""

    stops: pd.DataFrame  # stop_id, stop_name, stop_lat, stop_lon, mode
    stop_coords: dict[str, tuple[float, float, str, str]]  # stop_id -> (lat, lon, name, mode)
    route_stops: dict[str, list[str]]  # route_id -> ordered stop_ids
    route_meta: dict[str, dict[str, str]]  # route_id -> {short_name, long_name, mode}
    stop_routes: dict[str, list[str]]  # stop_id -> route_ids serving stop
    segment_sched_s: dict[tuple[str, str, str], float]  # (route_id, from_stop, to_stop) -> sec
    segment_len_m: dict[tuple[str, str, str], float]  # (route_id, from_stop, to_stop) -> meters
    route_headway_s: dict[str, float]  # route_id -> typical scheduled headway seconds
    walk_neighbors: dict[str, list[tuple[str, float]]]  # stop_id -> [(neighbor_stop_id, walk_sec)]
    station_lifts: dict[str, dict[str, Any]] = field(default_factory=dict)  # normalized station name -> {has_lift, lift_count, transfer_s}


def load_planner_network(gtfs_processed_root: str | Path) -> PlannerNetwork:
    """Load processed Delhi Bus (mdb-3666) + Metro (mdb-3668) Parquet files into routing index."""
    root = Path(gtfs_processed_root)
    stops_frames: list[pd.DataFrame] = []
    routes_frames: list[pd.DataFrame] = []
    trips_frames: list[pd.DataFrame] = []
    seg_frames: list[pd.DataFrame] = []

    for feed_id, mode in [("mdb-3668-202611231654", "metro"), ("mdb-3666-202611231654", "bus")]:
        fdir = root / feed_id
        if not fdir.exists():
            continue
        if (fdir / "stops.parquet").exists():
            s = pd.read_parquet(fdir / "stops.parquet")
            s = s[["stop_id", "stop_name", "stop_lat", "stop_lon"]].copy()
            s["stop_id"] = mode + ":" + s["stop_id"].astype(str)
            s["mode"] = mode
            stops_frames.append(s)
        if (fdir / "routes.parquet").exists():
            r = pd.read_parquet(fdir / "routes.parquet")
            r["route_id"] = mode + ":" + r["route_id"].astype(str)
            r["mode"] = mode
            routes_frames.append(r)
        if (fdir / "trips.parquet").exists():
            t = pd.read_parquet(fdir / "trips.parquet", columns=["route_id", "trip_id"])
            t["route_id"] = mode + ":" + t["route_id"].astype(str)
            trips_frames.append(t)
        if (fdir / "segments_scheduled.parquet").exists():
            seg = pd.read_parquet(fdir / "segments_scheduled.parquet")
            seg["route_id"] = mode + ":" + seg["route_id"].astype(str)
            seg["from_stop_id"] = mode + ":" + seg["from_stop_id"].astype(str)
            seg["to_stop_id"] = mode + ":" + seg["to_stop_id"].astype(str)
            seg["mode"] = mode
            seg_frames.append(seg)

    if not stops_frames or not seg_frames:
        raise FileNotFoundError(f"Processed Delhi GTFS tables missing under {root}")

    stops_df = pd.concat(stops_frames, ignore_index=True).drop_duplicates("stop_id")
    stop_coords: dict[str, tuple[float, float, str, str]] = {
        str(r["stop_id"]): (
            float(r["stop_lat"]),
            float(r["stop_lon"]),
            str(r["stop_name"]),
            str(r["mode"]),
        )
        for _, r in stops_df.iterrows()
        if pd.notna(r["stop_lat"]) and pd.notna(r["stop_lon"])
    }

    route_meta: dict[str, dict[str, str]] = {}
    if routes_frames:
        routes_df = pd.concat(routes_frames, ignore_index=True).drop_duplicates("route_id")
        for _, r in routes_df.iterrows():
            route_meta[str(r["route_id"])] = {
                "short_name": str(r.get("route_short_name") or r["route_id"]),
                "long_name": str(r.get("route_long_name") or ""),
                "mode": str(r["mode"]),
            }

    segs_df = pd.concat(seg_frames, ignore_index=True)
    route_stops: dict[str, list[str]] = {}
    stop_routes: dict[str, list[str]] = {}
    segment_sched_s: dict[tuple[str, str, str], float] = {}
    segment_len_m: dict[tuple[str, str, str], float] = {}

    for rid, grp in segs_df.groupby("route_id", sort=False):
        rid_s = str(rid)
        ordered_stops: list[str] = []
        seen_s: set[str] = set()
        for _, row in grp.iterrows():
            u = str(row["from_stop_id"])
            v = str(row["to_stop_id"])
            dur = float(row["scheduled_run_time_s"]) if pd.notna(row["scheduled_run_time_s"]) and row["scheduled_run_time_s"] > 0 else 120.0
            dist = float(row["length_m"]) if pd.notna(row["length_m"]) and row["length_m"] > 0 else 450.0
            segment_sched_s[(rid_s, u, v)] = dur
            segment_len_m[(rid_s, u, v)] = dist
            for node in (u, v):
                if node not in seen_s:
                    seen_s.add(node)
                    ordered_stops.append(node)
                stop_routes.setdefault(node, [])
                if rid_s not in stop_routes[node]:
                    stop_routes[node].append(rid_s)
        route_stops[rid_s] = ordered_stops

    route_headway_s: dict[str, float] = {}
    if trips_frames:
        trips_df = pd.concat(trips_frames, ignore_index=True)
        parts = trips_df["trip_id"].astype(str).str.extract(r"_(\d{2})_(\d{2})$")
        trips_df["_min"] = pd.to_numeric(parts[0], errors="coerce") * 60 + pd.to_numeric(parts[1], errors="coerce")
        for rid, grp in trips_df.dropna(subset=["_min"]).groupby("route_id"):
            mins = grp["_min"].sort_values().drop_duplicates()
            if len(mins) >= 2:
                diffs = (mins.diff().dropna() * 60.0)
                diffs = diffs[(diffs > 60.0) & (diffs <= 7200.0)]
                if not diffs.empty:
                    route_headway_s[str(rid)] = float(diffs.median())

    # Spatial grid for fast walk-transfer lookup (~0.006 deg ~ 650m cells)
    grid: dict[tuple[int, int], list[str]] = {}
    for sid, (lat, lon, _, _) in stop_coords.items():
        cell = (int(lat / 0.006), int(lon / 0.006))
        grid.setdefault(cell, []).append(sid)

    walk_neighbors: dict[str, list[tuple[str, float]]] = {}
    for sid, (lat, lon, _, _) in stop_coords.items():
        cx, cy = int(lat / 0.006), int(lon / 0.006)
        cand_ids: list[str] = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                cand_ids.extend(grid.get((cx + dx, cy + dy), []))
        if len(cand_ids) <= 1:
            continue
        c_lats = np.array([stop_coords[c][0] for c in cand_ids], dtype=float)
        c_lons = np.array([stop_coords[c][1] for c in cand_ids], dtype=float)
        dists = haversine_meters(lat, lon, c_lats, c_lons)
        near: list[tuple[str, float]] = []
        for c_id, d in zip(cand_ids, dists):
            if c_id != sid and d <= MAX_WALK_TRANSFER_M:
                near.append((c_id, round(float(d) / WALK_SPEED_MPS, 1)))
        near.sort(key=lambda x: x[1])
        if near:
            walk_neighbors[sid] = near[:8]

    station_lifts: dict[str, dict[str, Any]] = {}
    pw_dir = root / "mdb-3667-202611231654"
    if (pw_dir / "pathways.parquet").exists() and (pw_dir / "stops.parquet").exists():
        pw_stops = pd.read_parquet(pw_dir / "stops.parquet")
        pw_edges = pd.read_parquet(pw_dir / "pathways.parquet")
        # Map station name/parent -> lift pathways (pathway_mode == 5 is elevator in GTFS Pathways)
        lifts = pw_edges[pd.to_numeric(pw_edges["pathway_mode"], errors="coerce") == 5]
        lift_stops = set(lifts["from_stop_id"].astype(str)) | set(lifts["to_stop_id"].astype(str))
        stations = pw_stops[pw_stops["location_type"].astype(str) == "1"]
        for _, st in stations.iterrows():
            sname = str(st["stop_name"]).strip().lower()
            pid = str(st["stop_id"])
            children = set(pw_stops[pw_stops["parent_station"].astype(str) == pid]["stop_id"].astype(str))
            lift_count = len(children & lift_stops)
            avg_t = float(pd.to_numeric(pw_edges[pw_edges["from_stop_id"].astype(str).isin(children)]["traversal_time"], errors="coerce").median() or 45.0)
            station_lifts[sname] = {
                "has_lift": lift_count > 0,
                "lift_count": lift_count,
                "transfer_s": round(avg_t, 1),
            }

    return PlannerNetwork(
        stops=stops_df,
        stop_coords=stop_coords,
        route_stops=route_stops,
        route_meta=route_meta,
        stop_routes=stop_routes,
        segment_sched_s=segment_sched_s,
        segment_len_m=segment_len_m,
        route_headway_s=route_headway_s,
        walk_neighbors=walk_neighbors,
        station_lifts=station_lifts,
    )


def _walk_seconds(net: PlannerNetwork, a: str, b: str) -> float:
    lat1, lon1, _, _ = net.stop_coords[a]
    lat2, lon2, _, _ = net.stop_coords[b]
    d = float(haversine_meters(lat1, lon1, lat2, lon2))
    return round(d / WALK_SPEED_MPS, 1), round(d, 1)  # type: ignore[return-value]


def _nearest_stops(net: PlannerNetwork, lat: float, lon: float, limit: int = 12) -> list[tuple[str, float]]:
    sids = list(net.stop_coords.keys())
    lats = np.array([net.stop_coords[s][0] for s in sids], dtype=float)
    lons = np.array([net.stop_coords[s][1] for s in sids], dtype=float)
    dists = haversine_meters(lat, lon, lats, lons)
    order = np.argsort(dists)
    picks: list[tuple[str, float]] = []
    seen: set[str] = set()
    for i in order[:limit]:
        if dists[i] <= 2200.0:
            picks.append((sids[i], float(dists[i])))
            seen.add(sids[i])
    # Always include nearby Metro stations (within 2.8 km) so denser bus stops do not crowd them out
    metro_added = 0
    for i in order:
        sid = sids[i]
        if dists[i] > 2800.0:
            break
        if net.stop_coords[sid][3] == "metro" and sid not in seen:
            picks.append((sid, float(dists[i])))
            seen.add(sid)
            metro_added += 1
            if metro_added >= 4:
                break
    return picks


def _predict_bus_leg(
    net: PlannerNetwork,
    route_id: str,
    stops_slice: list[str],
    depart_ts: pd.Timestamp,
    arrival_bundle: ArrivalModelBundle | None,
) -> tuple[float, float, float, bool, str]:
    """Return (p10_s, p50_s, p90_s, has_live_model, source_type)."""
    raw_rid = route_id.split(":", 1)[1] if ":" in route_id else route_id
    sched_sum = 0.0
    dist_sum = 0.0
    for u, v in zip(stops_slice[:-1], stops_slice[1:]):
        sched_sum += net.segment_sched_s.get((route_id, u, v), 120.0)
        dist_sum += net.segment_len_m.get((route_id, u, v), 450.0)

    mode = net.route_meta.get(route_id, {}).get("mode", "bus")
    if mode != "bus" or arrival_bundle is None:
        return sched_sum, sched_sum, sched_sum, False, "scheduled"

    # Check if Model A has route-specific coverage
    has_route_cov = raw_rid in arrival_bundle.median_baseline.route_medians_
    if not has_route_cov:
        return sched_sum, sched_sum, sched_sum, False, "scheduled"

    # Aggregate Model A segment predictions across the leg
    rows = []
    cur_t = depart_ts
    for idx, (u, v) in enumerate(zip(stops_slice[:-1], stops_slice[1:])):
        raw_u = u.split(":", 1)[1] if ":" in u else u
        raw_v = v.split(":", 1)[1] if ":" in v else v
        seg_d = net.segment_len_m.get((route_id, u, v), 450.0)
        seg_sched = net.segment_sched_s.get((route_id, u, v), 120.0)
        rows.append(
            {
                "observed_at": cur_t,
                "route_id": raw_rid,
                "from_stop_id": raw_u,
                "to_stop_id": raw_v,
                "distance_remaining_m": seg_d,
                "stop_seq": idx + 1,
                "stops_remaining": max(1, len(stops_slice) - 1 - idx),
                "current_speed_kmh": 18.0,
                "recent_speed_kmh": 18.0,
                "time_since_last_stop_s": 60.0,
                "prev_segment_run_time_s": seg_sched,
                "recent_headway_s": net.route_headway_s.get(route_id, 900.0),
                "scheduled_run_time_s": seg_sched,
            }
        )
        cur_t = cur_t + pd.Timedelta(seconds=seg_sched)

    preds = arrival_bundle.predict_frame(pd.DataFrame(rows))
    p50 = float(preds["p50_s"].sum())
    # Combine per-segment variance under independence: sqrt(sum(half_width^2))
    low_hw = np.maximum(0.0, preds["p50_s"] - preds["p10_s"])
    high_hw = np.maximum(0.0, preds["p90_s"] - preds["p50_s"])
    p10 = max(0.0, p50 - float(np.sqrt(np.sum(low_hw ** 2))))
    p90 = p50 + float(np.sqrt(np.sum(high_hw ** 2)))
    return round(p10, 1), round(p50, 1), round(p90, 1), True, "predicted"


def _monte_carlo_transfer_prob(
    leg1_p10: float,
    leg1_p50: float,
    leg1_p90: float,
    buffer_s: float,
    *,
    n_samples: int = 1000,
    seed: int = 42,
) -> float:
    """Monte Carlo transfer success probability assuming independent normal-approx leg errors (§6.5)."""
    rng = np.random.default_rng(seed)
    sigma = max(15.0, (leg1_p90 - leg1_p10) / 2.563)  # P90 - P10 ~ 2.563 * sigma
    draws = rng.normal(loc=leg1_p50, scale=sigma, size=n_samples)
    # Transfer succeeds if actual arrival <= expected arrival + transfer slack
    return round(float(np.mean(draws <= leg1_p50 + buffer_s)), 4)


def plan_journeys(
    net: PlannerNetwork,
    *,
    origin_stop_id: str | None = None,
    dest_stop_id: str | None = None,
    origin_latlon: tuple[float, float] | None = None,
    dest_latlon: tuple[float, float] | None = None,
    depart_at: str | None = None,
    preset: str = "Most reliable",
    arrival_bundle: ArrivalModelBundle | None = None,
    banned_stops: set[str] | None = None,
    banned_routes: set[str] | None = None,
    penalized_routes: set[str] | None = None,
    step_free: bool = False,
    travel_mode: str = "public",
    max_candidates: int = 8,
) -> dict[str, Any]:
    """Generate and rank multimodal (bus + metro + walk + personal/park-and-ride) itineraries (§9.1–§9.3)."""
    banned_s = banned_stops or set()
    banned_r = banned_routes or set()
    soft_r = penalized_routes or set()
    mode_choice = travel_mode if travel_mode in {"public", "personal", "mixed"} else "public"
    depart_ts = pd.Timestamp(depart_at, tz="Asia/Kolkata") if depart_at else pd.Timestamp.now(tz="Asia/Kolkata")
    if depart_ts.tzinfo is None:
        depart_ts = depart_ts.tz_localize("Asia/Kolkata")
    depart_utc = depart_ts.tz_convert("UTC")

    orig_pt: tuple[float, float] | None = (
        (float(origin_latlon[0]), float(origin_latlon[1]))
        if origin_latlon
        else (
            (net.stop_coords[origin_stop_id][0], net.stop_coords[origin_stop_id][1])
            if origin_stop_id and origin_stop_id in net.stop_coords
            else None
        )
    )
    dest_pt: tuple[float, float] | None = (
        (float(dest_latlon[0]), float(dest_latlon[1]))
        if dest_latlon
        else (
            (net.stop_coords[dest_stop_id][0], net.stop_coords[dest_stop_id][1])
            if dest_stop_id and dest_stop_id in net.stop_coords
            else None
        )
    )
    orig_label = net.stop_coords[origin_stop_id][2] if origin_stop_id and origin_stop_id in net.stop_coords else "Starting point"
    dest_label = net.stop_coords[dest_stop_id][2] if dest_stop_id and dest_stop_id in net.stop_coords else "Destination"

    def _build_drive_leg(
        from_name: str,
        to_name: str,
        lat1: float,
        lon1: float,
        lat2: float,
        lon2: float,
        *,
        parking_s: float = 180.0,
        is_park_and_ride: bool = False,
    ) -> dict[str, Any]:
        straight_m = float(haversine_meters(lat1, lon1, lat2, lon2))
        road_m = max(400.0, straight_m * 1.28)
        h = depart_ts.hour
        if (7 <= h <= 10) or (17 <= h <= 20):
            v_med, v_fast, v_slow = 20.0, 26.5, 14.5
        elif 11 <= h <= 16:
            v_med, v_fast, v_slow = 25.0, 31.5, 19.0
        else:
            v_med, v_fast, v_slow = 31.0, 38.0, 25.0
        drive_p50 = road_m / (v_med / 3.6) + parking_s
        drive_p10 = road_m / (v_fast / 3.6) + parking_s * 0.7
        drive_p90 = road_m / (v_slow / 3.6) + parking_s * 1.35
        km = round(road_m / 1000.0, 1)
        # Interpolate intermediate coordinates so the animated map loop glides smoothly along the drive leg
        pts = [
            [round(lon1 + (lon2 - lon1) * (k / 5.0), 5), round(lat1 + (lat2 - lat1) * (k / 5.0), 5)]
            for k in range(6)
        ]
        fare_inr = round(max(20.0, km * 8.0 + (30.0 if is_park_and_ride else 0.0)))
        return {
            "mode": "drive",
            "route_id": "drive",
            "route_name": f"{'Drive to Metro/Hub' if is_park_and_ride else 'Personal vehicle'} ({km} km)",
            "from_stop_id": "drive_start",
            "from_stop_name": from_name,
            "to_stop_id": "drive_end",
            "to_stop_name": to_name,
            "stops_count": 0,
            "drive_km": km,
            "est_fare_inr": int(fare_inr),
            "coordinates": pts,
            "stops": [],
            "step_free_lifts": True,
            "accessibility_note": (
                f"Includes ~{round(parking_s / 60)} min Metro station parking/entry buffer"
                if is_park_and_ride
                else f"Includes ~{round(parking_s / 60)} min parking buffer (approx. arterial road route)"
            ),
            "p10_s": round(drive_p10, 1),
            "p50_s": round(drive_p50, 1),
            "p90_s": round(drive_p90, 1),
            "live_data": False,
            "scheduled_only": True,
            "source_type": "estimated",
        }

    orig_candidates: list[tuple[str, float]] = []
    if origin_stop_id and origin_stop_id in net.stop_coords:
        orig_candidates.append((origin_stop_id, 0.0))
        for nb, w_sec in net.walk_neighbors.get(origin_stop_id, [])[:5]:
            orig_candidates.append((nb, round(w_sec * WALK_SPEED_MPS, 1)))
    elif origin_latlon:
        orig_candidates = _nearest_stops(net, origin_latlon[0], origin_latlon[1])

    dest_candidates: list[tuple[str, float]] = []
    if dest_stop_id and dest_stop_id in net.stop_coords:
        dest_candidates.append((dest_stop_id, 0.0))
        for nb, w_sec in net.walk_neighbors.get(dest_stop_id, [])[:5]:
            dest_candidates.append((nb, round(w_sec * WALK_SPEED_MPS, 1)))
    elif dest_latlon:
        dest_candidates = _nearest_stops(net, dest_latlon[0], dest_latlon[1])

    if mode_choice == "public" and (not orig_candidates or not dest_candidates):
        return {
            "itineraries": [],
            "removed_due_to_closures": [],
            "preset": preset,
            "travel_mode": mode_choice,
            "message": "Origin or destination stop could not be resolved on the Delhi transit network.",
        }
    if mode_choice in {"personal", "mixed"} and (orig_pt is None or dest_pt is None):
        return {
            "itineraries": [],
            "removed_due_to_closures": [],
            "preset": preset,
            "travel_mode": mode_choice,
            "message": "Select an origin and destination address or stop to calculate a route.",
        }

    dest_set = {s for s, _ in dest_candidates}
    dest_walk_map = dict(dest_candidates)
    raw_candidates: list[dict[str, Any]] = []
    removed_closures: list[dict[str, str]] = []

    def _estimate_fare_inr(mode: str, dist_m: float, stops_count: int) -> int:
        if mode == "walk":
            return 0
        if mode == "metro":
            if dist_m <= 2000:
                return 10
            if dist_m <= 5000:
                return 20
            if dist_m <= 12000:
                return 30
            if dist_m <= 21000:
                return 40
            if dist_m <= 32000:
                return 50
            return 60
        # Delhi DTC/Cluster bus slab (INR 10 - 25)
        if dist_m <= 4000 and stops_count <= 5:
            return 10
        if dist_m <= 8000:
            return 15
        if dist_m <= 14000:
            return 20
        return 25

    def _walk_leg(from_name: str, to_name: str, pt_a: list[float], pt_b: list[float], dist_m: float) -> dict[str, Any]:
        walk_sec = round(dist_m / WALK_SPEED_MPS, 1)
        return {
            "mode": "walk",
            "route_id": "walk",
            "route_name": f"{round(dist_m)} m",
            "from_stop_id": "walk_start",
            "from_stop_name": from_name,
            "to_stop_id": "walk_end",
            "to_stop_name": to_name,
            "stops_count": 0,
            "walk_m": round(dist_m, 1),
            "est_fare_inr": 0,
            "coordinates": [pt_a, pt_b],
            "stops": [],
            "step_free_lifts": None,
            "accessibility_note": None,
            "p10_s": round(walk_sec * 0.85, 1),
            "p50_s": walk_sec,
            "p90_s": round(walk_sec * 1.2, 1),
            "live_data": False,
            "scheduled_only": True,
            "source_type": "estimated",
        }

    def _assemble_legs(
        transit_legs: list[dict[str, Any]],
        o_stop: str,
        o_walk_m: float,
        transfer_walks: list[tuple[str, str, float]],
        d_stop: str,
        d_walk_m: float,
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if o_walk_m >= 60.0 and o_stop in net.stop_coords:
            s_lat, s_lon, s_name, _ = net.stop_coords[o_stop]
            pt_a = [round(origin_latlon[1], 5), round(origin_latlon[0], 5)] if origin_latlon else [
                round(net.stop_coords[orig_candidates[0][0]][1], 5),
                round(net.stop_coords[orig_candidates[0][0]][0], 5),
            ]
            out.append(_walk_leg("Starting point", s_name, pt_a, [round(s_lon, 5), round(s_lat, 5)], o_walk_m))
        for idx, leg in enumerate(transit_legs):
            out.append(leg)
            if idx < len(transfer_walks):
                from_s, to_s, xw = transfer_walks[idx]
                if xw >= 60.0 and from_s in net.stop_coords and to_s in net.stop_coords:
                    a_lat, a_lon, a_name, _ = net.stop_coords[from_s]
                    b_lat, b_lon, b_name, _ = net.stop_coords[to_s]
                    out.append(_walk_leg(a_name, b_name, [round(a_lon, 5), round(a_lat, 5)], [round(b_lon, 5), round(b_lat, 5)], xw))
        if d_walk_m >= 60.0 and d_stop in net.stop_coords:
            d_lat, d_lon, d_name, _ = net.stop_coords[d_stop]
            pt_b = [round(dest_latlon[1], 5), round(dest_latlon[0], 5)] if dest_latlon else [
                round(net.stop_coords[dest_candidates[0][0]][1], 5),
                round(net.stop_coords[dest_candidates[0][0]][0], 5),
            ]
            out.append(_walk_leg(d_name, "Destination", [round(d_lon, 5), round(d_lat, 5)], pt_b, d_walk_m))
        return out

    def _build_leg(rid: str, sub_stops: list[str], cur_t: pd.Timestamp) -> tuple[dict[str, Any], float, float, float]:
        p10, p50, p90, live, src = _predict_bus_leg(net, rid, sub_stops, cur_t, arrival_bundle)
        meta = net.route_meta.get(rid, {"short_name": rid, "long_name": "", "mode": "bus"})
        from_s, to_s = sub_stops[0], sub_stops[-1]
        from_name = net.stop_coords[from_s][2]
        to_name = net.stop_coords[to_s][2]
        coords = [[round(net.stop_coords[s][1], 5), round(net.stop_coords[s][0], 5)] for s in sub_stops if s in net.stop_coords]
        stop_pts = [
            {
                "stop_id": s,
                "stop_name": net.stop_coords[s][2],
                "lat": round(net.stop_coords[s][0], 5),
                "lon": round(net.stop_coords[s][1], 5),
            }
            for s in sub_stops
            if s in net.stop_coords
        ]
        acc_from = net.station_lifts.get(from_name.strip().lower()) if meta["mode"] == "metro" else None
        acc_to = net.station_lifts.get(to_name.strip().lower()) if meta["mode"] == "metro" else None
        has_lifts = bool((acc_from and acc_from["has_lift"]) and (acc_to and acc_to["has_lift"])) if meta["mode"] == "metro" else None
        dist_m = sum(net.segment_len_m.get((rid, u, v), 450.0) for u, v in zip(sub_stops[:-1], sub_stops[1:]))
        leg_obj = {
            "mode": meta["mode"],
            "route_id": rid,
            "route_name": meta["short_name"],
            "from_stop_id": from_s,
            "from_stop_name": from_name,
            "to_stop_id": to_s,
            "to_stop_name": to_name,
            "stops_count": len(sub_stops),
            "est_fare_inr": _estimate_fare_inr(meta["mode"], dist_m, len(sub_stops)),
            "coordinates": coords,
            "stops": stop_pts,
            "step_free_lifts": has_lifts,
            "accessibility_note": (
                "Station lifts mapped (DMRC Pathways)"
                if has_lifts
                else ("No lift pathway recorded at one or both stations" if meta["mode"] == "metro" and net.station_lifts else None)
            ),
            "p10_s": p10,
            "p50_s": p50,
            "p90_s": p90,
            "live_data": live,
            "scheduled_only": not live,
            "source_type": src,
        }
        return leg_obj, p10, p50, p90

    # 0) Personal vehicle route (for mode='personal' or as benchmark inside mode='mixed')
    if mode_choice in {"personal", "mixed"} and orig_pt is not None and dest_pt is not None:
        d_leg = _build_drive_leg(orig_label, dest_label, orig_pt[0], orig_pt[1], dest_pt[0], dest_pt[1], parking_s=180.0, is_park_and_ride=False)
        raw_candidates.append(
            {
                "legs": [d_leg],
                "transfers": 0,
                "walk_m": 0.0,
                "walk_s": 0.0,
                "wait_s": 0.0,
                "p10_s": d_leg["p10_s"],
                "p50_s": d_leg["p50_s"],
                "p90_s": d_leg["p90_s"],
                "transfer_probabilities": [],
                "overall_success_prob": 0.92,
                "soft_penalty": 0.0,
                "mode_badge": "Personal vehicle (direct)",
            }
        )

    # M) Mixed Mode (Park & Ride: personal vehicle to optimal Metro/transit hub + transit to destination)
    if mode_choice == "mixed" and orig_pt is not None and dest_candidates:
        sids = list(net.stop_coords.keys())
        lats = np.array([net.stop_coords[s][0] for s in sids], dtype=float)
        lons = np.array([net.stop_coords[s][1] for s in sids], dtype=float)
        dists = haversine_meters(orig_pt[0], orig_pt[1], lats, lons)
        order = np.argsort(dists)
        hub_candidates: list[tuple[str, float]] = []
        bus_hubs = 0
        for idx in order:
            d_m = float(dists[idx])
            if d_m < 600.0 or d_m > 12000.0:
                continue
            sid = sids[idx]
            if sid in banned_s:
                continue
            if sid.startswith("metro:"):
                hub_candidates.append((sid, d_m))
            elif bus_hubs < 4:
                hub_candidates.append((sid, d_m))
                bus_hubs += 1
            if len(hub_candidates) >= 14:
                break

        for h_stop, h_dist_m in hub_candidates:
            h_lat, h_lon, h_name, _ = net.stop_coords[h_stop]
            d_leg = _build_drive_leg(
                orig_label,
                h_name,
                orig_pt[0],
                orig_pt[1],
                h_lat,
                h_lon,
                parking_s=240.0,
                is_park_and_ride=True,
            )
            # Direct transit from Park & Ride station to destination
            for rid in sorted(net.stop_routes.get(h_stop, []), key=lambda r: 0 if r.startswith("metro:") else 1):
                seq = net.route_stops.get(rid, [])
                if h_stop not in seq:
                    continue
                i = seq.index(h_stop)
                for d_stop in dest_set:
                    if d_stop in seq[i + 1 :]:
                        j = seq.index(d_stop)
                        sub = seq[i : j + 1]
                        if rid in banned_r or any(s in banned_s for s in sub):
                            removed_closures.append({"route_id": rid, "reason": "Park & Ride leg excluded by closure override."})
                            continue
                        wait_s = min(600.0, net.route_headway_s.get(rid, 360.0 if rid.startswith("metro:") else 600.0) / 2.0)
                        t_leg, l10, l50, l90 = _build_leg(rid, sub, depart_utc + pd.Timedelta(seconds=d_leg["p50_s"] + wait_s))
                        d_walk_m = dest_walk_map.get(d_stop, 0.0)
                        d_walk_s = round(d_walk_m / WALK_SPEED_MPS, 1)
                        legs_list = [d_leg] + _assemble_legs([t_leg], h_stop, 0.0, [], d_stop, d_walk_m)
                        raw_candidates.append(
                            {
                                "legs": legs_list,
                                "transfers": 1,
                                "walk_m": round(d_walk_m, 1),
                                "walk_s": d_walk_s,
                                "wait_s": round(wait_s, 1),
                                "p10_s": round(d_leg["p10_s"] + d_walk_s + wait_s + l10, 1),
                                "p50_s": round(d_leg["p50_s"] + d_walk_s + wait_s + l50, 1),
                                "p90_s": round(d_leg["p90_s"] + d_walk_s + wait_s + l90, 1),
                                "transfer_probabilities": [0.95 if rid.startswith("metro:") else 0.88],
                                "overall_success_prob": 0.95 if rid.startswith("metro:") else 0.88,
                                "soft_penalty": 300.0 if rid in soft_r else 0.0,
                                "mode_badge": f"Park & Ride via {h_name}",
                            }
                        )

    # 1) Direct 0-transfer candidates across origin & dest stop neighborhoods
    if mode_choice in {"public", "mixed"}:
      for o_stop, o_walk_m in orig_candidates[:6]:
        for rid in net.stop_routes.get(o_stop, []):
            seq = net.route_stops.get(rid, [])
            if o_stop not in seq:
                continue
            i = seq.index(o_stop)
            for d_stop in dest_set:
                if d_stop in seq[i + 1 :]:
                    j = seq.index(d_stop)
                    sub = seq[i : j + 1]
                    if rid in banned_r or any(s in banned_s for s in sub):
                        removed_closures.append({"route_id": rid, "reason": "Excluded by active closure override."})
                        continue
                    wait_s = min(900.0, net.route_headway_s.get(rid, 600.0) / 2.0)
                    leg, p10, p50, p90 = _build_leg(rid, sub, depart_utc + pd.Timedelta(seconds=wait_s))
                    d_walk_m = dest_walk_map.get(d_stop, 0.0)
                    walk_m = o_walk_m + d_walk_m
                    walk_s = round(walk_m / WALK_SPEED_MPS, 1)
                    raw_candidates.append(
                        {
                            "legs": _assemble_legs([leg], o_stop, o_walk_m, [], d_stop, d_walk_m),
                            "transfers": 0,
                            "walk_m": round(walk_m, 1),
                            "walk_s": walk_s,
                            "wait_s": round(wait_s, 1),
                            "p10_s": round(walk_s + wait_s + p10, 1),
                            "p50_s": round(walk_s + wait_s + p50, 1),
                            "p90_s": round(walk_s + wait_s + p90, 1),
                            "transfer_probabilities": [],
                            "overall_success_prob": 0.98 if leg["live_data"] else 0.90,
                            "soft_penalty": 300.0 if rid in soft_r else 0.0,
                        }
                    )

    # 2) 1-transfer candidates (bus->bus, bus->metro, metro->bus, metro->metro)
    if mode_choice in {"public", "mixed"} and len(raw_candidates) < max_candidates:
        for o_stop, o_walk_m in orig_candidates[:8]:
            for r1 in sorted(net.stop_routes.get(o_stop, []), key=lambda r: 0 if r.startswith("metro:") else 1)[:25]:
                seq1 = net.route_stops.get(r1, [])
                if o_stop not in seq1:
                    continue
                i1 = seq1.index(o_stop)
                for mid in seq1[i1 + 1 :]:
                    if mid in banned_s:
                        continue
                    xfer_options: list[tuple[str, float, float]] = [(mid, 0.0, 0.0)]
                    for nb, w_sec in net.walk_neighbors.get(mid, [])[:5]:
                        if nb in banned_s:
                            removed_closures.append({"route_id": f"{r1}->{nb}", "reason": f"Transfer stop {nb} excluded by active closure override."})
                        else:
                            xfer_options.append((nb, w_sec, round(w_sec * WALK_SPEED_MPS, 1)))
                    for x_stop, x_walk_s, x_walk_m in xfer_options:
                        for r2 in sorted(net.stop_routes.get(x_stop, []), key=lambda r: 0 if r.startswith("metro:") else 1)[:20]:
                            if r2 == r1:
                                continue
                            seq2 = net.route_stops.get(r2, [])
                            if x_stop not in seq2:
                                continue
                            i2 = seq2.index(x_stop)
                            for d_stop in dest_set:
                                if d_stop in seq2[i2 + 1 :]:
                                    j2 = seq2.index(d_stop)
                                    sub1 = seq1[i1 : seq1.index(mid) + 1]
                                    sub2 = seq2[i2 : j2 + 1]
                                    if r1 in banned_r or r2 in banned_r or any(s in banned_s for s in sub1 + sub2):
                                        removed_closures.append({"route_id": f"{r1}->{r2}", "reason": "Excluded by active closure override."})
                                        continue
                                    wait1 = min(900.0, net.route_headway_s.get(r1, 600.0) / 2.0)
                                    wait2 = min(900.0, net.route_headway_s.get(r2, 600.0) / 2.0)
                                    leg1, l1_10, l1_50, l1_90 = _build_leg(r1, sub1, depart_utc + pd.Timedelta(seconds=wait1))
                                    leg2, l2_10, l2_50, l2_90 = _build_leg(r2, sub2, depart_utc + pd.Timedelta(seconds=wait1 + l1_50 + x_walk_s + wait2))
                                    slack = max(120.0, wait2)
                                    t_prob = _monte_carlo_transfer_prob(l1_10, l1_50, l1_90, slack)
                                    d_walk_m = dest_walk_map.get(d_stop, 0.0)
                                    walk_m = o_walk_m + x_walk_m + d_walk_m
                                    walk_s = round(walk_m / WALK_SPEED_MPS, 1)
                                    raw_candidates.append(
                                        {
                                            "legs": _assemble_legs([leg1, leg2], o_stop, o_walk_m, [(mid, x_stop, x_walk_m)], d_stop, d_walk_m),
                                            "transfers": 1,
                                            "walk_m": round(walk_m, 1),
                                            "walk_s": walk_s,
                                            "wait_s": round(wait1 + wait2, 1),
                                            "p10_s": round(walk_s + wait1 + wait2 + l1_10 + l2_10, 1),
                                            "p50_s": round(walk_s + wait1 + wait2 + l1_50 + l2_50, 1),
                                            "p90_s": round(walk_s + wait1 + wait2 + l1_90 + l2_90, 1),
                                            "transfer_probabilities": [t_prob],
                                            "overall_success_prob": t_prob,
                                            "soft_penalty": (300.0 if r1 in soft_r else 0.0) + (300.0 if r2 in soft_r else 0.0),
                                        }
                                    )
                                    if len(raw_candidates) >= max_candidates * 4:
                                        break
                            if len(raw_candidates) >= max_candidates * 4:
                                break
                    if len(raw_candidates) >= max_candidates * 4:
                        break
                if len(raw_candidates) >= max_candidates * 4:
                    break

    # 3) 2-transfer fallback when 0/1-transfer returned few itineraries (e.g. Metro->Metro->Metro or Bus->Metro->Bus)
    if mode_choice in {"public", "mixed"} and len(raw_candidates) < 2:
        # Build quick hub routes reachable from destination
        dest_reaching: list[tuple[str, str, str, float]] = []
        for d_stop, d_walk_m in dest_candidates[:3]:
            for r3 in net.stop_routes.get(d_stop, [])[:12]:
                seq3 = net.route_stops.get(r3, [])
                if d_stop not in seq3:
                    continue
                j3 = seq3.index(d_stop)
                for h2 in seq3[:j3]:
                    if h2 not in banned_s:
                        dest_reaching.append((h2, r3, d_stop, d_walk_m))
        dest_hub_map: dict[str, list[tuple[str, str, float]]] = {}
        for h2, r3, d_stop, dw in dest_reaching:
            dest_hub_map.setdefault(h2, []).append((r3, d_stop, dw))

        for o_stop, o_walk_m in orig_candidates[:2]:
            for r1 in net.stop_routes.get(o_stop, [])[:12]:
                seq1 = net.route_stops.get(r1, [])
                if o_stop not in seq1:
                    continue
                i1 = seq1.index(o_stop)
                for mid1 in seq1[i1 + 1 :]:
                    if mid1 in banned_s:
                        continue
                    for r2 in net.stop_routes.get(mid1, [])[:10]:
                        if r2 == r1:
                            continue
                        seq2 = net.route_stops.get(r2, [])
                        if mid1 not in seq2:
                            continue
                        i2 = seq2.index(mid1)
                        for mid2 in seq2[i2 + 1 :]:
                            if mid2 in banned_s or mid2 not in dest_hub_map:
                                continue
                            for r3, d_stop, d_walk_m in dest_hub_map[mid2][:2]:
                                if r3 == r2:
                                    continue
                                seq3 = net.route_stops.get(r3, [])
                                sub1 = seq1[i1 : seq1.index(mid1) + 1]
                                sub2 = seq2[i2 : seq2.index(mid2) + 1]
                                sub3 = seq3[seq3.index(mid2) : seq3.index(d_stop) + 1]
                                if r1 in banned_r or r2 in banned_r or r3 in banned_r or any(s in banned_s for s in sub1 + sub2 + sub3):
                                    continue
                                wait1 = min(600.0, net.route_headway_s.get(r1, 480.0) / 2.0)
                                wait2 = min(600.0, net.route_headway_s.get(r2, 480.0) / 2.0)
                                wait3 = min(600.0, net.route_headway_s.get(r3, 480.0) / 2.0)
                                leg1, l1_10, l1_50, l1_90 = _build_leg(r1, sub1, depart_utc + pd.Timedelta(seconds=wait1))
                                leg2, l2_10, l2_50, l2_90 = _build_leg(r2, sub2, depart_utc + pd.Timedelta(seconds=wait1 + l1_50 + wait2))
                                leg3, l3_10, l3_50, l3_90 = _build_leg(r3, sub3, depart_utc + pd.Timedelta(seconds=wait1 + l1_50 + wait2 + l2_50 + wait3))
                                p_t = round(_monte_carlo_transfer_prob(l1_10, l1_50, l1_90, wait2) * _monte_carlo_transfer_prob(l2_10, l2_50, l2_90, wait3), 4)
                                walk_m = o_walk_m + d_walk_m
                                walk_s = round(walk_m / WALK_SPEED_MPS, 1)
                                raw_candidates.append(
                                    {
                                        "legs": _assemble_legs([leg1, leg2, leg3], o_stop, o_walk_m, [], d_stop, d_walk_m),
                                        "transfers": 2,
                                        "walk_m": round(walk_m, 1),
                                        "walk_s": walk_s,
                                        "wait_s": round(wait1 + wait2 + wait3, 1),
                                        "p10_s": round(walk_s + wait1 + wait2 + wait3 + l1_10 + l2_10 + l3_10, 1),
                                        "p50_s": round(walk_s + wait1 + wait2 + wait3 + l1_50 + l2_50 + l3_50, 1),
                                        "p90_s": round(walk_s + wait1 + wait2 + wait3 + l1_90 + l2_90 + l3_90, 1),
                                        "transfer_probabilities": [p_t],
                                        "overall_success_prob": p_t,
                                        "soft_penalty": 0.0,
                                    }
                                )
                                if len(raw_candidates) >= max_candidates * 2:
                                    break
                            if len(raw_candidates) >= max_candidates * 2:
                                break
                        if len(raw_candidates) >= max_candidates * 2:
                            break
                    if len(raw_candidates) >= max_candidates * 2:
                        break
                if len(raw_candidates) >= max_candidates * 2:
                    break
            if len(raw_candidates) >= max_candidates * 2:
                break

    # Deduplicate by route sequence and score with transparent preset formula
    dedup: dict[str, dict[str, Any]] = {}
    for cand in raw_candidates:
        sig = "|".join(f"{l['route_id']}:{l['from_stop_id']}->{l['to_stop_id']}" for l in cand["legs"])
        if sig not in dedup or cand["p50_s"] < dedup[sig]["p50_s"]:
            dedup[sig] = cand

    ranked = list(dedup.values())
    for idx, c in enumerate(ranked):
        spread = max(0.0, c["p90_s"] - c["p50_s"])
        step_free_penalty = 0.0
        if step_free:
            # Prefer routes with verified DMRC lift access or direct surface bus
            for l in c["legs"]:
                if l["mode"] == "metro" and l.get("step_free_lifts") is False:
                    step_free_penalty += 1800.0
        if preset == "Fastest":
            score = c["p50_s"] + c["soft_penalty"] + step_free_penalty
        elif preset == "Least walking":
            score = c["walk_m"] * 2.0 + c["p50_s"] * 0.25 + c["soft_penalty"] + step_free_penalty
        else:  # Most reliable
            score = c["p50_s"] + 1.5 * spread + (1.0 - c["overall_success_prob"]) * 900.0 + c["transfers"] * 180.0 + c["soft_penalty"] + step_free_penalty
        c["score"] = round(score, 2)
        c["id"] = f"itin_{idx + 1}"
        c["est_fare_inr"] = sum(int(l.get("est_fare_inr", 0)) for l in c["legs"])
        c["arrival_p10_iso"] = (depart_ts + pd.Timedelta(seconds=c["p10_s"])).isoformat()
        c["arrival_p50_iso"] = (depart_ts + pd.Timedelta(seconds=c["p50_s"])).isoformat()
        c["arrival_p90_iso"] = (depart_ts + pd.Timedelta(seconds=c["p90_s"])).isoformat()
        c["why_ranked"] = (
            f"Preset '{preset}': median {round(c['p50_s']/60, 1)} min, "
            f"P10-P90 spread {round(spread/60, 1)} min, "
            f"transfer reliability {round(c['overall_success_prob']*100, 1)}%, "
            f"walk {round(c['walk_m'])} m."
        )
        assumptions = [
            "Transfer probabilities assume independent leg arrival-time errors (1,000 Monte Carlo draws).",
            "Metro legs and uncovered bus legs use published schedule times ('Scheduled only').",
        ]
        if any(l["mode"] == "drive" for l in c["legs"]):
            assumptions.append(
                "Personal vehicle legs estimate point-to-point road time from time-of-day Delhi arterial speeds plus a 3–4 min parking buffer (approx. road factor 1.28x)."
            )
        c["assumptions"] = assumptions
        arr_source = (
            "predicted"
            if any(l["live_data"] for l in c["legs"])
            else ("estimated" if all(l["mode"] in {"drive", "walk"} for l in c["legs"]) else "scheduled")
        )
        c["provenance"] = {
            "arrival_range": ProvenanceLabel(
                arr_source,
                "mosaic_planner_v1",
            ).source_type,
            "transfer_prob": ProvenanceLabel("estimated", "monte_carlo_1000").source_type,
        }

    ranked.sort(key=lambda x: x["score"])
    h_ist, m_ist = depart_ts.hour, depart_ts.minute
    service_warning = (
        "Late-night / early-morning departure (Delhi time): DMRC Metro typically runs ~05:30 AM – 11:15 PM IST "
        "and many bus routes run at reduced intervals. Double-check last train or bus timings before leaving."
        if (h_ist >= 23 or h_ist < 5 or (h_ist == 22 and m_ist >= 30) or (h_ist == 5 and m_ist < 30))
        else None
    )
    return {
        "preset": preset,
        "travel_mode": mode_choice,
        "depart_at": depart_ts.isoformat(),
        "service_warning": service_warning,
        "itineraries": ranked[:max_candidates],
        "removed_due_to_closures": removed_closures[:10],
        "provenance": {"source_type": "estimated", "source_id": "mosaic_raptor_rerank_v1"},
    }
