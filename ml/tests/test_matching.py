"""Unit tests for position-to-stop matching and headway metrics (hand-written fixtures)."""

from __future__ import annotations

import pandas as pd
import pytest

from mosaic_ml.matching import match_positions_to_stops, parse_gtfs_time_seconds
from mosaic_ml.metrics import bunching_rate, headway_cv, random_arrival_expected_wait


def _tiny_gtfs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    stops = pd.DataFrame(
        [
            {"stop_id": "S1", "stop_lat": 28.6100, "stop_lon": 77.2000},
            {"stop_id": "S2", "stop_lat": 28.6150, "stop_lon": 77.2000},
            {"stop_id": "S3", "stop_lat": 28.6200, "stop_lon": 77.2000},
        ]
    )
    trips = pd.DataFrame(
        [
            {"trip_id": "T1", "route_id": "R1"},
            {"trip_id": "T2", "route_id": "R1"},
        ]
    )
    stop_times = pd.DataFrame(
        [
            {"trip_id": "T1", "stop_id": "S1", "stop_sequence": 1, "arrival_time": "09:00:00"},
            {"trip_id": "T1", "stop_id": "S2", "stop_sequence": 2, "arrival_time": "09:03:00"},
            {"trip_id": "T1", "stop_id": "S3", "stop_sequence": 3, "arrival_time": "09:06:00"},
            {"trip_id": "T2", "stop_id": "S1", "stop_sequence": 1, "arrival_time": "24:10:00"},
            {"trip_id": "T2", "stop_id": "S2", "stop_sequence": 2, "arrival_time": "24:13:00"},
            {"trip_id": "T2", "stop_id": "S3", "stop_sequence": 3, "arrival_time": "24:16:00"},
        ]
    )
    return trips, stop_times, stops


def test_parse_gtfs_time_past_midnight() -> None:
    assert parse_gtfs_time_seconds("09:05:30") == 9 * 3600 + 5 * 60 + 30
    assert parse_gtfs_time_seconds("25:15:00") == 25 * 3600 + 15 * 60
    assert parse_gtfs_time_seconds(None) is None


def test_exact_match_interpolation_and_headways() -> None:
    trips, stop_times, stops = _tiny_gtfs()
    positions = pd.DataFrame(
        [
            {"vehicle_id": "V1", "trip_id": "T1", "route_id": "R1", "feed_ts": "2026-11-20T03:30:00Z", "lat": 28.6100, "lon": 77.2000},
            {"vehicle_id": "V1", "trip_id": "T1", "route_id": "R1", "feed_ts": "2026-11-20T03:32:00Z", "lat": 28.6140, "lon": 77.2000},
            {"vehicle_id": "V1", "trip_id": "T1", "route_id": "R1", "feed_ts": "2026-11-20T03:34:00Z", "lat": 28.6180, "lon": 77.2000},
            {"vehicle_id": "V1", "trip_id": "T1", "route_id": "R1", "feed_ts": "2026-11-20T03:36:00Z", "lat": 28.6200, "lon": 77.2000},
            # Second vehicle on T2 ~10 min later along same route
            {"vehicle_id": "V2", "trip_id": "T2", "route_id": "R1", "feed_ts": "2026-11-20T03:40:00Z", "lat": 28.6100, "lon": 77.2000},
            {"vehicle_id": "V2", "trip_id": "T2", "route_id": "R1", "feed_ts": "2026-11-20T03:44:00Z", "lat": 28.6200, "lon": 77.2000},
        ]
    )

    summary = match_positions_to_stops(positions, trips, stop_times, stops, max_gap_seconds=300)
    assert summary.matched_trips == 2
    assert summary.low_confidence_trips == 0
    assert summary.coverage_by_route["R1"] == 1.0
    assert not summary.stop_events.empty
    assert (summary.stop_events["source_type"] == "observed").all()

    # Headway between V1 and V2 at S1 is ~600s
    s1_hw = summary.headways[summary.headways["stop_id"] == "S1"]["headway_seconds"]
    assert pytest.approx(float(s1_hw.iloc[0]), abs=5.0) == 600.0


def test_fallback_match_flags_low_confidence_and_gps_gap_discards() -> None:
    trips, stop_times, stops = _tiny_gtfs()
    positions = pd.DataFrame(
        [
            {"vehicle_id": "V9", "trip_id": None, "route_id": "R1", "feed_ts": "2026-11-20T03:30:00Z", "lat": 28.6100, "lon": 77.2000},
            # Large 600s gap exceeds max_gap_seconds=180
            {"vehicle_id": "V9", "trip_id": None, "route_id": "R1", "feed_ts": "2026-11-20T03:40:00Z", "lat": 28.6200, "lon": 77.2000},
        ]
    )

    summary = match_positions_to_stops(positions, trips, stop_times, stops, max_gap_seconds=180)
    assert summary.low_confidence_trips == 1
    assert summary.discard_reasons.get("gps_gap_exceeded", 0) >= 1


def test_reliability_metrics() -> None:
    wait = random_arrival_expected_wait([600.0, 600.0])
    assert wait == pytest.approx(300.0)
    assert headway_cv([600.0, 600.0]) == pytest.approx(0.0)
    assert bunching_rate([100.0, 600.0, 600.0, 600.0], 600.0) == pytest.approx(0.25)


def test_shape_based_projection_matching() -> None:
    trips, stop_times, stops = _tiny_gtfs()
    trips["shape_id"] = "SHP1"
    shapes = pd.DataFrame(
        [
            {"shape_id": "SHP1", "shape_pt_sequence": 1, "shape_pt_lat": 28.610, "shape_pt_lon": 77.200},
            {"shape_id": "SHP1", "shape_pt_sequence": 2, "shape_pt_lat": 28.615, "shape_pt_lon": 77.202},
            {"shape_id": "SHP1", "shape_pt_sequence": 3, "shape_pt_lat": 28.620, "shape_pt_lon": 77.200},
        ]
    )
    positions = pd.DataFrame(
        [
            {"vehicle_id": "V1", "trip_id": "T1", "route_id": "R1", "feed_ts": "2026-11-20T03:00:00Z", "lat": 28.610, "lon": 77.200},
            {"vehicle_id": "V1", "trip_id": "T1", "route_id": "R1", "feed_ts": "2026-11-20T03:05:00Z", "lat": 28.615, "lon": 77.202},
            {"vehicle_id": "V1", "trip_id": "T1", "route_id": "R1", "feed_ts": "2026-11-20T03:10:00Z", "lat": 28.620, "lon": 77.200},
        ]
    )
    summary = match_positions_to_stops(positions, trips, stop_times, stops, shapes=shapes, service_date="2026-11-20")
    assert summary.matched_trips == 1
    assert len(summary.stop_events) == 3
    assert any("shapes.txt" in n for n in summary.notes)

