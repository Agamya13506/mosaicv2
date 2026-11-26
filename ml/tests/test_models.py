"""Unit tests for Models A, B, C and artifact registry (hand-written fixtures only)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from mosaic_ml.anomaly_model import DISRUPTION_COPY, AnomalyDetector
from mosaic_ml.arrival_model import train_arrival_models
from mosaic_ml.registry import load_artifact, save_artifact, write_model_card
from mosaic_ml.segment_model import build_segment_travel_stats


def _handwritten_arrival_df(n: int = 80) -> pd.DataFrame:
    timestamps = pd.date_range("2026-11-01T07:00:00Z", periods=n, freq="15min")
    rows = []
    for i, ts in enumerate(timestamps):
        dist = 1200.0 + (i % 4) * 300.0
        speed = 15.0 + (i % 5) * 2.0
        true_rt = dist / (speed / 3.6) + 25.0 + (i % 3) * 5.0
        rows.append(
            {
                "observed_at": ts,
                "route_id": "R1" if i % 2 == 0 else "R2",
                "from_stop_id": "S1",
                "to_stop_id": "S3",
                "distance_remaining_m": dist,
                "stop_seq": 2,
                "stops_remaining": 2,
                "current_speed_kmh": speed,
                "recent_speed_kmh": speed,
                "time_since_last_stop_s": 40.0,
                "prev_segment_run_time_s": 110.0,
                "recent_headway_s": 480.0,
                "scheduled_run_time_s": 150.0,  # constant-speed timetable estimate
                "run_time_seconds": true_rt,
                "source_type": "observed",
            }
        )
    return pd.DataFrame(rows)


def test_model_a_trains_evaluates_and_predicts_with_intervals(tmp_path: Path) -> None:
    df = _handwritten_arrival_df(80)
    bundle = train_arrival_models(
        df,
        model_version="test_v1",
        purge_gap_seconds=0,
        xgb_params={"n_estimators": 20, "max_depth": 3},
    )

    assert set(bundle.evaluation.keys()) >= {
        "timetable",
        "historical_median",
        "xgboost",
        "interval_coverage_80pct",
        "beats_median_baseline",
        "recommended_model",
    }
    pred = bundle.predict_one(df.iloc[-1].to_dict())
    assert pred.p10_s <= pred.p50_s <= pred.p90_s
    assert pred.provenance.source_type == "predicted"

    saved = save_artifact(
        bundle,
        name="model_a_arrival",
        version="test_v1",
        artifacts_dir=tmp_path / "artifacts",
        metadata=bundle.evaluation,
    )
    loaded = load_artifact(saved)
    assert loaded.model_version == "test_v1"

    card = write_model_card(
        model_name="model_a_arrival",
        version="test_v1",
        output_dir=tmp_path / "cards",
        data_window="2026-11-01 -> 2026-11-02",
        row_counts=bundle.evaluation["split_counts"],
        coverage_note="100% test fixture",
        metrics=bundle.evaluation,
        limitations=["Tiny unit test fixture"],
    )
    assert card.exists()
    assert "Chronological Holdout" in card.read_text(encoding="utf-8")


def test_model_b_fallback_hierarchy() -> None:
    df = pd.DataFrame(
        [
            {
                "segment_id": "S1->S2",
                "route_id": "R1",
                "actual_arrival": f"2026-11-02T03:{10 + i:02d}:00Z",  # 08:40+ IST -> am_peak, weekday
                "run_time_seconds": 100.0 + i * 5.0,
                "source_type": "observed",
            }
            for i in range(6)
        ]
    )
    meta = pd.DataFrame(
        [{"segment_id": "S9->S10", "length_m": 500.0, "free_flow_kmh": 18.0}]
    )
    model = build_segment_travel_stats(df, min_observations=5, segment_meta=meta)

    high = model.lookup("S1->S2", hour_band_name="am_peak", day_type="weekday", route_id="R1")
    assert high.fallback_level == "segment_hour_day"
    assert high.confidence == "high"

    med = model.lookup("S1->S2", hour_band_name="pm_peak", day_type="weekend", route_id="R1")
    assert med.fallback_level == "segment_all"
    assert med.confidence == "medium"

    low = model.lookup("S3->S4", hour_band_name="am_peak", day_type="weekday", route_id="R1")
    assert low.fallback_level == "route_hour"
    assert low.confidence == "low"

    osm = model.lookup("S9->S10", hour_band_name="pm_peak", day_type="weekend", route_id="R99")
    assert osm.fallback_level == "osm_free_flow"
    assert osm.confidence == "low_confidence"
    assert osm.p50_s == pytest.approx(100.0)


def test_model_c_rules_and_isolation_forest_copy() -> None:
    normal = pd.DataFrame(
        [
            {
                "observed_at": f"2026-11-10T0{3 + (i % 4)}:{i:02d}:00Z",
                "vehicle_id": f"V{i % 3}",
                "route_id": "R1",
                "speed_kmh": 20.0 + (i % 3),
                "run_time_ratio": 1.0,
                "headway_ratio": 1.0,
                "segment_speed_drop": 0.0,
                "stopped_minutes": 0.0,
                "dist_to_nearest_stop_m": 20.0,
                "telemetry_age_s": 25.0,
                "is_confirmed_disruption": False,
                "source_type": "observed",
            }
            for i in range(25)
        ]
    )
    anomaly_row = pd.DataFrame(
        [
            {
                "observed_at": "2026-11-10T07:30:00Z",
                "vehicle_id": "V99",
                "route_id": "R1",
                "speed_kmh": 0.0,
                "run_time_ratio": 3.2,
                "headway_ratio": 2.8,
                "segment_speed_drop": 0.85,
                "stopped_minutes": 7.0,
                "dist_to_nearest_stop_m": 150.0,
                "telemetry_age_s": 25.0,
                "is_confirmed_disruption": True,
                "source_type": "observed",
            }
        ]
    )
    detector = AnomalyDetector(contamination=0.05).fit(normal)
    report = detector.detect(pd.concat([normal, anomaly_row], ignore_index=True))

    assert report.rule_flagged_rows >= 1
    assert report.false_alarms_per_day is not None
    v99_events = [e for e in report.events if e.entity_id == "V99"]
    assert v99_events
    assert DISRUPTION_COPY in v99_events[0].message
    assert "stopped_away_from_stop" in v99_events[0].triggered_rules
    assert "accident" not in v99_events[0].message.lower()

