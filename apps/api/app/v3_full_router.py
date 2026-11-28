"""MOSAIC v3.1 Tier 1-3 endpoints: GeoJSON, Planner, Alerts, Replay, Simulator, Advisory."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
import sqlite3
import threading
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
import pandas as pd
from pydantic import BaseModel, Field

from app.pg_store import ensure_postgis_schema, postgres_configured, state_save
from app.v3_router import (
    _artifacts_root,
    _data_root,
    _haversine_and_bearing,
    _latest_matched_dir,
    _latest_positions_files,
    compute_live_kinematics,
    load_registry_summary,
    resolve_artifact_path,
)
from mosaic_ml.advisory import compute_drift_report, compute_hold_advice, evaluate_holding_policies
from mosaic_ml.anomaly_model import AnomalyDetector
from mosaic_ml.continual import read_continual_log, rollback_champion, run_retraining_cycle
from mosaic_ml.datasets import build_anomaly_telemetry_frame
from mosaic_ml.planner import PlannerNetwork, _predict_bus_leg, load_planner_network, plan_journeys
from mosaic_ml.registry import load_artifact
from mosaic_ml.reliability import compute_route_reliability, scheduled_headway_for_route
from mosaic_ml.replay import run_journey_replay_backtest
from mosaic_ml.segment_model import SegmentTravelModel, build_segment_travel_stats
from mosaic_ml.simulator import (
    SCENARIO_TEMPLATES,
    ScenarioSpec,
    calibrate_simulator,
    run_what_if_scenario,
)

full_router = APIRouter(prefix="/api/v1", tags=["v3-full"])


def _state_db() -> sqlite3.Connection:
    db_path = os.getenv("MOSAIC_DB", "./mosaic.db")
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE IF NOT EXISTS v3_state (id TEXT PRIMARY KEY, kind TEXT, payload TEXT)")
    return conn


def _save_state(key: str, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    return state_save(key, kind, payload)


def _get_state(key: str) -> dict[str, Any]:
    with _state_db() as conn:
        row = conn.execute("SELECT payload FROM v3_state WHERE id=?", (key,)).fetchone()
    if not row:
        raise HTTPException(404, f"Record {key} not found")
    return json.loads(row[0])


def _list_state(kind: str) -> list[dict[str, Any]]:
    with _state_db() as conn:
        rows = conn.execute("SELECT payload FROM v3_state WHERE kind=? ORDER BY rowid DESC", (kind,)).fetchall()
    return [json.loads(r[0]) for r in rows]


@lru_cache(maxsize=2)
def _cached_network(gtfs_proc_str: str) -> PlannerNetwork:
    return load_planner_network(Path(gtfs_proc_str))


def _get_network() -> PlannerNetwork:
    gtfs_proc = _data_root() / "processed" / "gtfs_static"
    try:
        return _cached_network(str(gtfs_proc))
    except FileNotFoundError as exc:
        raise HTTPException(503, f"Processed Delhi GTFS network unavailable: {exc}") from None


def _get_arrival_bundle():
    summary = load_registry_summary()
    if not summary:
        return None
    path = resolve_artifact_path("model_a_arrival", summary.get("version"))
    return load_artifact(path) if path is not None else None


def _get_segment_model(stop_events: pd.DataFrame) -> SegmentTravelModel:
    summary = load_registry_summary()
    if summary:
        path = resolve_artifact_path("model_b_segment_stats", summary.get("version"))
        if path is not None:
            return load_artifact(path)
    return build_segment_travel_stats(stop_events, min_observations=2)


def _active_overrides() -> tuple[set[str], set[str], set[str], list[dict[str, Any]]]:
    alerts = _list_state("v3_alert")
    active = [a for a in alerts if a.get("status", "active") == "active"]
    banned_stops: set[str] = set()
    banned_routes: set[str] = set()
    penalized_routes: set[str] = set()
    for a in active:
        verif = a.get("verification", "manual")
        target = str(a.get("entity_id", "")).strip()
        etype = a.get("entity_type", "stop")
        if not target:
            continue
        if verif in {"official", "manual"}:
            if etype == "route":
                banned_routes.add(target)
            else:
                banned_stops.add(target)
        else:
            penalized_routes.add(target)
    return banned_stops, banned_routes, penalized_routes, active


@lru_cache(maxsize=4)
def _load_clean_route_shapes(data_root_str: str) -> list[dict[str, Any]]:
    """Build one clean, ordered shape/polyline per route from GTFS shapes.txt (no cross-branch spiderwebs)."""
    raw_root = Path(data_root_str) / "raw" / "gtfs_static"
    out: list[dict[str, Any]] = []
    for feed_id, mode, max_routes in [
        ("mdb-3668-202611231654", "metro", 40),
        ("mdb-3666-202611231654", "bus", 60),
    ]:
        fdir = raw_root / feed_id
        if not (fdir / "trips.txt").exists() or not (fdir / "shapes.txt").exists():
            continue
        trips_df = pd.read_csv(fdir / "trips.txt", usecols=["route_id", "shape_id"], dtype=str).dropna()
        # Pick one representative shape_id per route_id
        rep = trips_df.drop_duplicates("route_id").head(max_routes)
        shape_to_route = dict(zip(rep["shape_id"], rep["route_id"]))
        shapes_df = pd.read_csv(
            fdir / "shapes.txt",
            usecols=["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"],
            dtype={"shape_id": str},
        )
        shapes_df = shapes_df[shapes_df["shape_id"].isin(shape_to_route.keys())].copy()
        shapes_df["shape_pt_sequence"] = pd.to_numeric(shapes_df["shape_pt_sequence"], errors="coerce")
        shapes_df = shapes_df.sort_values(["shape_id", "shape_pt_sequence"])
        for sid, grp in shapes_df.groupby("shape_id", sort=False):
            # Subsample dense polylines slightly for snappy 60fps MapLibre rendering
            step = 2 if len(grp) > 80 else 1
            pts = grp.iloc[::step]
            coords = [[round(float(r.shape_pt_lon), 5), round(float(r.shape_pt_lat), 5)] for r in pts.itertuples()]
            if len(coords) >= 2:
                rid = shape_to_route[str(sid)]
                out.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "LineString", "coordinates": coords},
                        "properties": {"kind": "route", "route_id": f"{mode}:{rid}", "short_name": rid, "mode": mode, "source_type": "scheduled"},
                    }
                )
    return out


@full_router.get("/network/geojson")
def network_geojson(
    mode: Literal["all", "bus", "metro"] = "all",
    limit: int = Query(45, ge=1, le=200),
) -> dict[str, Any]:
    """Scheduled Delhi bus & metro route lines and stops as clean GeoJSON (§13)."""
    net = _get_network()
    features: list[dict[str, Any]] = []
    shape_feats = _load_clean_route_shapes(str(_data_root()))

    if shape_feats:
        bus_count = 0
        for feat in shape_feats:
            r_mode = feat["properties"]["mode"]
            if mode != "all" and r_mode != mode:
                continue
            if r_mode == "bus":
                if bus_count >= limit:
                    continue
                bus_count += 1
            features.append(feat)
    else:
        # Fallback to single-trip stop coords in unit tests where shapes.txt is absent
        count = 0
        for rid, seq in net.route_stops.items():
            r_mode = net.route_meta.get(rid, {}).get("mode", "bus")
            if mode != "all" and r_mode != mode:
                continue
            if mode == "all" and r_mode == "bus" and count >= limit:
                continue
            coords = [[net.stop_coords[sid][1], net.stop_coords[sid][0]] for sid in seq if sid in net.stop_coords]
            if len(coords) >= 2:
                features.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "LineString", "coordinates": coords},
                        "properties": {"kind": "route", "route_id": rid, "short_name": net.route_meta.get(rid, {}).get("short_name", rid), "mode": r_mode, "source_type": "scheduled"},
                    }
                )
                if r_mode == "bus":
                    count += 1

    # Add metro stops + sampled bus stops (scheduled)
    stop_count = 0
    for sid, (lat, lon, name, s_mode) in net.stop_coords.items():
        if mode != "all" and s_mode != mode:
            continue
        if s_mode == "bus" and stop_count >= 350:
            continue
        if s_mode == "bus":
            stop_count += 1
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {"kind": "stop", "stop_id": sid, "name": name, "mode": s_mode, "source_type": "scheduled"},
            }
        )

    return {"type": "FeatureCollection", "features": features, "source_type": "scheduled"}


@full_router.get("/vehicles/stream")
async def vehicles_stream(limit: int = Query(200, ge=1, le=1000)) -> StreamingResponse:
    """Server-Sent Events stream of latest observed Delhi vehicle positions (§13)."""

    async def event_gen():
        for _ in range(120):
            files = _latest_positions_files(2)
            payload: dict[str, Any] = {"items": [], "source_type": "observed"}
            if files:
                items, _, _ = compute_live_kinematics(files, limit=limit)
                payload["items"] = items
            yield f"data: {json.dumps(payload)}\n\n"
            await asyncio.sleep(4)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


class PlanRequest(BaseModel):
    origin_stop_id: str | None = None
    dest_stop_id: str | None = None
    origin_latlon: tuple[float, float] | None = None
    dest_latlon: tuple[float, float] | None = None
    depart_at: str | None = None
    preset: Literal["Fastest", "Most reliable", "Least walking"] = "Most reliable"
    step_free: bool = False
    travel_mode: Literal["public", "personal", "mixed"] = "public"


@full_router.post("/plan")
def plan_route(req: PlanRequest) -> dict[str, Any]:
    """Multimodal journey planner with Model A ranges, transfer probabilities & closure overrides."""
    net = _get_network()
    bundle = _get_arrival_bundle()
    banned_s, banned_r, soft_r, active_alerts = _active_overrides()
    res = plan_journeys(
        net,
        origin_stop_id=req.origin_stop_id,
        dest_stop_id=req.dest_stop_id,
        origin_latlon=req.origin_latlon,
        dest_latlon=req.dest_latlon,
        depart_at=req.depart_at,
        preset=req.preset,
        step_free=req.step_free,
        travel_mode=req.travel_mode,
        arrival_bundle=bundle,
        banned_stops=banned_s,
        banned_routes=banned_r,
        penalized_routes=soft_r,
    )
    res["active_closures"] = [
        {
            "title": a.get("title", "Closure notice"),
            "alert_type": a.get("alert_type", "closure"),
            "notice_text": a.get("notice_text", ""),
        }
        for a in active_alerts
    ]
    return res


class AlertCreate(BaseModel):
    alert_type: Literal["road_closure", "metro_closure", "station_closed", "route_diversion", "delay_cluster"] = "station_closed"
    entity_type: Literal["stop", "route", "segment"] = "stop"
    entity_id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=2, max_length=200)
    notice_text: str = Field(min_length=3, max_length=1000)
    source_url: str = Field(min_length=4, max_length=500)
    notice_time: str


@full_router.get("/alerts")
def list_alerts(status: Literal["active", "resolved", "all"] = "active") -> dict[str, Any]:
    """List verified/manual alerts plus Model C inferred possible disruptions with map coordinates (§10)."""
    manual = _list_state("v3_alert")
    if status != "all":
        manual = [a for a in manual if a.get("status", "active") == status]

    net: PlannerNetwork | None = None
    try:
        net = _get_network()
    except HTTPException:
        net = None

    for a in manual:
        eid = str(a.get("entity_id", ""))
        if net and eid in net.stop_coords:
            lat, lon, name, _ = net.stop_coords[eid]
            a["lat"], a["lon"], a["entity_name"] = lat, lon, name

    inferred: list[dict[str, Any]] = []
    if status in {"active", "all"}:
        summary = load_registry_summary()
        files = _latest_positions_files(4)
        if summary and files:
            mpath = resolve_artifact_path("model_c_anomaly", summary.get("version"))
            if mpath is not None:
                det: AnomalyDetector = load_artifact(mpath)
                pos_df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
                coord_lookup = (
                    pos_df.drop_duplicates("vehicle_id", keep="last")
                    .set_index("vehicle_id")[["lat", "lon", "route_id"]]
                    .to_dict("index")
                )
                tel = build_anomaly_telemetry_frame(pos_df)
                latest_poll = tel["poll_ts"].max() if "poll_ts" in tel.columns else tel["observed_at"].max()
                rep = det.detect(tel[tel["poll_ts"] == latest_poll] if "poll_ts" in tel.columns else tel)
                for ev in rep.events[:15]:
                    coords = coord_lookup.get(ev.entity_id, {})
                    inferred.append(
                        {
                            "id": f"inferred:{ev.entity_id}",
                            "alert_type": "delay_cluster",
                            "entity_type": ev.entity_type,
                            "entity_id": ev.entity_id,
                            "route_id": coords.get("route_id"),
                            "lat": float(coords["lat"]) if "lat" in coords else None,
                            "lon": float(coords["lon"]) if "lon" in coords else None,
                            "title": f"Unusual slowdown near bus {ev.entity_id}",
                            "notice_text": ev.message,
                            "verification": "inferred",
                            "confidence": ev.confidence,
                            "observed_at": ev.observed_at,
                            "status": "active",
                            "source_type": "predicted",
                        }
                    )
    return {"items": manual + inferred, "manual_count": len(manual), "inferred_count": len(inferred)}


@full_router.post("/alerts")
def create_alert(body: AlertCreate, x_admin_token: str | None = Header(default=None)) -> dict[str, Any]:
    """Protected manual official-notice entry form (§10.1, §16)."""
    expected = os.getenv("MOSAIC_ADMIN_TOKEN", "").strip()
    if expected and x_admin_token != expected:
        raise HTTPException(403, "Valid X-Admin-Token header required for manual alert entry.")
    aid = str(uuid.uuid4())
    record = {
        **body.model_dump(),
        "id": aid,
        "verification": "manual",
        "confidence": 1.0,
        "status": "active",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_type": "observed",
    }
    return _save_state(aid, "v3_alert", record)


@full_router.post("/alerts/{alert_id}/resolve")
def resolve_alert(alert_id: str, x_admin_token: str | None = Header(default=None)) -> dict[str, Any]:
    expected = os.getenv("MOSAIC_ADMIN_TOKEN", "").strip()
    if expected and x_admin_token != expected:
        raise HTTPException(403, "Valid X-Admin-Token header required.")
    rec = _get_state(alert_id)
    rec["status"] = "resolved"
    rec["resolved_at"] = datetime.now(timezone.utc).isoformat()
    return _save_state(alert_id, "v3_alert", rec)


@full_router.get("/alerts/stream")
async def alerts_stream() -> StreamingResponse:
    async def gen():
        for _ in range(60):
            yield f"data: {json.dumps(list_alerts('active'))}\n\n"
            await asyncio.sleep(5)

    return StreamingResponse(gen(), media_type="text/event-stream")


@full_router.get("/evaluation/summary")
def evaluation_summary() -> dict[str, Any]:
    """Held-out journey replay backtest, probability calibration & policy evaluation (§9.4, §11.2)."""
    matched_dir = _latest_matched_dir()
    bundle = _get_arrival_bundle()
    if matched_dir is None or bundle is None:
        raise HTTPException(503, "Matched observed stop events and trained Model A are required for replay evaluation.")
    se = pd.read_parquet(matched_dir / "stop_events.parquet")
    hw_path = matched_dir / "headways.parquet"
    hw = pd.read_parquet(hw_path) if hw_path.exists() else pd.DataFrame(columns=["headway_seconds"])
    replay = run_journey_replay_backtest(se, bundle)
    policies = evaluate_holding_policies(hw)
    summary = load_registry_summary()
    drift = compute_drift_report(
        float(bundle.evaluation.get("xgboost", {}).get("mae_s", 55.0)),
        [float(replay.get("baselines", {}).get("mosaic_mae_s", 55.0))] if replay.get("baselines") else [],
    )
    return {
        "preliminary": summary.get("preliminary", True) if summary else True,
        "replay": replay,
        "policies": policies,
        "drift": drift,
    }


@full_router.get("/simulation/calibration")
def simulation_calibration() -> dict[str, Any]:
    """Calibration of trace-driven simulator against real archived trips (§7.4)."""
    matched_dir = _latest_matched_dir()
    if matched_dir is None:
        raise HTTPException(503, "Matched observed stop events required for simulator calibration.")
    se = pd.read_parquet(matched_dir / "stop_events.parquet")
    seg_model = _get_segment_model(se)
    return calibrate_simulator(se, seg_model)


@full_router.get("/scenarios/templates")
def scenario_templates() -> dict[str, Any]:
    return {"templates": SCENARIO_TEMPLATES}


@full_router.get("/scenarios/options")
def scenario_options() -> dict[str, Any]:
    """Return real matched bus routes (with calibration status) and Metro lines/stations for Scenario Lab."""
    matched_dir = _latest_matched_dir()
    bus_routes: list[dict[str, Any]] = []
    if matched_dir and (matched_dir / "stop_events.parquet").exists():
        se = pd.read_parquet(matched_dir / "stop_events.parquet", columns=["route_id", "trip_id", "run_time_seconds"])
        se = se[se["run_time_seconds"].notna() & (se["run_time_seconds"] > 0)]
        top = se.groupby("route_id")["trip_id"].nunique().sort_values(ascending=False).head(40)
        routes_path = _data_root() / "processed" / "gtfs_static" / "mdb-3666-202611231654" / "routes.parquet"
        rnames: dict[str, str] = {}
        if routes_path.exists():
            rdf = pd.read_parquet(routes_path, columns=["route_id", "route_short_name", "route_desc"])
            for _, r in rdf.iterrows():
                desc = "" if pd.isna(r["route_desc"]) else f" — {str(r['route_desc'])[:40]}"
                rnames[str(r["route_id"])] = f"{r['route_short_name']}{desc}"
        for rid, n_trips in top.items():
            bus_routes.append({"route_id": str(rid), "label": rnames.get(str(rid), str(rid)), "observed_trips": int(n_trips)})

    metro_lines: list[dict[str, str]] = []
    metro_stations: list[dict[str, str]] = []
    gtfs_metro = _data_root() / "processed" / "gtfs_static" / "mdb-3668-202611231654"
    if (gtfs_metro / "routes.parquet").exists():
        mr = pd.read_parquet(gtfs_metro / "routes.parquet")
        for _, r in mr.iterrows():
            metro_lines.append({"id": f"metro:{r['route_id']}", "label": str(r.get("route_long_name") or r.get("route_short_name") or r["route_id"])})
    if (gtfs_metro / "stops.parquet").exists():
        ms = pd.read_parquet(gtfs_metro / "stops.parquet")
        for _, r in ms.head(120).iterrows():
            metro_stations.append({"id": f"metro:{r['stop_id']}", "label": str(r["stop_name"]), "lat": float(r["stop_lat"]), "lon": float(r["stop_lon"])})

    return {"bus_routes": bus_routes, "metro_lines": metro_lines, "metro_stations": metro_stations}


class V3ScenarioRequest(BaseModel):
    name: str = Field(default="Delhi intervention", min_length=1, max_length=120)
    template: str
    route_id: str = Field(default="295", min_length=1, max_length=80)
    metro_target: str | None = Field(default=None, max_length=120)
    n_resamples: int = Field(default=30, ge=5, le=100)
    planned_headway_min: float | None = Field(default=None, ge=2.0, le=120.0)
    assumed_speed_kmh: float | None = Field(default=None, ge=5.0, le=120.0)
    detour_penalty_s: float = Field(default=180.0, ge=0.0, le=3600.0)
    headway_multiplier: float = Field(default=1.5, ge=1.05, le=4.0)
    slowdown_factor: float = Field(default=1.25, ge=1.0, le=3.0)
    bus_absorption_factor: float = Field(default=1.18, ge=1.02, le=2.0)


@full_router.post("/scenarios/v3")
def create_v3_scenario(req: V3ScenarioRequest) -> dict[str, Any]:
    if req.template not in SCENARIO_TEMPLATES:
        raise HTTPException(422, f"Invalid template {req.template!r}")
    sid = str(uuid.uuid4())
    rec = {
        **req.model_dump(),
        "id": sid,
        "status": "created",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    return _save_state(sid, "v3_scenario", rec)


@full_router.get("/scenarios/v3")
def list_v3_scenarios() -> dict[str, Any]:
    return {"items": _list_state("v3_scenario")}


@full_router.post("/scenarios/v3/{sid}/run")
def run_v3_scenario(sid: str) -> dict[str, Any]:
    scen = _get_state(sid)
    matched_dir = _latest_matched_dir()
    if matched_dir is None:
        raise HTTPException(503, "Matched observed stop events required to run trace-driven simulation.")

    job_id = str(uuid.uuid4())
    _save_state(job_id, "v3_job", {"id": job_id, "status": "queued", "progress": 0.1, "scenario_id": sid})

    def _worker() -> None:
        try:
            _save_state(job_id, "v3_job", {"id": job_id, "status": "running", "progress": 0.4, "scenario_id": sid})
            se = pd.read_parquet(matched_dir / "stop_events.parquet")
            seg_model = _get_segment_model(se)

            # For Metro closures, automatically select the busiest parallel/connecting observed bus route near the network
            target_route = scen["route_id"]
            if scen["template"] == "metro_closure":
                valid_se = se[se["run_time_seconds"].notna() & (se["run_time_seconds"] > 0)]
                if not valid_se.empty:
                    target_route = str(valid_se.groupby("route_id")["trip_id"].nunique().idxmax())

            cal = calibrate_simulator(se[se["route_id"].astype(str) == str(target_route)], seg_model)
            trips_path = _data_root() / "processed" / "gtfs_static" / "mdb-3666-202611231654" / "trips.parquet"
            trips_df = pd.read_parquet(trips_path, columns=["route_id", "trip_id"]) if trips_path.exists() else None
            sched_hw, _ = scheduled_headway_for_route(target_route, trips_df)
            spec = ScenarioSpec(
                template=scen["template"],
                route_id=target_route,
                n_resamples=scen["n_resamples"],
                planned_headway_min=scen.get("planned_headway_min"),
                assumed_speed_kmh=scen.get("assumed_speed_kmh"),
                detour_penalty_s=scen.get("detour_penalty_s", 180.0),
                headway_multiplier=scen.get("headway_multiplier", 1.5),
                slowdown_factor=scen.get("slowdown_factor", 1.25),
                metro_target=scen.get("metro_target"),
                bus_absorption_factor=scen.get("bus_absorption_factor", 1.18),
            )
            res = run_what_if_scenario(se, seg_model, spec, scheduled_headway_s=sched_hw, calibration=cal)
            if scen.get("metro_target"):
                res["metro_target"] = scen["metro_target"]
            res["scenario_id"] = sid
            _save_state("v3_result:" + sid, "v3_result", res)
            scen["status"] = "completed"
            _save_state(sid, "v3_scenario", scen)
            _save_state(job_id, "v3_job", {"id": job_id, "status": "succeeded", "progress": 1.0, "scenario_id": sid})
        except Exception as exc:
            _save_state(job_id, "v3_job", {"id": job_id, "status": "failed", "progress": 1.0, "error": str(exc)})

    threading.Thread(target=_worker, daemon=True).start()
    return {"job_id": job_id, "scenario_id": sid}


@full_router.get("/scenarios/v3/{sid}/results")
def v3_scenario_results(sid: str) -> dict[str, Any]:
    return _get_state("v3_result:" + sid)


@full_router.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    return _get_state(job_id)


@full_router.get("/jobs/{job_id}/events")
async def job_events(job_id: str) -> StreamingResponse:
    async def gen():
        for _ in range(60):
            job = _get_state(job_id)
            yield f"data: {json.dumps(job)}\n\n"
            if job["status"] in {"succeeded", "failed"}:
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(gen(), media_type="text/event-stream")


@full_router.get("/advisory")
def advisory(
    route_id: str = Query(min_length=1, max_length=80),
    stop_id: str = Query(default="control_stop", max_length=80),
    leader_gap_s: float | None = Query(default=None, ge=0.0, le=7200.0),
    follower_gap_s: float | None = Query(default=None, ge=0.0, le=7200.0),
    is_terminal: bool = False,
) -> dict[str, Any]:
    """Hold-or-proceed advisory with safety bounds & hazard suppression (§11.1)."""
    trips_path = _data_root() / "processed" / "gtfs_static" / "mdb-3666-202611231654" / "trips.parquet"
    trips_df = pd.read_parquet(trips_path, columns=["route_id", "trip_id"]) if trips_path.exists() else None
    sched_hw, _ = scheduled_headway_for_route(route_id, trips_df)

    # Derive live/observed gap from matched headways if not explicitly supplied
    eff_leader = leader_gap_s
    eff_follower = follower_gap_s
    matched_dir = _latest_matched_dir()
    if eff_leader is None and matched_dir and (matched_dir / "headways.parquet").exists():
        hw = pd.read_parquet(matched_dir / "headways.parquet")
        r_hw = hw[hw["route_id"].astype(str) == str(route_id)]["headway_seconds"].dropna()
        if not r_hw.empty:
            eff_leader = float(r_hw.iloc[-1])
            if len(r_hw) >= 2:
                eff_follower = float(r_hw.iloc[-2])

    banned_s, banned_r, _, _ = _active_overrides()
    hazard = stop_id in banned_s or f"bus:{stop_id}" in banned_s or route_id in banned_r
    return compute_hold_advice(
        route_id=route_id,
        stop_id=stop_id,
        leader_gap_s=eff_leader,
        follower_gap_s=eff_follower,
        scheduled_headway_s=sched_hw,
        hazard_at_stop=hazard,
        is_terminal=is_terminal,
    )


@full_router.get("/policies")
def policies() -> dict[str, Any]:
    """Rule baseline vs offline RL holding policy evaluation (§11.2)."""
    matched_dir = _latest_matched_dir()
    if matched_dir is None or not (matched_dir / "headways.parquet").exists():
        return {"promoted": False, "shipped_policy": "rule_baseline", "policies": [], "provenance": {"source_type": "simulated"}}
    hw = pd.read_parquet(matched_dir / "headways.parquet")
    return evaluate_holding_policies(hw)


def _check_admin_token(x_admin_token: str | None) -> None:
    expected = os.getenv("MOSAIC_ADMIN_TOKEN", "").strip()
    if expected and x_admin_token != expected:
        raise HTTPException(403, "Valid X-Admin-Token header required for model operations.")


def _auto_retrain_config() -> dict[str, Any]:
    try:
        return _get_state("auto_retrain_config")
    except HTTPException:
        return {
            "enabled": os.getenv("MOSAIC_AUTO_RETRAIN", "0") == "1",
            "schedule_ist": "02:00",
            "last_auto_run_date": None,
        }


_AUTO_THREAD_STARTED = False


def _ensure_auto_retrain_worker() -> None:
    global _AUTO_THREAD_STARTED
    if _AUTO_THREAD_STARTED:
        return
    _AUTO_THREAD_STARTED = True

    def _loop() -> None:
        import time

        while True:
            try:
                cfg = _auto_retrain_config()
                if cfg.get("enabled"):
                    now_ist = pd.Timestamp.now(tz="Asia/Kolkata")
                    today = now_ist.strftime("%Y-%m-%d")
                    if now_ist.hour == 2 and cfg.get("last_auto_run_date") != today:
                        matched_dir = _latest_matched_dir()
                        if matched_dir is not None:
                            se = pd.read_parquet(matched_dir / "stop_events.parquet")
                            hw_path = matched_dir / "headways.parquet"
                            hw = pd.read_parquet(hw_path) if hw_path.exists() else None
                            run_retraining_cycle(
                                se,
                                headways=hw,
                                artifacts_dir=_artifacts_root(),
                                model_cards_dir=Path(os.getenv("MODEL_CARDS_DIR", "docs/MODEL_CARDS")),
                            )
                            cfg["last_auto_run_date"] = today
                            _save_state("auto_retrain_config", "v3_config", cfg)
            except Exception:
                pass
            time.sleep(1800)

    threading.Thread(target=_loop, daemon=True).start()


@full_router.get("/models/history")
def model_history() -> dict[str, Any]:
    """Continual retraining runs, champion/challenger promotions, and rollbacks."""
    art = _artifacts_root()
    return {
        "active": load_registry_summary(),
        "items": read_continual_log(art),
        "postgis_configured": postgres_configured(),
        "auto_retrain": _auto_retrain_config(),
        "source_type": "observed",
    }


class AutoScheduleRequest(BaseModel):
    enabled: bool


@full_router.post("/models/auto-schedule")
def set_auto_retrain_schedule(
    body: AutoScheduleRequest,
    x_admin_token: str | None = Header(default=None),
) -> dict[str, Any]:
    """Enable or disable automatic nightly Model A retraining (02:00 IST)."""
    _check_admin_token(x_admin_token)
    cfg = _auto_retrain_config()
    cfg["enabled"] = body.enabled
    _save_state("auto_retrain_config", "v3_config", cfg)
    if body.enabled:
        _ensure_auto_retrain_worker()
    return cfg


class RiderReportCreate(BaseModel):
    category: Literal["crowded_bus", "ac_issue", "stop_blocked", "heavy_traffic"]
    target: str = Field(min_length=1, max_length=100)
    note: str = Field(default="", max_length=240)


@full_router.get("/reports")
def list_rider_reports() -> dict[str, Any]:
    """Active unverified rider notes (45-minute expiry, kept separate from official closures)."""
    now = datetime.now(timezone.utc)
    raw = _list_state("v3_rider_report")
    active: list[dict[str, Any]] = []
    for item in raw:
        try:
            exp = datetime.fromisoformat(item["expires_at"])
            rem = (exp - now).total_seconds()
            if rem > 0:
                entry = dict(item)
                entry["minutes_left"] = max(1, int(rem // 60) + 1)
                active.append(entry)
        except Exception:
            continue
    return {"items": active, "source_type": "observed"}


@full_router.post("/reports")
def create_rider_report(body: RiderReportCreate) -> dict[str, Any]:
    """Submit a short-lived unverified rider observation (45-minute auto-expiry)."""
    now = datetime.now(timezone.utc)
    rid = f"rep_{uuid.uuid4().hex[:10]}"
    labels = {
        "crowded_bus": "Bus crowded",
        "ac_issue": "AC not working",
        "stop_blocked": "Stop or gate blocked",
        "heavy_traffic": "Heavy road traffic",
    }
    rec = {
        "id": rid,
        "category": body.category,
        "label": labels[body.category],
        "target": body.target.strip(),
        "note": body.note.strip(),
        "verification": "unverified_rider",
        "source_type": "observed",
        "created_at": now.isoformat(),
        "expires_at": (now + pd.Timedelta(minutes=45)).isoformat(),
        "minutes_left": 45,
    }
    return _save_state(rid, "v3_rider_report", rec)


@full_router.post("/models/retrain")
def trigger_retrain(x_admin_token: str | None = Header(default=None)) -> dict[str, Any]:
    """Run automated continual retraining with Model A champion/challenger validation gate."""
    _check_admin_token(x_admin_token)
    matched_dir = _latest_matched_dir()
    if matched_dir is None:
        raise HTTPException(503, "No matched stop events available for retraining.")
    se = pd.read_parquet(matched_dir / "stop_events.parquet")
    hw_path = matched_dir / "headways.parquet"
    hw = pd.read_parquet(hw_path) if hw_path.exists() else None
    result = run_retraining_cycle(
        se,
        headways=hw,
        artifacts_dir=_artifacts_root(),
        model_cards_dir=Path(os.getenv("MODEL_CARDS_DIR", "docs/MODEL_CARDS")),
    )
    return result


@full_router.post("/models/rollback")
def trigger_rollback(x_admin_token: str | None = Header(default=None)) -> dict[str, Any]:
    """Roll back the active Model A champion to the previous promoted version."""
    _check_admin_token(x_admin_token)
    try:
        return rollback_champion(artifacts_dir=_artifacts_root())
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from None


@full_router.post("/db/init-postgis")
def init_postgis(x_admin_token: str | None = Header(default=None)) -> dict[str, Any]:
    """Initialize PostgreSQL + PostGIS tables if PG* env vars are configured."""
    _check_admin_token(x_admin_token)
    if not postgres_configured():
        return {"initialized": False, "backend": "sqlite", "message": "PostgreSQL environment variables are not set; using local SQLite."}
    ok = ensure_postgis_schema()
    return {"initialized": ok, "backend": "postgis"}


def _live_counts_by_route() -> dict[str, int]:
    files = _latest_positions_files(1)
    if not files:
        return {}
    df = pd.read_parquet(files[-1], columns=["route_id"])
    counts: dict[str, int] = {}
    for rid, cnt in df["route_id"].dropna().astype(str).value_counts().items():
        counts[str(rid)] = int(cnt)
    return counts


@full_router.get("/routes/search")
def search_routes(
    q: str = Query(default="", max_length=80),
    mode: Literal["all", "bus", "metro"] = "all",
    limit: int = Query(24, ge=1, le=100),
) -> dict[str, Any]:
    """Search Delhi bus route numbers and Metro lines, prioritizing live routes."""
    net = _get_network()
    live_counts = _live_counts_by_route()
    tokens = [t for t in q.strip().lower().split() if t]
    rows: list[tuple[int, int, str, dict[str, Any]]] = []

    for rid, seq in net.route_stops.items():
        meta = net.route_meta.get(rid, {"short_name": rid, "long_name": "", "mode": "bus"})
        rmode = meta.get("mode", "bus")
        if mode != "all" and rmode != mode:
            continue
        short = str(meta.get("short_name") or rid)
        long_name = str(meta.get("long_name") or "")
        raw_rid = rid.split(":", 1)[1] if ":" in rid else rid
        hay = f"{short} {raw_rid} {long_name} {rmode}".lower()
        if tokens and not all(t in hay for t in tokens):
            continue
        live_n = live_counts.get(raw_rid, 0) or live_counts.get(short, 0)
        exact_boost = 0 if (tokens and (short.lower() == tokens[0] or raw_rid.lower() == tokens[0])) else 1
        mode_rank = 0 if (live_n > 0 or rmode == "metro") else 1
        rows.append(
            (
                exact_boost,
                mode_rank,
                f"{-live_n:06d}_{short}",
                {
                    "route_id": rid,
                    "short_name": short,
                    "long_name": long_name,
                    "mode": rmode,
                    "stop_count": len(seq),
                    "live_buses": live_n,
                    "source_type": "observed" if live_n > 0 else "scheduled",
                },
            )
        )

    rows.sort(key=lambda x: (x[0], x[1], x[2]))
    return {"items": [r[3] for r in rows[:limit]], "total_matching": len(rows)}


@full_router.get("/routes/{route_id}/track")
def track_route(route_id: str) -> dict[str, Any]:
    """Live tracking, ordered stops, next-stop arrivals, and predictions/estimates for a route or Metro line."""
    net = _get_network()
    key = route_id.strip()
    resolved_rid: str | None = None
    for cand in (key, f"bus:{key}", f"metro:{key}"):
        if cand in net.route_stops:
            resolved_rid = cand
            break
    if resolved_rid is None:
        key_low = key.lower()
        for rid, meta in net.route_meta.items():
            if str(meta.get("short_name", "")).strip().lower() == key_low:
                resolved_rid = rid
                break
    if resolved_rid is None:
        raise HTTPException(404, f"Route or Metro line '{route_id}' was not found on the Delhi network.")

    seq = net.route_stops[resolved_rid]
    meta = net.route_meta.get(resolved_rid, {"short_name": resolved_rid, "long_name": "", "mode": "bus"})
    rmode = meta.get("mode", "bus")
    short = str(meta.get("short_name") or resolved_rid)
    raw_rid = resolved_rid.split(":", 1)[1] if ":" in resolved_rid else resolved_rid

    bundle = _get_arrival_bundle()
    now_ist = pd.Timestamp.now(tz="Asia/Kolkata")
    now_utc = now_ist.tz_convert("UTC")

    sched_steps = [0.0]
    for u, v in zip(seq[:-1], seq[1:]):
        sched_steps.append(float(net.segment_sched_s.get((resolved_rid, u, v), 120.0)))
    total_sched_s = max(60.0, sum(sched_steps))

    if len(seq) >= 2:
        tot_p10, tot_p50, tot_p90, has_live_model, pred_src = _predict_bus_leg(net, resolved_rid, seq, now_utc, bundle)
    else:
        tot_p10, tot_p50, tot_p90, has_live_model, pred_src = total_sched_s * 0.85, total_sched_s, total_sched_s * 1.25, False, "scheduled"

    r10 = tot_p10 / total_sched_s
    r50 = tot_p50 / total_sched_s
    r90 = tot_p90 / total_sched_s

    stops_out: list[dict[str, Any]] = []
    cum_p10 = cum_p50 = cum_p90 = 0.0
    stop_coords_only: list[list[float]] = []
    for idx, sid in enumerate(seq):
        if sid not in net.stop_coords:
            continue
        lat, lon, sname, _ = net.stop_coords[sid]
        step_sched = sched_steps[idx]
        cum_p10 += step_sched * r10
        cum_p50 += step_sched * r50
        cum_p90 += step_sched * r90
        lift_info = net.station_lifts.get(sname.strip().lower()) if rmode == "metro" else None
        stops_out.append(
            {
                "seq": idx + 1,
                "stop_id": sid,
                "stop_name": sname,
                "lat": lat,
                "lon": lon,
                "step_s": round(step_sched * r50, 1),
                "cum_p10_s": round(cum_p10, 1),
                "cum_p50_s": round(cum_p50, 1),
                "cum_p90_s": round(cum_p90, 1),
                "has_lift": bool(lift_info and lift_info.get("has_lift")) if lift_info is not None else None,
            }
        )
        stop_coords_only.append([round(lon, 5), round(lat, 5)])

    # Prefer detailed shapes.txt geometry when present
    shape_coords: list[list[float]] | None = None
    for feat in _load_clean_route_shapes(str(_data_root())):
        if feat["properties"].get("route_id") == resolved_rid or (
            feat["properties"].get("mode") == rmode and feat["properties"].get("short_name") == short
        ):
            shape_coords = feat["geometry"]["coordinates"]
            break
    if not shape_coords:
        shape_coords = stop_coords_only

    # Live vehicles & upcoming-stop ETAs for bus routes
    tracked_buses: list[dict[str, Any]] = []
    if rmode == "bus":
        files = _latest_positions_files(2)
        if files:
            all_live, _, _ = compute_live_kinematics(files, limit=1500)
            target_keys = {raw_rid, short}
            matching_live = [v for v in all_live if str(v.get("route_id") or "") in target_keys]
            for bus in matching_live[:20]:
                blat, blon = float(bus["lat"]), float(bus["lon"])
                best_idx = 0
                best_dist_m = float("inf")
                for i, st in enumerate(stops_out):
                    d_m, _ = _haversine_and_bearing(blat, blon, st["lat"], st["lon"])
                    if d_m < best_dist_m:
                        best_dist_m = d_m
                        best_idx = i

                next_idx = min(best_idx + 1, len(stops_out) - 1) if (best_dist_m <= 160.0 and best_idx + 1 < len(stops_out)) else best_idx
                next_st = stops_out[next_idx] if stops_out else None
                speed_kmh = bus.get("speed_kmh")
                eff_mps = max(2.8, min(14.0, (float(speed_kmh) / 3.6) if speed_kmh and float(speed_kmh) > 3.0 else 5.0))

                upcoming: list[dict[str, Any]] = []
                if next_st is not None:
                    d_next_m, _ = _haversine_and_bearing(blat, blon, next_st["lat"], next_st["lon"])
                    running_s = max(20.0, d_next_m / eff_mps)
                    base_cum = next_st["cum_p50_s"]
                    for k in range(next_idx, min(len(stops_out), next_idx + 5)):
                        st_k = stops_out[k]
                        offset_s = max(0.0, st_k["cum_p50_s"] - base_cum)
                        eta_p50 = round(running_s + offset_s, 0)
                        eta_p10 = round(max(10.0, eta_p50 * 0.8), 0)
                        eta_p90 = round(eta_p50 * 1.25, 0)
                        eta_clock = (now_ist + pd.Timedelta(seconds=eta_p50)).strftime("%I:%M %p").lstrip("0")
                        upcoming.append(
                            {
                                "seq": st_k["seq"],
                                "stop_id": st_k["stop_id"],
                                "stop_name": st_k["stop_name"],
                                "eta_s": eta_p50,
                                "p10_s": eta_p10,
                                "p90_s": eta_p90,
                                "eta_ist": eta_clock,
                            }
                        )

                tracked_buses.append(
                    {
                        "vehicle_id": bus["vehicle_id"],
                        "lat": blat,
                        "lon": blon,
                        "speed_kmh": speed_kmh,
                        "bearing_deg": bus.get("bearing_deg"),
                        "feed_ts": bus["feed_ts"],
                        "nearest_stop_name": stops_out[best_idx]["stop_name"] if stops_out else None,
                        "next_stop_name": next_st["stop_name"] if next_st else None,
                        "eta_next_stop_s": upcoming[0]["eta_s"] if upcoming else None,
                        "upcoming_stops": upcoming,
                    }
                )

    reliability: dict[str, Any] | None = None
    matched_dir = _latest_matched_dir()
    if rmode == "bus" and matched_dir and (matched_dir / "stop_events.parquet").exists():
        se = pd.read_parquet(matched_dir / "stop_events.parquet")
        hw_path = matched_dir / "headways.parquet"
        hw = pd.read_parquet(hw_path) if hw_path.exists() else pd.DataFrame(columns=["route_id", "headway_seconds"])
        reliability = compute_route_reliability(raw_rid, stop_events=se, headways=hw)

    sched_hw_s = float(net.route_headway_s.get(resolved_rid, 300.0 if rmode == "metro" else 600.0))
    return {
        "route_id": resolved_rid,
        "short_name": short,
        "long_name": meta.get("long_name", ""),
        "mode": rmode,
        "source_type": "observed" if tracked_buses else ("predicted" if has_live_model else "scheduled"),
        "prediction_source": pred_src,
        "has_live_model": has_live_model,
        "scheduled_headway_s": round(sched_hw_s, 1),
        "total_duration_s": {"p10": round(tot_p10, 1), "p50": round(tot_p50, 1), "p90": round(tot_p90, 1)},
        "coordinates": shape_coords,
        "stops": stops_out,
        "live_buses": tracked_buses,
        "reliability": reliability,
        "live_note": (
            f"{len(tracked_buses)} bus(es) active right now on route {short}."
            if rmode == "bus" and tracked_buses
            else (
                "No live GPS buses reported on this route in the latest poll; showing scheduled + historical timings."
                if rmode == "bus"
                else "DMRC Metro uses scheduled train intervals (live train GPS is not published)."
            )
        ),
    }

