"""Unit tests for Planner, Replay Backtest, Trace-Driven Simulator, and Hold Advisory."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from mosaic_ml.advisory import compute_drift_report, compute_hold_advice, evaluate_holding_policies
from mosaic_ml.arrival_model import train_arrival_models
from mosaic_ml.planner import load_planner_network, plan_journeys
from mosaic_ml.replay import run_journey_replay_backtest
from mosaic_ml.segment_model import build_segment_travel_stats
from mosaic_ml.simulator import ScenarioSpec, TraceDrivenSimulator, calibrate_simulator, run_what_if_scenario


def _build_tiny_processed_gtfs(root: Path) -> None:
    bus = root / "mdb-3666-202611231654"
    metro = root / "mdb-3668-202611231654"
    bus.mkdir(parents=True)
    metro.mkdir(parents=True)

    pd.DataFrame(
        [
            {"stop_id": "B1", "stop_name": "Origin Chowk", "stop_lat": 28.610, "stop_lon": 77.200},
            {"stop_id": "B2", "stop_name": "Hub Gate", "stop_lat": 28.615, "stop_lon": 77.205},
            {"stop_id": "B3", "stop_name": "End Nagar", "stop_lat": 28.620, "stop_lon": 77.210},
        ]
    ).to_parquet(bus / "stops.parquet", index=False)
    pd.DataFrame([{"route_id": "295", "route_short_name": "295", "route_long_name": "Origin to End"}]).to_parquet(
        bus / "routes.parquet", index=False
    )
    pd.DataFrame(
        [
            {"route_id": "295", "trip_id": "295_FULL_08_00"},
            {"route_id": "295", "trip_id": "295_FULL_08_15"},
        ]
    ).to_parquet(bus / "trips.parquet", index=False)
    pd.DataFrame(
        [
            {"route_id": "295", "from_stop_id": "B1", "to_stop_id": "B2", "length_m": 700.0, "scheduled_run_time_s": 140.0},
            {"route_id": "295", "from_stop_id": "B2", "to_stop_id": "B3", "length_m": 700.0, "scheduled_run_time_s": 140.0},
        ]
    ).to_parquet(bus / "segments_scheduled.parquet", index=False)

    pd.DataFrame(
        [
            {"stop_id": "M1", "stop_name": "Hub Metro", "stop_lat": 28.6152, "stop_lon": 77.2052},
            {"stop_id": "M2", "stop_name": "Civic Metro", "stop_lat": 28.6250, "stop_lon": 77.2150},
        ]
    ).to_parquet(metro / "stops.parquet", index=False)
    pd.DataFrame([{"route_id": "YEL", "route_short_name": "Yellow", "route_long_name": "Hub to Civic"}]).to_parquet(
        metro / "routes.parquet", index=False
    )
    pd.DataFrame([{"route_id": "YEL", "trip_id": "Y_08_05"}]).to_parquet(metro / "trips.parquet", index=False)
    pd.DataFrame(
        [{"route_id": "YEL", "from_stop_id": "M1", "to_stop_id": "M2", "length_m": 1500.0, "scheduled_run_time_s": 180.0}]
    ).to_parquet(metro / "segments_scheduled.parquet", index=False)


def test_multimodal_planner_and_closure_override(tmp_path: Path) -> None:
    _build_tiny_processed_gtfs(tmp_path)
    net = load_planner_network(tmp_path)
    res = plan_journeys(net, origin_stop_id="bus:B1", dest_stop_id="metro:M2", preset="Most reliable")
    assert res["itineraries"]
    best = res["itineraries"][0]
    assert best["transfers"] == 1
    assert best["legs"][0]["mode"] == "bus"
    assert best["legs"][1]["mode"] == "metro"
    assert best["legs"][1]["scheduled_only"] is True

    # Ban metro station M1 -> must exclude itinerary and report reason
    closed = plan_journeys(net, origin_stop_id="bus:B1", dest_stop_id="metro:M2", banned_stops={"metro:M1"})
    assert not closed["itineraries"]
    assert closed["removed_due_to_closures"]


def test_simulator_determinism_calibration_replay_and_advisory() -> None:
    timestamps = pd.date_range("2026-11-26T07:00:00Z", periods=30, freq="4min")
    se_rows = []
    for i, ts in enumerate(timestamps):
        tid = f"T{i // 3}"
        seq = (i % 3) + 1
        se_rows.append(
            {
                "trip_id": tid,
                "route_id": "295",
                "vehicle_id": "V1",
                "stop_id": f"S{seq}",
                "from_stop_id": f"S{seq - 1}" if seq > 1 else None,
                "stop_sequence": seq,
                "segment_length_m": 500.0 if seq > 1 else None,
                "scheduled_arrival": ts,
                "actual_arrival": ts,
                "run_time_seconds": None if seq == 1 else 100.0 + (i % 4) * 10.0,
                "source_type": "observed",
            }
        )
    se = pd.DataFrame(se_rows)
    seg_model = build_segment_travel_stats(se, min_observations=2)
    sim = TraceDrivenSimulator(seg_model)
    r1 = sim.run([("S1->S2", 110.0), ("S2->S3", 110.0)], 900.0, None, "resample", seed=7)
    r2 = sim.run([("S1->S2", 110.0), ("S2->S3", 110.0)], 900.0, None, "resample", seed=7)
    assert r1 == r2

    cal = calibrate_simulator(se, seg_model)
    assert cal["total_routes"] == 1

    scen = run_what_if_scenario(
        se,
        seg_model,
        ScenarioSpec(template="road_closure", route_id="295", n_resamples=10, detour_penalty_s=240.0),
        calibration=cal,
    )
    assert scen["deltas"]["run_time_s"] > 0
    assert scen["provenance"]["source_type"] == "simulated"

    # Replay backtest
    arr_df = pd.DataFrame(
        [
            {
                "observed_at": ts,
                "route_id": "295",
                "from_stop_id": "S1",
                "to_stop_id": "S2",
                "distance_remaining_m": 500.0,
                "stop_seq": 2,
                "stops_remaining": 1,
                "current_speed_kmh": 18.0,
                "recent_speed_kmh": 18.0,
                "time_since_last_stop_s": 100.0,
                "prev_segment_run_time_s": 100.0,
                "recent_headway_s": 900.0,
                "scheduled_run_time_s": 100.0,
                "run_time_seconds": 105.0 + (i % 5) * 8.0,
                "source_type": "observed",
            }
            for i, ts in enumerate(timestamps)
        ]
    )
    bundle = train_arrival_models(arr_df, xgb_params={"n_estimators": 10, "max_depth": 2})
    replay = run_journey_replay_backtest(se, bundle)
    assert replay["evaluated_journeys"] >= 1

    # Advisory safety guards + policy evaluation + drift
    safe_stop = compute_hold_advice(route_id="295", stop_id="S1", leader_gap_s=200.0, follower_gap_s=900.0, hazard_at_stop=True)
    assert safe_stop["hold_seconds"] == 0
    hold = compute_hold_advice(route_id="295", stop_id="S1", leader_gap_s=200.0, follower_gap_s=900.0)
    assert 0 < hold["hold_seconds"] <= 90
    assert "Advisory only" in hold["disclaimer"]

    hw_df = pd.DataFrame({"headway_seconds": [400.0, 1100.0, 500.0, 950.0, 300.0, 1200.0] * 3})
    pol = evaluate_holding_policies(hw_df, n_seeds=10)
    assert pol["shipped_policy"] in {"rule_baseline", "offline_rl"}

    drift = compute_drift_report(40.0, [80.0, 90.0])
    assert drift["drift_detected"] is True


def test_step_free_planner_coordinates_accessibility_grid_and_continual(tmp_path: Path) -> None:
    from mosaic_ml.continual import read_continual_log, rollback_champion, run_retraining_cycle

    _build_tiny_processed_gtfs(tmp_path)
    # Add lift pathway for Metro M1 -> M2 route (mdb-3667 GTFS Pathways, pathway_mode == 5 -> lift)
    pw_dir = tmp_path / "mdb-3667-202611231654"
    pw_dir.mkdir(parents=True)
    pd.DataFrame(
        [
            {"stop_id": "ST_M1", "stop_name": "Hub Metro", "location_type": "1", "parent_station": ""},
            {"stop_id": "ST_M2", "stop_name": "Civic Metro", "location_type": "1", "parent_station": ""},
            {"stop_id": "P_M1", "stop_name": "Hub Platform", "location_type": "0", "parent_station": "ST_M1"},
            {"stop_id": "P_M2", "stop_name": "Civic Platform", "location_type": "0", "parent_station": "ST_M2"},
        ]
    ).to_parquet(pw_dir / "stops.parquet", index=False)
    pd.DataFrame(
        [
            {"from_stop_id": "P_M1", "to_stop_id": "ST_M1", "pathway_mode": 5, "traversal_time": 40.0},
            {"from_stop_id": "P_M2", "to_stop_id": "ST_M2", "pathway_mode": 5, "traversal_time": 42.0},
        ]
    ).to_parquet(pw_dir / "pathways.parquet", index=False)

    net = load_planner_network(tmp_path)
    res = plan_journeys(net, origin_stop_id="bus:B1", dest_stop_id="metro:M2", step_free=True)
    assert res["itineraries"]
    best = res["itineraries"][0]
    assert all(len(leg["coordinates"]) >= 2 for leg in best["legs"])
    metro_leg = [l for l in best["legs"] if l["mode"] == "metro"][0]
    assert metro_leg["step_free_lifts"] is True
    assert "Station lifts mapped" in metro_leg["accessibility_note"]

    # Address/landmark coordinates surface Metro and explicit walk leg
    walk_res = plan_journeys(net, origin_latlon=(28.609, 77.199), dest_latlon=(28.625, 77.215))
    assert walk_res["itineraries"]
    assert any(l["mode"] == "walk" for l in walk_res["itineraries"][0]["legs"])

    # Verify 12-hub accessibility_grid on simulator output
    timestamps = pd.date_range("2026-11-26T07:00:00Z", periods=45, freq="4min")
    se_rows = [
        {
            "trip_id": f"T{i // 3}",
            "route_id": "295",
            "vehicle_id": "V1",
            "stop_id": f"S{(i % 3) + 1}",
            "from_stop_id": f"S{max(1, (i % 3))}",
            "stop_sequence": (i % 3) + 1,
            "observed_at": ts.isoformat(),
            "scheduled_arrival": ts.isoformat(),
            "actual_arrival": (ts + pd.Timedelta(seconds=10 * i)).isoformat(),
            "segment_length_m": 650.0,
            "run_time_seconds": None if (i % 3) == 0 else 180.0 + (i % 4) * 20.0,
            "delay_seconds": 60.0 + i * 2.0,
            "source_type": "observed",
        }
        for i, ts in enumerate(timestamps)
    ]
    se_df = pd.DataFrame(se_rows)
    seg_m = build_segment_travel_stats(se_df, min_observations=2)
    sim = run_what_if_scenario(
        se_df,
        seg_m,
        ScenarioSpec(template="metro_closure", route_id="295", n_resamples=8, metro_target="Rajiv Chowk"),
    )
    assert len(sim["accessibility_grid"]) == 12
    assert all({"hub", "baseline_min", "scenario_min", "delta_min", "status"} <= set(r) for r in sim["accessibility_grid"])

    # Verify continual retraining + rollback
    art_dir = tmp_path / "artifacts"
    cards_dir = tmp_path / "cards"
    r1 = run_retraining_cycle(se_df, artifacts_dir=art_dir, model_cards_dir=cards_dir)
    assert r1["promoted"] is True
    assert len(read_continual_log(art_dir)) == 1
    with pytest.raises(ValueError):
        rollback_champion(art_dir)

    # Verify fare estimation + late-night service warning
    night = plan_journeys(net, origin_stop_id="bus:B1", dest_stop_id="metro:M2", depart_at="2026-11-26T23:30:00+05:30")
    assert night["service_warning"] and "Late-night" in night["service_warning"]
    assert night["itineraries"][0]["est_fare_inr"] >= 10


def test_personal_vehicle_and_mixed_park_and_ride(tmp_path: Path) -> None:
    _build_tiny_processed_gtfs(tmp_path)
    net = load_planner_network(tmp_path)

    personal = plan_journeys(
        net,
        origin_latlon=(28.609, 77.199),
        dest_latlon=(28.635, 77.225),
        travel_mode="personal",
    )
    assert personal["provenance"]["source_type"] == "estimated"
    assert personal["itineraries"]
    best_personal = personal["itineraries"][0]
    assert best_personal["mode_badge"] == "Personal vehicle (direct)"
    assert best_personal["legs"][0]["mode"] == "drive"
    assert len(best_personal["legs"][0]["coordinates"]) >= 2
    assert best_personal["est_fare_inr"] > 0

    mixed = plan_journeys(
        net,
        origin_latlon=(28.595, 77.185),
        dest_stop_id="metro:M2",
        travel_mode="mixed",
    )
    assert mixed["itineraries"]
    park_and_ride = [it for it in mixed["itineraries"] if str(it.get("mode_badge", "")).startswith("Park & Ride")]
    assert park_and_ride
    modes = {leg["mode"] for leg in park_and_ride[0]["legs"]}
    assert {"drive", "metro"} <= modes


