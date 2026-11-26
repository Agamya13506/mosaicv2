"""Model A: Actual arrival & run-time prediction with baselines and uncertainty (§6.1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from xgboost import XGBRegressor

from mosaic_ml.contracts import ProvenanceLabel, assert_observed_only
from mosaic_ml.features import ARRIVAL_FEATURE_COLUMNS, extract_arrival_features, hour_band
from mosaic_ml.metrics import interval_coverage, mae, rmse
from mosaic_ml.splits import ChronologicalSplit, chronological_split


@dataclass(frozen=True, slots=True)
class ArrivalPrediction:
    """Predicted actual run time (seconds) with empirical P10-P90 interval."""

    predicted_run_time_s: float
    p10_s: float
    p50_s: float
    p90_s: float
    model_used: str
    provenance: ProvenanceLabel


class TimetableBaseline:
    """Baseline 1: published static GTFS scheduled run time (low-trust estimate)."""

    def fit(self, df: pd.DataFrame) -> "TimetableBaseline":
        self.global_median_ = float(
            pd.to_numeric(df["run_time_seconds"], errors="coerce").median()
        )
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        if "scheduled_run_time_s" in df.columns:
            sched = pd.to_numeric(df["scheduled_run_time_s"], errors="coerce")
            return sched.fillna(self.global_median_).to_numpy(dtype=float)
        return np.full(len(df), self.global_median_, dtype=float)


class HistoricalMedianBaseline:
    """Baseline 2 (primary benchmark): historical median run time by segment & hour band."""

    def fit(self, df: pd.DataFrame) -> "HistoricalMedianBaseline":
        assert_observed_only(df, context="HistoricalMedianBaseline.fit")
        work = df.copy()
        work["_band"] = _derive_hour_band(work)
        work["_target"] = pd.to_numeric(work["run_time_seconds"], errors="coerce")
        work = work.dropna(subset=["_target"])

        self.global_median_: float = float(work["_target"].median())
        self.route_medians_: dict[str, float] = {
            str(k): float(v)
            for k, v in work.groupby("route_id")["_target"].median().items()
        }
        if {"from_stop_id", "to_stop_id"}.issubset(work.columns):
            self.seg_band_medians_: dict[tuple[str, str, str, str], float] = {
                (str(r), str(f), str(t), str(b)): float(v)
                for (r, f, t, b), v in work.groupby(
                    ["route_id", "from_stop_id", "to_stop_id", "_band"]
                )["_target"].median().items()
            }
            self.seg_medians_: dict[tuple[str, str, str], float] = {
                (str(r), str(f), str(t)): float(v)
                for (r, f, t), v in work.groupby(
                    ["route_id", "from_stop_id", "to_stop_id"]
                )["_target"].median().items()
            }
        else:
            self.seg_band_medians_ = {}
            self.seg_medians_ = {}
        self.route_band_medians_: dict[tuple[str, str], float] = {
            (str(r), str(b)): float(v)
            for (r, b), v in work.groupby(["route_id", "_band"])["_target"].median().items()
        }
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        bands = _derive_hour_band(df)
        has_stops = {"from_stop_id", "to_stop_id"}.issubset(df.columns)
        preds = np.empty(len(df), dtype=float)
        routes = df["route_id"].astype(str).to_numpy()
        band_vals = bands.to_numpy()

        if has_stops:
            from_s = df["from_stop_id"].astype(str).to_numpy()
            to_s = df["to_stop_id"].astype(str).to_numpy()
        else:
            from_s = to_s = None

        for i in range(len(df)):
            r = routes[i]
            b = str(band_vals[i])
            if has_stops and from_s is not None and to_s is not None:
                val = self.seg_band_medians_.get((r, from_s[i], to_s[i], b))
                if val is not None:
                    preds[i] = val
                    continue
                val = self.seg_medians_.get((r, from_s[i], to_s[i]))
                if val is not None:
                    preds[i] = val
                    continue
            val = self.route_band_medians_.get((r, b))
            if val is not None:
                preds[i] = val
                continue
            preds[i] = self.route_medians_.get(r, self.global_median_)
        return preds


@dataclass
class ArrivalModelBundle:
    """Trained Model A bundle including baselines, XGBoost, residual quantiles, and metrics."""

    model_version: str
    timetable_baseline: TimetableBaseline
    median_baseline: HistoricalMedianBaseline
    xgb_model: XGBRegressor
    residual_quantiles: dict[tuple[str, str], tuple[float, float, float]]
    global_residual_quantiles: tuple[float, float, float]
    recommended_model: str
    evaluation: dict[str, Any] = field(default_factory=dict)

    def predict_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        """Predict run times + P10/P50/P90 intervals for a dataframe of candidate legs."""
        if df.empty:
            return pd.DataFrame(
                columns=[
                    "predicted_run_time_s",
                    "p10_s",
                    "p50_s",
                    "p90_s",
                    "model_used",
                    "source_type",
                ]
            )

        work = df.copy()
        median_pred = self.median_baseline.predict(work)
        work["hist_median_remaining_s"] = median_pred

        if self.recommended_model == "xgboost":
            feats = extract_arrival_features(
                work, fallback_median_s=self.median_baseline.global_median_
            )
            point = np.maximum(0.0, self.xgb_model.predict(feats))
        else:
            point = np.maximum(0.0, median_pred)

        bands = _derive_hour_band(work).to_numpy()
        routes = work["route_id"].astype(str).to_numpy()

        p10 = np.empty(len(work), dtype=float)
        p50 = np.empty(len(work), dtype=float)
        p90 = np.empty(len(work), dtype=float)
        for i in range(len(work)):
            q10, q50, q90 = self.residual_quantiles.get(
                (routes[i], str(bands[i])), self.global_residual_quantiles
            )
            p10[i] = max(0.0, point[i] + q10)
            p50[i] = max(p10[i], point[i] + q50)
            p90[i] = max(p50[i], point[i] + q90)

        return pd.DataFrame(
            {
                "predicted_run_time_s": point,
                "p10_s": p10,
                "p50_s": p50,
                "p90_s": p90,
                "model_used": self.recommended_model,
                "source_type": "predicted",
            },
            index=df.index,
        )

    def predict_one(self, row: dict[str, Any]) -> ArrivalPrediction:
        """Predict arrival run time for a single bus leg dictionary."""
        pred_df = self.predict_frame(pd.DataFrame([row]))
        rec = pred_df.iloc[0]
        return ArrivalPrediction(
            predicted_run_time_s=float(rec["predicted_run_time_s"]),
            p10_s=float(rec["p10_s"]),
            p50_s=float(rec["p50_s"]),
            p90_s=float(rec["p90_s"]),
            model_used=str(rec["model_used"]),
            provenance=ProvenanceLabel(
                source_type="predicted",
                source_id=f"model_a:{self.model_version}",
                model_version=self.model_version,
            ),
        )


def train_arrival_models(
    df: pd.DataFrame,
    *,
    model_version: str = "model_a_v1",
    time_col: str = "observed_at",
    purge_gap_seconds: int = 300,
    xgb_params: dict[str, Any] | None = None,
) -> ArrivalModelBundle:
    """Train TimetableBaseline, HistoricalMedianBaseline, and XGBoost on observed data (§6.1)."""
    assert_observed_only(df, context="train_arrival_models")
    clean = df.dropna(subset=["run_time_seconds", "route_id"]).copy()
    clean["run_time_seconds"] = pd.to_numeric(clean["run_time_seconds"], errors="coerce")
    clean = clean[clean["run_time_seconds"] > 0].copy()

    split: ChronologicalSplit = chronological_split(
        clean, time_col=time_col, purge_gap_seconds=purge_gap_seconds
    )

    tt_base = TimetableBaseline().fit(split.train)
    med_base = HistoricalMedianBaseline().fit(split.train)

    train_work = split.train.copy()
    val_work = split.validation.copy()
    train_work["hist_median_remaining_s"] = med_base.predict(train_work)
    val_work["hist_median_remaining_s"] = med_base.predict(val_work)

    x_train = extract_arrival_features(train_work, fallback_median_s=med_base.global_median_)
    y_train = train_work["run_time_seconds"].to_numpy(dtype=float)

    x_val = extract_arrival_features(val_work, fallback_median_s=med_base.global_median_)
    y_val = val_work["run_time_seconds"].to_numpy(dtype=float)

    params: dict[str, Any] = {
        "n_estimators": 200,
        "max_depth": 5,
        "learning_rate": 0.05,
        "subsample": 0.85,
        "colsample_bytree": 0.85,
        "random_state": 42,
        "n_jobs": 4,
    }
    if xgb_params:
        params.update(xgb_params)

    xgb = XGBRegressor(**params)
    xgb.fit(x_train, y_train)

    val_pred_xgb = np.maximum(0.0, xgb.predict(x_val))
    val_pred_med = val_work["hist_median_remaining_s"].to_numpy(dtype=float)

    # Select model strictly on the validation split (test split is held out for final reporting only)
    val_mae_xgb = mae(y_val, val_pred_xgb)
    val_mae_med = mae(y_val, val_pred_med)
    beats_median_val = val_mae_xgb < val_mae_med
    recommended = "xgboost" if beats_median_val else "historical_median"

    # Compute empirical validation residual quantiles from the chosen predictor
    chosen_val_pred = val_pred_xgb if beats_median_val else val_pred_med
    residuals = y_val - chosen_val_pred
    global_q = _quantiles(residuals)

    val_bands = _derive_hour_band(val_work)
    grouped_q: dict[tuple[str, str], tuple[float, float, float]] = {}
    res_df = pd.DataFrame(
        {
            "route_id": val_work["route_id"].astype(str),
            "band": val_bands.astype(str),
            "res": residuals,
        }
    )
    for (r, b), grp in res_df.groupby(["route_id", "band"]):
        if len(grp) >= 5:
            grouped_q[(str(r), str(b))] = _quantiles(grp["res"].to_numpy(dtype=float))

    bundle = ArrivalModelBundle(
        model_version=model_version,
        timetable_baseline=tt_base,
        median_baseline=med_base,
        xgb_model=xgb,
        residual_quantiles=grouped_q,
        global_residual_quantiles=global_q,
        recommended_model=recommended,
        evaluation={},
    )

    # Final unbiased evaluation on held-out test set
    test_eval = evaluate_arrival_models(
        split.test,
        timetable_baseline=tt_base,
        median_baseline=med_base,
        xgb_model=xgb,
    )
    test_preds = bundle.predict_frame(split.test)
    y_test = split.test["run_time_seconds"].to_numpy(dtype=float)
    test_eval["interval_coverage_80pct"] = interval_coverage(
        y_test, test_preds["p10_s"], test_preds["p90_s"]
    )
    test_eval["validation_mae_s"] = {
        "historical_median": val_mae_med,
        "xgboost": val_mae_xgb,
    }
    test_eval["beats_median_baseline"] = (
        test_eval["xgboost"]["mae_s"] < test_eval["historical_median"]["mae_s"]
    )
    test_eval["selected_on_validation"] = recommended
    test_eval["recommended_model"] = recommended
    test_eval["split_counts"] = {
        "train": len(split.train),
        "validation": len(split.validation),
        "test": len(split.test),
    }
    test_eval["train_end_utc"] = split.train_end.isoformat()
    test_eval["validation_end_utc"] = split.validation_end.isoformat()
    test_eval["feature_names"] = list(ARRIVAL_FEATURE_COLUMNS)
    bundle.evaluation = test_eval
    return bundle


def evaluate_arrival_models(
    test_df: pd.DataFrame,
    *,
    timetable_baseline: TimetableBaseline,
    median_baseline: HistoricalMedianBaseline,
    xgb_model: XGBRegressor,
) -> dict[str, Any]:
    """Evaluate timetable, historical median, and XGBoost on a held-out observed test set."""
    assert_observed_only(test_df, context="evaluate_arrival_models")
    work = test_df.copy()
    y_true = work["run_time_seconds"].to_numpy(dtype=float)

    tt_pred = timetable_baseline.predict(work)
    med_pred = median_baseline.predict(work)
    work["hist_median_remaining_s"] = med_pred
    x_test = extract_arrival_features(work, fallback_median_s=median_baseline.global_median_)
    xgb_pred = np.maximum(0.0, xgb_model.predict(x_test))

    return {
        "timetable": {"mae_s": mae(y_true, tt_pred), "rmse_s": rmse(y_true, tt_pred)},
        "historical_median": {"mae_s": mae(y_true, med_pred), "rmse_s": rmse(y_true, med_pred)},
        "xgboost": {"mae_s": mae(y_true, xgb_pred), "rmse_s": rmse(y_true, xgb_pred)},
    }


def _derive_hour_band(df: pd.DataFrame) -> pd.Series:
    time_col = "observed_at" if "observed_at" in df.columns else "actual_arrival"
    if time_col in df.columns:
        hours = pd.to_datetime(df[time_col], utc=True).dt.tz_convert("Asia/Kolkata").dt.hour
        return hour_band(hours)
    return pd.Series(["midday"] * len(df), index=df.index)


def _quantiles(residuals: np.ndarray) -> tuple[float, float, float]:
    q10, q50, q90 = np.quantile(residuals, [0.10, 0.50, 0.90])
    return float(q10), float(q50), float(q90)

