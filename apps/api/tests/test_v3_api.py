"""Tests for MOSAIC v3.1 API router backed by trained artifacts and observed data."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
import pandas as pd

from app import main
from mosaic_ml.anomaly_model import AnomalyDetector
from mosaic_ml.arrival_model import train_arrival_models
from mosaic_ml.registry import save_artifact


def test_v3_endpoints_serve_trained_models_and_observed_data(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    art_dir = tmp_path / "artifacts"
    monkeypatch.setenv("MOSAIC_DATA_DIR", str(data_dir))
    monkeypatch.setenv("ARTIFACTS_DIR", str(art_dir))

    # Minimal collector health + latest positions parquet
    vp_dir = data_dir / "raw" / "vehicle_positions" / "2026-11-26"
    vp_dir.mkdir(parents=True)
    (data_dir / "raw" / "collector_health.json").write_text(
        json.dumps({"status": "healthy", "rows_last_poll": 2}), encoding="utf-8"
    )
    pos = pd.DataFrame(
        [
            {
                "vehicle_id": "V1",
                "trip_id": "295_13_30",
                "route_id": "295",
                "lat": 28.61,
                "lon": 77.20,
                "speed": 5.0,
                "occupancy": None,
                "feed_ts": "2026-11-26T08:00:00Z",
                "source_type": "observed",
            }
        ]
    )
    pos.to_parquet(vp_dir / "positions_20261126T080000Z.parquet", index=False)

    # Minimal matched stop_events + headways
    matched_dir = data_dir / "processed" / "matched" / "latest"
    matched_dir.mkdir(parents=True)
    timestamps = pd.date_range("2026-11-26T07:00:00Z", periods=30, freq="2min")
    rows = []
    for i, ts in enumerate(timestamps):
        rows.append(
            {
                "trip_id": f"T{i // 3}",
                "route_id": "295",
                "vehicle_id": "V1",
                "stop_id": f"S{(i % 3) + 1}",
                "from_stop_id": "S1",
                "stop_sequence": (i % 3) + 1,
                "segment_length_m": 450.0,
                "scheduled_arrival": ts,
                "actual_arrival": ts,
                "run_time_seconds": None if (i % 3) == 0 else 90.0 + (i % 4) * 5.0,
                "source_type": "observed",
            }
        )
    se = pd.DataFrame(rows)
    se.to_parquet(matched_dir / "stop_events.parquet", index=False)
    pd.DataFrame(
        [
            {
                "route_id": "295",
                "stop_id": "S2",
                "actual_arrival": "2026-11-26T07:05:00Z",
                "headway_seconds": 600.0,
                "source_type": "observed",
            }
        ]
    ).to_parquet(matched_dir / "headways.parquet", index=False)

    # Train tiny Model A + Model C artifacts
    arrival_df = pd.DataFrame(
        [
            {
                "observed_at": ts,
                "route_id": "295",
                "from_stop_id": "S1",
                "to_stop_id": "S2",
                "distance_remaining_m": 450.0,
                "stop_seq": 2,
                "stops_remaining": 1,
                "current_speed_kmh": 18.0,
                "recent_speed_kmh": 18.0,
                "time_since_last_stop_s": 90.0,
                "prev_segment_run_time_s": 90.0,
                "recent_headway_s": 600.0,
                "scheduled_run_time_s": 90.0,
                "run_time_seconds": 95.0 + (i % 5) * 4.0,
                "source_type": "observed",
            }
            for i, ts in enumerate(timestamps)
        ]
    )
    bundle = train_arrival_models(arrival_df, model_version="v_test", xgb_params={"n_estimators": 10, "max_depth": 2})
    save_artifact(bundle, name="model_a_arrival", version="v_test", artifacts_dir=art_dir)

    anom_df = pd.DataFrame(
        [
            {
                "observed_at": ts,
                "vehicle_id": "V1",
                "route_id": "295",
                "speed_kmh": 18.0,
                "run_time_ratio": 1.0,
                "headway_ratio": 1.0,
                "segment_speed_drop": 0.0,
                "source_type": "observed",
            }
            for ts in timestamps[:15]
        ]
    )
    det = AnomalyDetector(model_version="v_test").fit(anom_df)
    save_artifact(det, name="model_c_anomaly", version="v_test", artifacts_dir=art_dir)

    (art_dir / "registry_summary.json").write_text(
        json.dumps({"version": "v_test", "preliminary": True, "models": {"model_a_arrival": bundle.evaluation}}),
        encoding="utf-8",
    )

    client = TestClient(main.app)
    assert client.get("/api/v1/data/status").json()["collector"]["status"] == "healthy"
    assert client.get("/api/v1/vehicles/live").json()["items"][0]["occupancy"] is None
    assert client.get("/api/v1/routes/295/reliability").json()["matched_stop_events"] == 30
    assert client.get("/api/v1/models").json()["items"][0]["version"] == "v_test"
    fc = client.get("/api/v1/forecast/routes?horizon=30").json()
    assert fc["source_type"] == "predicted"
    assert fc["items"][0]["route_id"] == "295"
    assert client.get("/api/v1/anomalies").json()["source_type"] == "predicted"

