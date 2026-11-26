"""MOSAIC v3.1 dedicated ML package (Delhi, real data only)."""

from mosaic_ml.advisory import (
    compute_drift_report,
    compute_hold_advice,
    evaluate_holding_policies,
)
from mosaic_ml.anomaly_model import AnomalyDetector, AnomalyReport
from mosaic_ml.arrival_model import (
    ArrivalModelBundle,
    ArrivalPrediction,
    HistoricalMedianBaseline,
    TimetableBaseline,
    evaluate_arrival_models,
    train_arrival_models,
)
from mosaic_ml.continual import (
    read_continual_log,
    rollback_champion,
    run_retraining_cycle,
)
from mosaic_ml.contracts import (
    ALLOWED_SOURCE_TYPES,
    ProvenanceLabel,
    SourceType,
    assert_observed_only,
)
from mosaic_ml.datasets import (
    build_anomaly_telemetry_frame,
    build_arrival_training_frame,
)
from mosaic_ml.gtfs_static import StaticFeedAudit, ingest_static_gtfs, write_data_audit_md
from mosaic_ml.matching import (
    MatchSummary,
    compute_headways,
    match_positions_to_stops,
    parse_gtfs_time_seconds,
)
from mosaic_ml.metrics import (
    bunching_rate,
    headway_cv,
    interval_coverage,
    mae,
    random_arrival_expected_wait,
    rmse,
)
from mosaic_ml.planner import PlannerNetwork, load_planner_network, plan_journeys
from mosaic_ml.registry import load_artifact, save_artifact, write_model_card
from mosaic_ml.reliability import compute_route_reliability, scheduled_headway_for_route
from mosaic_ml.replay import run_journey_replay_backtest
from mosaic_ml.segment_model import SegmentTravelModel, build_segment_travel_stats
from mosaic_ml.simulator import (
    SCENARIO_TEMPLATES,
    ScenarioSpec,
    TraceDrivenSimulator,
    calibrate_simulator,
    run_what_if_scenario,
)
from mosaic_ml.splits import ChronologicalSplit, chronological_split

__all__ = [
    "ALLOWED_SOURCE_TYPES",
    "AnomalyDetector",
    "AnomalyReport",
    "ArrivalModelBundle",
    "ArrivalPrediction",
    "ChronologicalSplit",
    "HistoricalMedianBaseline",
    "MatchSummary",
    "ProvenanceLabel",
    "SegmentTravelModel",
    "SourceType",
    "TimetableBaseline",
    "assert_observed_only",
    "build_segment_travel_stats",
    "bunching_rate",
    "chronological_split",
    "compute_headways",
    "evaluate_arrival_models",
    "headway_cv",
    "interval_coverage",
    "load_artifact",
    "mae",
    "match_positions_to_stops",
    "parse_gtfs_time_seconds",
    "random_arrival_expected_wait",
    "read_continual_log",
    "rmse",
    "rollback_champion",
    "run_retraining_cycle",
    "save_artifact",
    "train_arrival_models",
    "write_model_card",
]

