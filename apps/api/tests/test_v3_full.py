"""Integration tests for MOSAIC v3.1 Tier 1-3 FastAPI endpoints."""

from __future__ import annotations

import json
from pathlib import Path
import time

from fastapi.testclient import TestClient
import pandas as pd

from app import main
from mosaic_ml.arrival_model import train_arrival_models
from mosaic_ml.registry import save_artifact


def test_v3_full_planner_alerts_scenarios_advisory_evaluation(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    art_dir = tmp_path / "artifacts"
    monkeypatch.setenv("MOSAIC_DATA_DIR", str(data_dir))
    monkeypatch.setenv("ARTIFACTS_DIR", str(art_dir))
    monkeypatch.setattr(main, "DB", str(tmp_path / "test_full.db"))
    monkeypatch.setenv("MOSAIC_DB", str(tmp_path / "test_full.db"))

    # Static processed GTFS
    bus = data_dir / "processed" / "gtfs_static" / "mdb-3666-202611231654"
    bus.mkdir(parents=True)
    pd.DataFrame(
        [
            {"stop_id": "S1", "stop_name": "Kashmere Gate", "stop_lat": 28.667, "stop_lon": 77.228},
            {"stop_id": "S2", "stop_name": "ITO", "stop_lat": 28.628, "stop_lon": 77.241},
            {"stop_id": "S3", "stop_name": "Nehru Place", "stop_lat": 28.549, "stop_lon": 77.251},
        ]
    ).to_parquet(bus / "stops.parquet", index=False)
    pd.DataFrame([{"route_id": "295", "route_short_name": "295", "route_long_name": "KG to NP"}]).to_parquet(
        bus / "routes.parquet", index=False
    )
    pd.DataFrame(
        [{"route_id": "295", "trip_id": "295_FULL_08_00"}, {"route_id": "295", "trip_id": "295_FULL_08_15"}]
    ).to_parquet(bus / "trips.parquet", index=False)
    pd.DataFrame(
        [
            {"route_id": "295", "from_stop_id": "S1", "to_stop_id": "S2", "length_m": 4500.0, "scheduled_run_time_s": 600.0},
            {"route_id": "295", "from_stop_id": "S2", "to_stop_id": "S3", "length_m": 8500.0, "scheduled_run_time_s": 1100.0},
        ]
    ).to_parquet(bus / "segments_scheduled.parquet", index=False)

    # Matched observed data
    matched = data_dir / "processed" / "matched" / "latest"
    matched.mkdir(parents=True)
    timestamps = pd.date_range("2026-11-26T07:00:00Z", periods=30, freq="4min")
    se_rows = []
    for i, ts in enumerate(timestamps):
        seq = (i % 3) + 1
        se_rows.append(
            {
                "trip_id": f"T{i // 3}",
                "route_id": "295",
                "vehicle_id": "V1",
                "stop_id": f"S{seq}",
                "from_stop_id": f"S{seq - 1}" if seq > 1 else None,
                "stop_sequence": seq,
                "segment_length_m": 4500.0 if seq > 1 else None,
                "scheduled_arrival": ts,
                "actual_arrival": ts,
                "run_time_seconds": None if seq == 1 else 620.0 + (i % 4) * 20.0,
                "source_type": "observed",
            }
        )
    pd.DataFrame(se_rows).to_parquet(matched / "stop_events.parquet", index=False)
    pd.DataFrame(
        [{"route_id": "295", "stop_id": "S2", "actual_arrival": "2026-11-26T08:00:00Z", "headway_seconds": 300.0 + i * 50.0, "source_type": "observed"} for i in range(12)]
    ).to_parquet(matched / "headways.parquet", index=False)

    # Trained Model A
    arr_df = pd.DataFrame(
        [
            {
                "observed_at": ts,
                "route_id": "295",
                "from_stop_id": "S1",
                "to_stop_id": "S2",
                "distance_remaining_m": 4500.0,
                "stop_seq": 2,
                "stops_remaining": 1,
                "current_speed_kmh": 18.0,
                "recent_speed_kmh": 18.0,
                "time_since_last_stop_s": 600.0,
                "prev_segment_run_time_s": 600.0,
                "recent_headway_s": 900.0,
                "scheduled_run_time_s": 600.0,
                "run_time_seconds": 620.0 + (i % 5) * 15.0,
                "source_type": "observed",
            }
            for i, ts in enumerate(timestamps)
        ]
    )
    bundle = train_arrival_models(arr_df, model_version="v_full", xgb_params={"n_estimators": 10, "max_depth": 2})
    save_artifact(bundle, name="model_a_arrival", version="v_full", artifacts_dir=art_dir)
    (art_dir / "registry_summary.json").write_text(
        json.dumps({"version": "v_full", "preliminary": True, "models": {"model_a_arrival": bundle.evaluation}}),
        encoding="utf-8",
    )

    client = TestClient(main.app)

    # GeoJSON & Plan
    assert client.get("/api/v1/network/geojson").json()["type"] == "FeatureCollection"
    plan = client.post("/api/v1/plan", json={"origin_stop_id": "bus:S1", "dest_stop_id": "bus:S3"}).json()
    assert plan["itineraries"]

    # Manual Closure Alert removes route/stop from Plan
    alert = client.post(
        "/api/v1/alerts",
        json={
            "alert_type": "station_closed",
            "entity_type": "stop",
            "entity_id": "bus:S2",
            "title": "ITO closure",
            "notice_text": "Closed per traffic notice",
            "source_url": "https://traffic.delhipolice.gov.in/",
            "notice_time": "2026-11-26T15:00:00+05:30",
        },
    ).json()
    replanned = client.post("/api/v1/plan", json={"origin_stop_id": "bus:S1", "dest_stop_id": "bus:S3"}).json()
    assert not replanned["itineraries"]
    assert replanned["removed_due_to_closures"]
    assert client.post(f"/api/v1/alerts/{alert['id']}/resolve").json()["status"] == "resolved"

    # Evaluation, Calibration, Scenarios, Advisory, Policies
    assert client.get("/api/v1/evaluation/summary").json()["replay"]["evaluated_journeys"] >= 1
    assert client.get("/api/v1/simulation/calibration").json()["total_routes"] == 1

    scen = client.post("/api/v1/scenarios/v3", json={"template": "road_closure", "route_id": "295", "n_resamples": 10}).json()
    run_info = client.post(f"/api/v1/scenarios/v3/{scen['id']}/run").json()
    for _ in range(25):
        if client.get(f"/api/v1/jobs/{run_info['job_id']}").json()["status"] == "succeeded":
            break
        time.sleep(0.1)
    assert client.get(f"/api/v1/scenarios/v3/{scen['id']}/results").json()["provenance"]["source_type"] == "simulated"

    adv = client.get("/api/v1/advisory?route_id=295&leader_gap_s=200").json()
    assert 0 < adv["hold_seconds"] <= 90
    assert "Advisory only" in adv["disclaimer"]
    assert client.get("/api/v1/policies").json()["shipped_policy"] in {"rule_baseline", "offline_rl"}

    # Live GPS kinematics from two consecutive polls
    vp_dir = data_dir / "raw" / "vehicle_positions" / "2026-11-26"
    vp_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [{"vehicle_id": "DL1PD1", "trip_id": "T1", "route_id": "295", "lat": 28.610, "lon": 77.200, "speed": 0.0, "occupancy": None, "feed_ts": "2026-11-26T09:00:00Z"}]
    ).to_parquet(vp_dir / "positions_090000.parquet", index=False)
    pd.DataFrame(
        [{"vehicle_id": "DL1PD1", "trip_id": "T1", "route_id": "295", "lat": 28.612, "lon": 77.200, "speed": 0.0, "occupancy": None, "feed_ts": "2026-11-26T09:00:30Z"}]
    ).to_parquet(vp_dir / "positions_090030.parquet", index=False)
    live = client.get("/api/v1/vehicles/live").json()
    assert live["items"]
    assert live["items"][0]["speed_kmh"] > 15.0
    assert live["items"][0]["bearing_deg"] is not None

    # Models history, continual retrain, and DB status
    assert client.get("/api/v1/models/history").json()["active"]["version"] == "v_full"
    retrain = client.post("/api/v1/models/retrain").json()
    assert "challenger_version" in retrain
    assert client.post("/api/v1/db/init-postgis").json()["backend"] == "sqlite"

    # Route search & live tracking (next stops + predictions/estimates)
    r_search = client.get("/api/v1/routes/search?q=295").json()
    assert r_search["items"]
    assert r_search["items"][0]["live_buses"] >= 1

    tracked = client.get("/api/v1/routes/bus:295/track").json()
    assert len(tracked["stops"]) >= 2
    assert tracked["live_buses"]
    assert tracked["live_buses"][0]["upcoming_stops"]
    assert tracked["live_buses"][0]["upcoming_stops"][0]["eta_s"] >= 20.0

    # Peak-hour forecast, rider reports, and auto-retrain toggle
    peak = client.get("/api/v1/forecast/routes?horizon=30&hour=9").json()
    assert peak["target_hour_ist"] == 9
    rep = client.post("/api/v1/reports", json={"category": "crowded_bus", "target": "Bus 295", "note": "Standing room only"}).json()
    assert rep["minutes_left"] == 45
    assert len(client.get("/api/v1/reports").json()["items"]) >= 1
    sched = client.post("/api/v1/models/auto-schedule", json={"enabled": True}).json()
    assert sched["enabled"] is True

    # Personal vehicle & mixed (Park & Ride) trip planning modes
    personal = client.post(
        "/api/v1/plan",
        json={"origin_latlon": [28.610, 77.200], "dest_latlon": [28.630, 77.220], "travel_mode": "personal"},
    ).json()
    assert personal["itineraries"]
    assert personal["itineraries"][0]["legs"][0]["mode"] == "drive"

    mixed = client.post(
        "/api/v1/plan",
        json={"origin_latlon": [28.590, 77.185], "dest_stop_id": "bus:S3", "travel_mode": "mixed"},
    ).json()
    assert mixed["itineraries"]


