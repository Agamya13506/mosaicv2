"""Unit tests for observed dataset builders and route reliability analytics."""

from __future__ import annotations

import pandas as pd
import pytest

from mosaic_ml.datasets import build_anomaly_telemetry_frame, build_arrival_training_frame
from mosaic_ml.reliability import compute_route_reliability


def test_build_arrival_training_frame_and_reliability() -> None:
    stop_events = pd.DataFrame(
        [
            {
                "trip_id": "T1",
                "route_id": "R1",
                "vehicle_id": "V1",
                "stop_id": "S1",
                "from_stop_id": None,
                "stop_sequence": 1,
                "segment_length_m": None,
                "scheduled_arrival": "2026-11-26T08:00:00Z",
                "actual_arrival": "2026-11-26T08:01:00Z",
                "run_time_seconds": None,
                "source_type": "observed",
            },
            {
                "trip_id": "T1",
                "route_id": "R1",
                "vehicle_id": "V1",
                "stop_id": "S2",
                "from_stop_id": "S1",
                "stop_sequence": 2,
                "segment_length_m": 500.0,
                "scheduled_arrival": "2026-11-26T08:02:00Z",
                "actual_arrival": "2026-11-26T08:03:00Z",
                "run_time_seconds": 120.0,
                "source_type": "observed",
            },
            {
                "trip_id": "T1",
                "route_id": "R1",
                "vehicle_id": "V1",
                "stop_id": "S3",
                "from_stop_id": "S2",
                "stop_sequence": 3,
                "segment_length_m": 600.0,
                "scheduled_arrival": "2026-11-26T08:04:00Z",
                "actual_arrival": "2026-11-26T08:05:30Z",
                "run_time_seconds": 150.0,
                "source_type": "observed",
            },
        ]
    )
    headways = pd.DataFrame(
        [
            {
                "route_id": "R1",
                "stop_id": "S2",
                "actual_arrival": "2026-11-26T08:02:30Z",
                "headway_seconds": 600.0,
                "source_type": "observed",
            }
        ]
    )

    frame = build_arrival_training_frame(stop_events, headways)
    assert len(frame) == 2
    assert (frame["source_type"] == "observed").all()
    assert frame.loc[1, "prev_segment_run_time_s"] == pytest.approx(120.0)
    assert frame.loc[1, "recent_headway_s"] == pytest.approx(600.0)

    rel = compute_route_reliability("R1", stop_events=stop_events, headways=headways)
    assert rel["matched_stop_events"] == 3
    assert rel["expected_random_wait_s"] == pytest.approx(300.0)
    assert rel["run_time_spread"]["p50_s"] == pytest.approx(135.0)


def test_build_anomaly_telemetry_frame() -> None:
    pos = pd.DataFrame(
        [
            {
                "vehicle_id": "V1",
                "route_id": "R1",
                "feed_ts": "2026-11-26T08:00:00Z",
                "lat": 28.610,
                "lon": 77.200,
                "speed": 5.0,
                "source_type": "observed",
            },
            {
                "vehicle_id": "V1",
                "route_id": "R1",
                "feed_ts": "2026-11-26T08:02:00Z",
                "lat": 28.615,
                "lon": 77.200,
                "speed": 0.0,
                "source_type": "observed",
            },
        ]
    )
    stops = pd.DataFrame([{"stop_id": "S1", "stop_lat": 28.610, "stop_lon": 77.200}])
    tel = build_anomaly_telemetry_frame(pos, stops=stops)
    assert len(tel) == 2
    assert (tel["source_type"] == "observed").all()
    assert tel.loc[1, "dist_to_nearest_stop_m"] > 400.0


def test_zero_placeholder_speed_falls_back_to_gps_speed() -> None:
    pos = pd.DataFrame(
        [
            {
                "vehicle_id": "V1",
                "route_id": "R1",
                "poll_ts": "2026-11-26T08:00:05Z",
                "feed_ts": "2026-11-26T08:00:00Z",
                "lat": 28.6100,
                "lon": 77.2000,
                "speed": 0.0,
                "source_type": "observed",
            },
            {
                "vehicle_id": "V1",
                "route_id": "R1",
                "poll_ts": "2026-11-26T08:01:05Z",
                "feed_ts": "2026-11-26T08:01:00Z",
                "lat": 28.6130,
                "lon": 77.2000,
                "speed": 0.0,
                "source_type": "observed",
            },
        ]
    )
    tel = build_anomaly_telemetry_frame(pos)
    assert tel.loc[1, "speed_kmh"] > 15.0
    assert tel.loc[1, "telemetry_age_s"] == pytest.approx(5.0)


def test_no_future_headway_or_weather_leakage_and_route_headway() -> None:
    stop_events = pd.DataFrame(
        [
            {
                "trip_id": "T1",
                "route_id": "R1",
                "vehicle_id": "V1",
                "stop_id": "S1",
                "from_stop_id": None,
                "stop_sequence": 1,
                "segment_length_m": None,
                "scheduled_arrival": "2026-11-26T08:00:00Z",
                "actual_arrival": "2026-11-26T08:00:00Z",
                "run_time_seconds": None,
                "source_type": "observed",
            },
            {
                "trip_id": "T1",
                "route_id": "R1",
                "vehicle_id": "V1",
                "stop_id": "S2",
                "from_stop_id": "S1",
                "stop_sequence": 2,
                "segment_length_m": 500.0,
                "scheduled_arrival": "2026-11-26T08:05:00Z",
                "actual_arrival": "2026-11-26T08:05:00Z",
                "run_time_seconds": 300.0,
                "source_type": "observed",
            },
        ]
    )
    # Headway recorded at 08:03 (AFTER origin 08:00, BEFORE destination 08:05) must NOT leak
    headways = pd.DataFrame(
        [
            {
                "route_id": "R1",
                "stop_id": "S1",
                "actual_arrival": "2026-11-26T08:03:00Z",
                "headway_seconds": 777.0,
                "source_type": "observed",
            }
        ]
    )
    # Weather recorded at 08:20 (AFTER origin 08:00) must NOT leak
    weather = pd.DataFrame(
        [
            {
                "ts": "2026-11-26T08:20:00Z",
                "rain_mm": 9.9,
                "temp_c": 25.0,
                "wind_kmh": 10.0,
                "visibility_km": 4.0,
                "source_type": "observed",
            }
        ]
    )
    frame = build_arrival_training_frame(stop_events, headways=headways, weather=weather)
    assert pd.isna(frame.loc[0, "recent_headway_s"])
    assert pd.isna(frame.loc[0, "rain_mm"])

    trips_df = pd.DataFrame(
        [
            {"route_id": "R1", "trip_id": "R1_FULL_08_00"},
            {"route_id": "R1", "trip_id": "R1_FULL_08_20"},
            {"route_id": "R1", "trip_id": "R1_FULL_08_40"},
        ]
    )
    rel = compute_route_reliability("R1", stop_events=stop_events, headways=headways, trips_df=trips_df)
    assert rel["scheduled_headway_s"] == pytest.approx(1200.0)
    assert rel["scheduled_headway_source"] == "route_trips"

