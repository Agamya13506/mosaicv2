"""Artifact registry and Model Card Markdown generator (§6)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import joblib


def save_artifact(
    artifact: Any,
    *,
    name: str,
    version: str,
    artifacts_dir: str | Path,
    metadata: dict[str, Any] | None = None,
) -> Path:
    """Persist a trained model bundle + JSON metadata sidecar."""
    target_dir = Path(artifacts_dir) / name / version
    target_dir.mkdir(parents=True, exist_ok=True)
    model_path = target_dir / "model.joblib"
    meta_path = target_dir / "metadata.json"

    joblib.dump(artifact, model_path)
    payload = {
        "name": name,
        "version": version,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "artifact_path": str(model_path),
        **(metadata or {}),
    }
    meta_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return model_path


def load_artifact(model_path: str | Path) -> Any:
    """Load a persisted model artifact via joblib."""
    return joblib.load(Path(model_path))


def write_model_card(
    *,
    model_name: str,
    version: str,
    output_dir: str | Path,
    data_window: str,
    row_counts: dict[str, int],
    coverage_note: str,
    metrics: dict[str, Any],
    limitations: list[str],
) -> Path:
    """Generate a Markdown model card in docs/MODEL_CARDS/ (§6)."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    card_path = out_dir / f"{model_name}.md"

    limitation_lines = "\n".join(f"- {item}" for item in limitations)
    metrics_json = json.dumps(metrics, indent=2)
    counts_json = json.dumps(row_counts, indent=2)

    content = f"""# Model Card: {model_name} (`{version}`)

**Generated:** {datetime.now(timezone.utc).isoformat()}
**Training source policy:** `observed` real Delhi transit records only (PRD v3.1 Rule 3)

## Data Window & Counts
- **Window:** {data_window}
- **Coverage:** {coverage_note}

```json
{counts_json}
```

## Evaluation vs Baselines (Chronological Holdout)
```json
{metrics_json}
```

## Limitations & Disclosures
{limitation_lines}
"""
    card_path.write_text(content, encoding="utf-8")
    return card_path

