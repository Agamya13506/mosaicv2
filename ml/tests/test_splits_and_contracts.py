"""Unit tests for provenance guards and zero-leakage chronological splits."""

from __future__ import annotations

import pandas as pd
import pytest

from mosaic_ml.contracts import ProvenanceLabel, assert_observed_only
from mosaic_ml.splits import chronological_split


def test_provenance_validation() -> None:
    label = ProvenanceLabel(source_type="predicted", source_id="model_a:v1")
    assert label.source_type == "predicted"
    with pytest.raises(ValueError):
        ProvenanceLabel(source_type="synthetic", source_id="bad")  # type: ignore[arg-type]


def test_assert_observed_only_blocks_non_observed_rows() -> None:
    df = pd.DataFrame({"source_type": ["observed", "simulated"], "val": [1.0, 2.0]})
    with pytest.raises(ValueError, match="PRD Rule 3"):
        assert_observed_only(df)


def test_chronological_split_strictly_ordered_with_purge_gap() -> None:
    timestamps = pd.date_range("2026-11-01T00:00:00Z", periods=20, freq="15min")
    df = pd.DataFrame(
        {
            "observed_at": timestamps[::-1],  # scrambled input order
            "run_time_seconds": range(100, 120),
            "source_type": ["observed"] * 20,
        }
    )

    split = chronological_split(df, purge_gap_seconds=900)
    assert split.train["observed_at"].max() < split.validation["observed_at"].min()
    assert split.validation["observed_at"].max() < split.test["observed_at"].min()
    assert (split.validation["observed_at"].min() - split.train["observed_at"].max()) > pd.Timedelta(seconds=900)

