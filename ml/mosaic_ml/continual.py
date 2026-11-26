"""Scheduled continual retraining, champion/challenger gate, drift & rollback (§11.3)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import pandas as pd

from mosaic_ml.advisory import compute_drift_report
from mosaic_ml.arrival_model import evaluate_arrival_models, train_arrival_models
from mosaic_ml.datasets import build_arrival_training_frame
from mosaic_ml.registry import load_artifact, save_artifact, write_model_card


def _log_path(artifacts_dir: Path) -> Path:
    return artifacts_dir / "continual_log.json"


def read_continual_log(artifacts_dir: str | Path) -> list[dict[str, Any]]:
    path = _log_path(Path(artifacts_dir))
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _append_log(artifacts_dir: Path, entry: dict[str, Any]) -> None:
    log = read_continual_log(artifacts_dir)
    log.insert(0, entry)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    _log_path(artifacts_dir).write_text(json.dumps(log[:50], indent=2), encoding="utf-8")


def run_retraining_cycle(
    stop_events: pd.DataFrame,
    *,
    headways: pd.DataFrame | None = None,
    weather: pd.DataFrame | None = None,
    artifacts_dir: str | Path = "artifacts",
    model_cards_dir: str | Path = "docs/MODEL_CARDS",
) -> dict[str, Any]:
    """Train a challenger Model A and promote only if it beats the current champion (§11.3)."""
    art_root = Path(artifacts_dir)
    reg_path = art_root / "registry_summary.json"
    current_reg = json.loads(reg_path.read_text(encoding="utf-8")) if reg_path.exists() else {}
    current_version = current_reg.get("version")

    arrival_df = build_arrival_training_frame(stop_events, headways=headways, weather=weather)
    if len(arrival_df) < 20:
        raise ValueError("Need at least 20 observed segment samples for retraining cycle.")

    challenger_version = f"v_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    challenger = train_arrival_models(arrival_df, model_version=challenger_version)
    challenger_mae = float(challenger.evaluation["xgboost"]["mae_s"])
    med_mae = float(challenger.evaluation["historical_median"]["mae_s"])

    # Evaluate existing champion on the exact latest test window if available
    champion_mae: float | None = None
    if current_version:
        champ_path = art_root / "model_a_arrival" / current_version / "model.joblib"
        if champ_path.exists():
            champ_bundle = load_artifact(champ_path)
            tail = arrival_df.sort_values("observed_at").iloc[int(len(arrival_df) * 0.8) :]
            champ_eval = evaluate_arrival_models(
                tail,
                timetable_baseline=champ_bundle.timetable_baseline,
                median_baseline=champ_bundle.median_baseline,
                xgb_model=champ_bundle.xgb_model,
            )
            champion_mae = float(champ_eval[champ_bundle.recommended_model]["mae_s"])

    promoted = champion_mae is None or challenger_mae <= champion_mae
    best_challenger_mae = min(challenger_mae, med_mae)
    drift = compute_drift_report(
        champion_mae if champion_mae is not None else best_challenger_mae,
        [best_challenger_mae],
    )

    if promoted:
        save_artifact(
            challenger,
            name="model_a_arrival",
            version=challenger_version,
            artifacts_dir=art_root,
            metadata=challenger.evaluation,
        )
        ts_series = pd.to_datetime(arrival_df["observed_at"], utc=True)
        unique_days = int(ts_series.dt.tz_convert("Asia/Kolkata").dt.date.nunique())
        write_model_card(
            model_name="model_a_arrival",
            version=challenger_version,
            output_dir=model_cards_dir,
            data_window=f"{arrival_df['observed_at'].min()} -> {arrival_df['observed_at'].max()}",
            row_counts=challenger.evaluation["split_counts"],
            coverage_note=f"Promoted via continual gate ({unique_days} day(s)).",
            metrics=challenger.evaluation,
            limitations=[f"Trained on {unique_days} service day(s)."],
        )
        if current_reg:
            current_reg["previous_version"] = current_version
            current_reg["version"] = challenger_version
            current_reg["preliminary"] = unique_days < 21
            current_reg["service_days"] = unique_days
            current_reg.setdefault("models", {})["model_a_arrival"] = challenger.evaluation
            reg_path.write_text(json.dumps(current_reg, indent=2), encoding="utf-8")
        else:
            reg_path.write_text(
                json.dumps(
                    {
                        "version": challenger_version,
                        "previous_version": None,
                        "preliminary": unique_days < 21,
                        "service_days": unique_days,
                        "models": {"model_a_arrival": challenger.evaluation},
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

    entry = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "challenger_version": challenger_version,
        "previous_version": current_version,
        "challenger_mae_s": round(challenger_mae, 2),
        "champion_mae_s": round(champion_mae, 2) if champion_mae is not None else None,
        "promoted": promoted,
        "reason": (
            f"Promoted {challenger_version}: MAE {challenger_mae:.1f}s <= champion {champion_mae:.1f}s"
            if promoted and champion_mae is not None
            else ("Promoted initial challenger" if promoted else f"Kept {current_version}: challenger MAE {challenger_mae:.1f}s > champion {champion_mae:.1f}s")
        ),
        "drift": drift,
    }
    _append_log(art_root, entry)
    return entry


def rollback_champion(artifacts_dir: str | Path = "artifacts") -> dict[str, Any]:
    """Roll registry active version back to `previous_version` (§11.3)."""
    art_root = Path(artifacts_dir)
    reg_path = art_root / "registry_summary.json"
    if not reg_path.exists():
        raise FileNotFoundError("registry_summary.json not found.")
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    prev = reg.get("previous_version")
    if not prev:
        raise ValueError("No previous_version recorded for rollback.")
    if not (art_root / "model_a_arrival" / prev / "model.joblib").exists():
        raise FileNotFoundError(f"Previous artifact {prev} not found.")

    rolled_from = reg.get("version")
    reg["version"] = prev
    reg["previous_version"] = rolled_from
    reg_path.write_text(json.dumps(reg, indent=2), encoding="utf-8")

    entry = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "action": "rollback",
        "rolled_from": rolled_from,
        "restored_version": prev,
        "promoted": False,
        "reason": f"Rolled back active model from {rolled_from} to {prev}.",
    }
    _append_log(art_root, entry)
    return entry
