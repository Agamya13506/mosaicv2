"""Model C: Rule-based + Isolation Forest anomaly & closure detection (§6.3)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from mosaic_ml.contracts import ProvenanceLabel, assert_observed_only
from mosaic_ml.features import ANOMALY_FEATURE_COLUMNS, extract_anomaly_features

DISRUPTION_COPY = "behaviour consistent with a disruption"


@dataclass(frozen=True, slots=True)
class AnomalyEvent:
    """Detected unusual transit behaviour (never asserts a physical cause)."""

    entity_id: str
    entity_type: str  # vehicle | route | segment
    observed_at: str
    detector: str  # rule | isolation_forest | rule+isolation_forest
    triggered_rules: tuple[str, ...]
    anomaly_score: float
    confidence: float
    message: str  # Always phrased as "behaviour consistent with a disruption"
    provenance: ProvenanceLabel


@dataclass(frozen=True, slots=True)
class AnomalyReport:
    """Evaluation summary for Model C across real archived service days (§6.3)."""

    total_rows: int
    flagged_rows: int
    rule_flagged_rows: int
    ml_flagged_rows: int
    service_days: int
    flagged_per_day: float
    false_alarms_per_day: float | None
    official_alert_agreement: float | None
    events: list[AnomalyEvent] = field(default_factory=list)


class AnomalyDetector:
    """Combines operational rules with Isolation Forest on observed telemetry."""

    def __init__(
        self,
        *,
        model_version: str = "model_c_v1",
        contamination: float = 0.03,
        stopped_speed_kmh: float = 1.0,
        stopped_min_minutes: float = 4.0,
        min_stop_dist_m: float = 60.0,
        headway_gap_multiplier: float = 2.0,
        run_time_spike_multiplier: float = 2.0,
        stale_telemetry_seconds: float = 180.0,
        random_state: int = 42,
    ) -> None:
        self.model_version = model_version
        self.contamination = contamination
        self.stopped_speed_kmh = stopped_speed_kmh
        self.stopped_min_minutes = stopped_min_minutes
        self.min_stop_dist_m = min_stop_dist_m
        self.headway_gap_multiplier = headway_gap_multiplier
        self.run_time_spike_multiplier = run_time_spike_multiplier
        self.stale_telemetry_seconds = stale_telemetry_seconds
        self.random_state = random_state

        self.scaler = StandardScaler()
        self.forest = IsolationForest(
            n_estimators=150,
            contamination=contamination,
            random_state=random_state,
        )
        self.is_fitted = False

    def fit(self, df: pd.DataFrame) -> "AnomalyDetector":
        """Fit Isolation Forest strictly on observed telemetry rows."""
        assert_observed_only(df, context="AnomalyDetector.fit")
        x = extract_anomaly_features(df)
        x_scaled = self.scaler.fit_transform(x[list(ANOMALY_FEATURE_COLUMNS)])
        self.forest.fit(x_scaled)
        self.is_fitted = True
        return self

    def detect(self, df: pd.DataFrame) -> AnomalyReport:
        """Score observations using rules + fitted Isolation Forest."""
        if not self.is_fitted:
            raise RuntimeError("AnomalyDetector must be fitted before calling detect().")
        assert_observed_only(df, context="AnomalyDetector.detect")

        x = extract_anomaly_features(df)
        x_scaled = self.scaler.transform(x[list(ANOMALY_FEATURE_COLUMNS)])
        raw_scores = -self.forest.decision_function(x_scaled)
        ml_flags = self.forest.predict(x_scaled) == -1

        events: list[AnomalyEvent] = []
        rule_count = 0
        ml_count = 0

        ts_col = "observed_at" if "observed_at" in df.columns else "actual_arrival"
        ts_series = (
            pd.to_datetime(df[ts_col], utc=True)
            if ts_col in df.columns
            else pd.Series([pd.Timestamp.now(tz="UTC")] * len(df), index=df.index)
        )

        for idx, (_, row) in enumerate(df.iterrows()):
            rules = self._evaluate_rules(row)
            ml_flag = bool(ml_flags[idx])
            if rules:
                rule_count += 1
            if ml_flag:
                ml_count += 1
            if not rules and not ml_flag:
                continue

            detector = (
                "rule+isolation_forest"
                if (rules and ml_flag)
                else ("rule" if rules else "isolation_forest")
            )
            score = float(raw_scores[idx])
            ml_conf = float(np.clip(0.5 + score, 0.05, 0.99))
            conf = float(min(0.99, max(ml_conf, 0.65 + 0.1 * len(rules)))) if rules else ml_conf

            entity_id = str(
                row.get("vehicle_id")
                or row.get("segment_id")
                or row.get("route_id")
                or f"row_{idx}"
            )
            entity_type = (
                "vehicle"
                if pd.notna(row.get("vehicle_id"))
                else ("segment" if pd.notna(row.get("segment_id")) else "route")
            )
            events.append(
                AnomalyEvent(
                    entity_id=entity_id,
                    entity_type=entity_type,
                    observed_at=ts_series.iloc[idx].isoformat(),
                    detector=detector,
                    triggered_rules=tuple(rules),
                    anomaly_score=round(score, 4),
                    confidence=round(conf, 3),
                    message=f"{DISRUPTION_COPY} ({', '.join(rules) if rules else 'multivariate telemetry shift'})",
                    provenance=ProvenanceLabel(
                        source_type="predicted",
                        source_id=f"model_c:{self.model_version}",
                        model_version=self.model_version,
                        confidence=str(round(conf, 3)),
                    ),
                )
            )

        days = max(1, int(ts_series.dt.tz_convert("Asia/Kolkata").dt.date.nunique()))
        flagged = len(events)

        false_alarms_per_day: float | None = None
        if "is_confirmed_disruption" in df.columns:
            confirmed = df["is_confirmed_disruption"].fillna(False).astype(bool).to_numpy()
            flagged_mask = np.array(
                [bool(self._evaluate_rules(r)) or bool(ml_flags[i]) for i, (_, r) in enumerate(df.iterrows())]
            )
            false_alarms = int(np.sum(flagged_mask & ~confirmed))
            false_alarms_per_day = round(false_alarms / days, 3)

        agreement: float | None = None
        if "has_official_alert" in df.columns and df["has_official_alert"].any():
            official = df["has_official_alert"].fillna(False).astype(bool).to_numpy()
            flagged_mask = np.array(
                [bool(self._evaluate_rules(r)) or bool(ml_flags[i]) for i, (_, r) in enumerate(df.iterrows())]
            )
            agreement = round(float(np.sum(flagged_mask & official) / np.sum(official)), 4)

        return AnomalyReport(
            total_rows=len(df),
            flagged_rows=flagged,
            rule_flagged_rows=rule_count,
            ml_flagged_rows=ml_count,
            service_days=days,
            flagged_per_day=round(flagged / days, 3),
            false_alarms_per_day=false_alarms_per_day,
            official_alert_agreement=agreement,
            events=events,
        )

    def _evaluate_rules(self, row: pd.Series) -> list[str]:
        triggered: list[str] = []
        speed = _opt_float(row.get("speed_kmh"))
        stopped_min = _opt_float(row.get("stopped_minutes"))
        dist_stop = _opt_float(row.get("dist_to_nearest_stop_m"))
        if (
            speed is not None
            and stopped_min is not None
            and dist_stop is not None
            and speed <= self.stopped_speed_kmh
            and stopped_min >= self.stopped_min_minutes
            and dist_stop >= self.min_stop_dist_m
        ):
            triggered.append("stopped_away_from_stop")

        hw_ratio = _opt_float(row.get("headway_ratio"))
        if hw_ratio is not None and hw_ratio > self.headway_gap_multiplier:
            triggered.append("headway_gap")

        rt_ratio = _opt_float(row.get("run_time_ratio"))
        if rt_ratio is not None and rt_ratio > self.run_time_spike_multiplier:
            triggered.append("run_time_spike")

        stale_s = _opt_float(row.get("telemetry_age_s"))
        if stale_s is not None and stale_s > self.stale_telemetry_seconds:
            triggered.append("stale_telemetry")

        if bool(row.get("quiet_busy_segment", False)):
            triggered.append("quiet_busy_segment")

        return triggered


def _opt_float(value: Any) -> float | None:
    if value is None or pd.isna(value):
        return None
    return float(value)

