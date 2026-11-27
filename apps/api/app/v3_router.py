"""MOSAIC v3.1 Delhi real-data & ML router (/api/v1/*)."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import sys
from typing import Any

from fastapi import APIRouter, HTTPException, Query
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
ML_PKG_ROOT = REPO_ROOT / "ml"
if str(ML_PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_PKG_ROOT))

from mosaic_ml.anomaly_model import AnomalyDetector
from mosaic_ml.datasets import build_anomaly_telemetry_frame, build_arrival_training_frame
from mosaic_ml.registry import load_artifact
from mosaic_ml.reliability import compute_route_reliability

router = APIRouter(prefix="/api/v1", tags=["v3-delhi"])


def _data_root() -> Path:
    return Path(os.getenv("MOSAIC_DATA_DIR", str(REPO_ROOT / "data")))


def _artifacts_root() -> Path:
    return Path(os.getenv("ARTIFACTS_DIR", str(REPO_ROOT / "artifacts")))


def _latest_matched_dir() -> Path | None:
    matched_root = _data_root() / "processed" / "matched"
    latest = matched_root / "latest"
    if (latest / "stop_events.parquet").exists():
        return latest
    if matched_root.exists():
        dirs = sorted(p for p in matched_root.iterdir() if p.is_dir() and (p / "stop_events.parquet").exists())
        if dirs:
            return dirs[-1]
    return None


def _latest_positions_files(n: int = 4) -> list[Path]:
    vp_root = _data_root() / "raw" / "vehicle_positions"
    if not vp_root.exists():
        return []
    files = sorted(vp_root.rglob("positions_*.parquet"))
    return files[-n:] if files else []


def _latest_positions_file() -> Path | None:
    files = _latest_positions_files(1)
    return files[-1] if files else None


def load_registry_summary() -> dict[str, Any] | None:
    summary_path = _artifacts_root() / "registry_summary.json"
    if not summary_path.exists():
        return None
    return json.loads(summary_path.read_text(encoding="utf-8"))


def resolve_artifact_path(model_name: str, preferred_version: str | None = None) -> Path | None:
    """Resolve `model.joblib` for a model family, falling back when continual retraining updates Model A."""
    base = _artifacts_root() / model_name
    if preferred_version:
        cand = base / preferred_version / "model.joblib"
        if cand.exists():
            return cand
    prelim = base / "preliminary_v1" / "model.joblib"
    if prelim.exists():
        return prelim
    if base.exists():
        candidates = sorted(base.glob("*/model.joblib"), key=lambda p: p.stat().st_mtime, reverse=True)
        if candidates:
            return candidates[0]
    return None


@router.get("/data/status")
def data_status() -> dict[str, Any]:
    """Collector health, archived days, and matching coverage summary."""
    raw = _data_root() / "raw"
    health_path = raw / "collector_health.json"
    health = json.loads(health_path.read_text(encoding="utf-8")) if health_path.exists() else None

    vp_root = raw / "vehicle_positions"
    days_archived = (
        sorted(p.name for p in vp_root.iterdir() if p.is_dir())
        if vp_root.exists()
        else []
    )
    matched_dir = _latest_matched_dir()
    validation = None
    if matched_dir and (matched_dir / "validation_report.json").exists():
        validation = json.loads((matched_dir / "validation_report.json").read_text(encoding="utf-8"))

    return {
        "collector": health,
        "days_archived": days_archived,
        "matching": validation,
        "provenance": {"source_type": "observed", "source_id": "otd_gtfs_rt"},
    }


@router.get("/stops/search")
def search_stops(q: str = Query(min_length=1, max_length=100), limit: int = Query(20, ge=1, le=100)) -> dict[str, Any]:
    """Search real Delhi places/landmarks (OSM), Metro stations (mdb-3668), and Bus stops (mdb-3666)."""
    gtfs_proc = _data_root() / "processed" / "gtfs_static"
    osm_places = _data_root() / "processed" / "osm" / "delhi_places.parquet"
    tokens = [t for t in q.strip().lower().split() if t]
    if not tokens:
        return {"items": [], "source_type": "scheduled"}

    results: list[dict[str, Any]] = []

    def _matches(series: pd.Series) -> pd.Series:
        s = series.astype(str).str.lower()
        mask = pd.Series(True, index=s.index)
        for tok in tokens:
            mask = mask & s.str.contains(tok, regex=False)
        return mask

    # 1) Delhi Metro stations first (fast, high-level landmarks)
    metro_stops = gtfs_proc / "mdb-3668-202611231654" / "stops.parquet"
    if metro_stops.exists():
        df = pd.read_parquet(metro_stops)
        for _, row in df[_matches(df["stop_name"])].head(6).iterrows():
            results.append(
                {
                    "stop_id": str(row["stop_id"]),
                    "stop_name": str(row["stop_name"]),
                    "lat": float(row["stop_lat"]),
                    "lon": float(row["stop_lon"]),
                    "mode": "metro",
                    "kind": "metro_station",
                    "source_type": "scheduled",
                    "source_id": "mdb-3668-202611231654",
                }
            )

    # 2) OSM Delhi neighborhoods, addresses, landmarks & institutions
    if osm_places.exists() and len(results) < limit:
        pdf = pd.read_parquet(osm_places)
        for _, row in pdf[_matches(pdf["name"])].head(8).iterrows():
            results.append(
                {
                    "stop_id": f"place:{row['lat']:.5f},{row['lon']:.5f}",
                    "stop_name": f"{row['name']} ({str(row['kind']).replace('_', ' ')})",
                    "lat": float(row["lat"]),
                    "lon": float(row["lon"]),
                    "mode": "place",
                    "kind": str(row["kind"]),
                    "source_type": "scheduled",
                    "source_id": "osm_delhi_pbf",
                }
            )
            if len(results) >= limit:
                break

    # 3) Delhi Bus stops
    bus_stops = gtfs_proc / "mdb-3666-202611231654" / "stops.parquet"
    if bus_stops.exists() and len(results) < limit:
        df = pd.read_parquet(bus_stops)
        for _, row in df[_matches(df["stop_name"])].head(limit - len(results)).iterrows():
            results.append(
                {
                    "stop_id": str(row["stop_id"]),
                    "stop_name": str(row["stop_name"]),
                    "lat": float(row["stop_lat"]),
                    "lon": float(row["stop_lon"]),
                    "mode": "bus",
                    "kind": "bus_stop",
                    "source_type": "scheduled",
                    "source_id": "mdb-3666-202611231654",
                }
            )

    return {"items": results[:limit], "source_type": "scheduled"}


def _haversine_and_bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, float | None]:
    r_m = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2.0) ** 2
    dist_m = 2.0 * r_m * math.asin(min(1.0, math.sqrt(a)))
    if dist_m < 5.0:
        return dist_m, None
    y = math.sin(dlmb) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlmb)
    brng = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
    return dist_m, round(brng, 1)


def compute_live_kinematics(files: list[Path], route_id: str | None = None, limit: int = 200) -> tuple[list[dict[str, Any]], int, str | None]:
    """Derive observed bus speed_kmh & bearing_deg from the last two archived GPS polls."""
    if not files:
        return [], 0, None
    curr_path = files[-1]
    curr_df = pd.read_parquet(curr_path)
    if route_id:
        curr_df = curr_df[curr_df["route_id"].astype(str) == str(route_id)]
    total = len(curr_df)
    curr_df = curr_df.head(limit)

    prev_lookup: dict[str, tuple[float, float, pd.Timestamp]] = {}
    if len(files) >= 2:
        prev_df = pd.read_parquet(files[-2]).drop_duplicates("vehicle_id", keep="last")
        for _, pr in prev_df.iterrows():
            ts_val = pr.get("timestamp") if "timestamp" in prev_df.columns and pd.notna(pr.get("timestamp")) else pr["feed_ts"]
            prev_lookup[str(pr["vehicle_id"])] = (
                float(pr["lat"]),
                float(pr["lon"]),
                pd.Timestamp(ts_val),
            )

    items: list[dict[str, Any]] = []
    for _, row in curr_df.iterrows():
        vid = str(row["vehicle_id"])
        lat = float(row["lat"])
        lon = float(row["lon"])
        curr_ts_val = row.get("timestamp") if "timestamp" in curr_df.columns and pd.notna(row.get("timestamp")) else row["feed_ts"]
        curr_ts = pd.Timestamp(curr_ts_val)
        raw_speed = None if pd.isna(row.get("speed")) else float(row["speed"])
        speed_kmh: float | None = round(raw_speed * 3.6, 1) if raw_speed and raw_speed > 0 else None
        bearing_deg: float | None = None

        prev = prev_lookup.get(vid)
        if prev is not None:
            p_lat, p_lon, p_ts = prev
            dt_s = (curr_ts - p_ts).total_seconds()
            if 5.0 <= dt_s <= 600.0:
                dist_m, brng = _haversine_and_bearing(p_lat, p_lon, lat, lon)
                bearing_deg = brng
                derived_kmh = (dist_m / dt_s) * 3.6
                if derived_kmh <= 95.0:
                    speed_kmh = round(derived_kmh, 1)

        items.append(
            {
                "vehicle_id": vid,
                "trip_id": None if pd.isna(row["trip_id"]) else str(row["trip_id"]),
                "route_id": None if pd.isna(row["route_id"]) else str(row["route_id"]),
                "lat": lat,
                "lon": lon,
                "speed_mps": None if speed_kmh is None else round(speed_kmh / 3.6, 2),
                "speed_kmh": speed_kmh,
                "bearing_deg": bearing_deg,
                "occupancy": None if pd.isna(row["occupancy"]) else int(row["occupancy"]),
                "feed_ts": pd.Timestamp(row["feed_ts"]).isoformat(),
                "source_type": "observed",
            }
        )
    return items, total, curr_path.name


@router.get("/vehicles/live")
def live_vehicles(route_id: str | None = None, limit: int = Query(200, ge=1, le=2000)) -> dict[str, Any]:
    """Latest archived GTFS-RT bus positions with derived GPS speed & heading (observed, never synthetic)."""
    files = _latest_positions_files(2)
    if not files:
        return {"items": [], "count": 0, "source_type": "observed", "message": "No live polls archived yet."}
    items, total, fname = compute_live_kinematics(files, route_id=route_id, limit=limit)
    return {"items": items, "total_observed": total, "source_type": "observed", "file": fname}


@router.get("/routes/{route_id}/reliability")
def route_reliability(route_id: str) -> dict[str, Any]:
    """Observed & estimated headway regularity, bunching, and run-time spread (§6.5)."""
    matched_dir = _latest_matched_dir()
    if matched_dir is None:
        raise HTTPException(404, "No matched stop events available yet.")
    se = pd.read_parquet(matched_dir / "stop_events.parquet")
    hw_path = matched_dir / "headways.parquet"
    hw = pd.read_parquet(hw_path) if hw_path.exists() else pd.DataFrame(columns=["route_id", "headway_seconds"])
    trips_path = _data_root() / "processed" / "gtfs_static" / "mdb-3666-202611231654" / "trips.parquet"
    trips_df = pd.read_parquet(trips_path, columns=["route_id", "trip_id"]) if trips_path.exists() else None
    return compute_route_reliability(route_id, stop_events=se, headways=hw, trips_df=trips_df)


@router.get("/forecast/routes")
def forecast_routes(
    horizon: int = Query(30),
    limit: int = Query(20, ge=1, le=100),
    hour: int | None = Query(default=None, ge=0, le=23),
) -> dict[str, Any]:
    """Predicted route run-time slowdown for 15/30/60 min downstream horizons using Model A (§6.1)."""
    if horizon not in (15, 30, 60):
        raise HTTPException(422, "horizon must be 15, 30, or 60")
    summary = load_registry_summary()
    matched_dir = _latest_matched_dir()
    if summary is None or matched_dir is None:
        raise HTTPException(503, "Trained Model A or matched stop events are not available yet.")

    model_path = resolve_artifact_path("model_a_arrival", summary.get("version"))
    if model_path is None:
        raise HTTPException(503, "Model A artifact file missing.")

    bundle = load_artifact(model_path)
    se = pd.read_parquet(matched_dir / "stop_events.parquet")
    hw_path = matched_dir / "headways.parquet"
    hw = pd.read_parquet(hw_path) if hw_path.exists() else None
    arrival_df = build_arrival_training_frame(se, hw)
    if arrival_df.empty:
        return {"items": [], "horizon_min": horizon, "target_hour_ist": hour, "source_type": "predicted"}

    # Project downstream horizon or rush-hour bucket (in Asia/Kolkata IST)
    horizon_scale = {15: 1.0, 30: 2.0, 60: 4.0}[horizon]
    proj_df = arrival_df.copy()
    ts_utc = pd.to_datetime(proj_df["observed_at"], utc=True) + pd.Timedelta(minutes=horizon)
    if hour is not None:
        ts_ist = ts_utc.dt.tz_convert("Asia/Kolkata")
        ts_ist = ts_ist.apply(lambda t: t.replace(hour=hour, minute=0, second=0))
        ts_utc = ts_ist.dt.tz_convert("UTC")
    proj_df["observed_at"] = ts_utc
    proj_df["stops_remaining"] = proj_df["stops_remaining"] * horizon_scale

    preds = bundle.predict_frame(proj_df)
    med = bundle.median_baseline.predict(proj_df)
    proj_df["pred_s"] = preds["predicted_run_time_s"].to_numpy()
    proj_df["p10_s"] = preds["p10_s"].to_numpy()
    proj_df["p90_s"] = preds["p90_s"].to_numpy()
    proj_df["med_s"] = med
    proj_df["slowdown_ratio"] = proj_df["pred_s"] / proj_df["med_s"].clip(lower=1.0)

    by_route = (
        proj_df.groupby("route_id", as_index=False)
        .agg(
            predicted_segment_s=("pred_s", "mean"),
            p10_s=("p10_s", "mean"),
            p90_s=("p90_s", "mean"),
            historical_median_s=("med_s", "mean"),
            slowdown_ratio=("slowdown_ratio", "mean"),
            n_legs=("route_id", "count"),
        )
    )
    # Filter sub-15s GPS-interpolation noise when larger segments exist
    clean_routes = by_route[(by_route["historical_median_s"] >= 15.0) & (by_route["n_legs"] >= 3)]
    ranked = (clean_routes if not clean_routes.empty else by_route).sort_values("n_legs", ascending=False).head(limit)

    routes_path = _data_root() / "processed" / "gtfs_static" / "mdb-3666-202611231654" / "routes.parquet"
    route_names: dict[str, str] = {}
    if routes_path.exists():
        rdf = pd.read_parquet(routes_path)
        for _, rr in rdf.iterrows():
            short = str(rr.get("route_short_name") or rr["route_id"])
            raw_desc = rr.get("route_desc") if "route_desc" in rdf.columns else rr.get("route_long_name")
            desc = "" if raw_desc is None or pd.isna(raw_desc) or not str(raw_desc).strip() else f" ({str(raw_desc)[:42]})"
            route_names[str(rr["route_id"])] = f"{short}{desc}"

    items = [
        {
            "route_id": str(r["route_id"]),
            "route_name": route_names.get(str(r["route_id"]), str(r["route_id"])),
            "horizon_min": horizon,
            "predicted_segment_s": round(float(r["predicted_segment_s"]), 2),
            "p10_s": round(float(r["p10_s"]), 2),
            "p90_s": round(float(r["p90_s"]), 2),
            "historical_median_s": round(float(r["historical_median_s"]), 2),
            "slowdown_ratio": round(float(r["slowdown_ratio"]), 3),
            "n_legs": int(r["n_legs"]),
            "model_used": bundle.recommended_model,
            "source_type": "predicted",
        }
        for _, r in ranked.iterrows()
    ]
    return {
        "items": items,
        "horizon_min": horizon,
        "target_hour_ist": hour,
        "preliminary": summary.get("preliminary", True),
        "note": summary.get("note"),
        "source_type": "predicted",
    }


@router.get("/anomalies")
def anomalies(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    """Latest rule + Isolation Forest disruption signals (§6.3)."""
    summary = load_registry_summary()
    files = _latest_positions_files(4)
    if summary is None or not files:
        raise HTTPException(503, "Trained Model C or archived live positions are not available yet.")

    model_path = resolve_artifact_path("model_c_anomaly", summary.get("version"))
    if model_path is None:
        raise HTTPException(503, "Model C artifact file missing.")

    detector: AnomalyDetector = load_artifact(model_path)
    pos_df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    telemetry = build_anomaly_telemetry_frame(pos_df)
    latest_poll = telemetry["poll_ts"].max() if "poll_ts" in telemetry.columns else telemetry["observed_at"].max()
    latest_slice = telemetry[
        (telemetry["poll_ts"] == latest_poll) if "poll_ts" in telemetry.columns else (telemetry["observed_at"] == latest_poll)
    ]
    report = detector.detect(latest_slice)
    items = [
        {
            "entity_id": ev.entity_id,
            "entity_type": ev.entity_type,
            "observed_at": ev.observed_at,
            "detector": ev.detector,
            "triggered_rules": list(ev.triggered_rules),
            "anomaly_score": ev.anomaly_score,
            "confidence": ev.confidence,
            "message": ev.message,
            "source_type": ev.provenance.source_type,
        }
        for ev in report.events[:limit]
    ]
    return {
        "items": items,
        "flagged_rows": report.flagged_rows,
        "total_rows": report.total_rows,
        "preliminary": summary.get("preliminary", True),
        "source_type": "predicted",
    }

