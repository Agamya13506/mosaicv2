"""Provenance, data-label contracts, and strict observed-only guards (MOSAIC v3.1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal

import pandas as pd

SourceType = Literal["scheduled", "observed", "predicted", "estimated", "simulated"]
ALLOWED_SOURCE_TYPES: tuple[SourceType, ...] = (
    "scheduled",
    "observed",
    "predicted",
    "estimated",
    "simulated",
)


@dataclass(frozen=True, slots=True)
class ProvenanceLabel:
    """Required provenance metadata attached to every MOSAIC numeric payload."""

    source_type: SourceType
    source_id: str
    generated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    model_version: str | None = None
    confidence: str | None = None
    note: str | None = None

    def __post_init__(self) -> None:
        if self.source_type not in ALLOWED_SOURCE_TYPES:
            raise ValueError(
                f"Invalid source_type {self.source_type!r}; expected one of {ALLOWED_SOURCE_TYPES}"
            )
        if not self.source_id.strip():
            raise ValueError("source_id must be a non-empty string")


def assert_observed_only(
    df: pd.DataFrame,
    *,
    source_col: str = "source_type",
    context: str = "supervised training",
) -> None:
    """Enforce PRD Rule 3: supervised models train only on `observed` data."""
    if df.empty:
        raise ValueError(f"{context} requires non-empty observed data.")
    if source_col not in df.columns:
        raise ValueError(
            f"Missing required {source_col!r} column for {context}; "
            "every record must carry explicit provenance."
        )
    invalid = sorted(set(df[source_col].dropna().astype(str)) - {"observed"})
    if df[source_col].isna().any():
        raise ValueError(f"Null {source_col!r} values are forbidden in {context}.")
    if invalid:
        raise ValueError(
            f"PRD Rule 3 violation in {context}: found non-observed source_type {invalid}. "
            "Predicted, estimated, simulated, and scheduled rows cannot be used as training labels."
        )

