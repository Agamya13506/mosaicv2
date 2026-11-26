"""Chronological train/validation/test splitting with zero time leakage (PRD P3)."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True, slots=True)
class ChronologicalSplit:
    """Non-overlapping time-ordered splits sorted ascending by timestamp."""

    train: pd.DataFrame
    validation: pd.DataFrame
    test: pd.DataFrame
    train_end: pd.Timestamp
    validation_end: pd.Timestamp


def chronological_split(
    df: pd.DataFrame,
    *,
    time_col: str = "observed_at",
    train_frac: float = 0.65,
    val_frac: float = 0.15,
    purge_gap_seconds: int = 0,
) -> ChronologicalSplit:
    """Split a dataframe strictly by time without shuffling or boundary leakage.

    Rows whose timestamps fall within `purge_gap_seconds` of a split boundary
    are dropped so overlapping trip/horizon windows never leak across splits.
    """
    if time_col not in df.columns:
        raise ValueError(f"Missing time column {time_col!r}")
    if not (0.0 < train_frac < 1.0 and 0.0 < val_frac < 1.0 and train_frac + val_frac < 1.0):
        raise ValueError("train_frac and val_frac must be positive and sum to < 1.0")
    if len(df) < 10:
        raise ValueError(f"Need at least 10 rows for chronological split, got {len(df)}")

    ordered = df.copy()
    ordered[time_col] = pd.to_datetime(ordered[time_col], utc=True)
    ordered = ordered.sort_values(time_col, kind="mergesort").reset_index(drop=True)

    n = len(ordered)
    train_idx = max(1, int(n * train_frac))
    val_idx = max(train_idx + 1, int(n * (train_frac + val_frac)))
    if val_idx >= n:
        val_idx = n - 1

    train_end = ordered[time_col].iloc[train_idx - 1]
    val_end = ordered[time_col].iloc[val_idx - 1]
    gap = pd.Timedelta(seconds=max(0, purge_gap_seconds))

    train_df = ordered[ordered[time_col] <= train_end].copy()
    val_df = ordered[
        (ordered[time_col] > train_end + gap) & (ordered[time_col] <= val_end)
    ].copy()
    test_df = ordered[ordered[time_col] > val_end + gap].copy()

    if train_df.empty or val_df.empty or test_df.empty:
        raise ValueError(
            "Chronological split produced an empty partition; "
            "provide a wider time span or smaller purge_gap_seconds."
        )

    assert train_df[time_col].max() < val_df[time_col].min()
    assert val_df[time_col].max() < test_df[time_col].min()

    return ChronologicalSplit(
        train=train_df,
        validation=val_df,
        test=test_df,
        train_end=train_end,
        validation_end=val_end,
    )

