"""Model B: Segment travel-time quantile distributions with fallback hierarchy (§6.2)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from mosaic_ml.contracts import ProvenanceLabel, assert_observed_only
from mosaic_ml.features import hour_band


@dataclass(frozen=True, slots=True)
class SegmentTravelStat:
    """Empirical or fallback travel-time quantiles for a road segment."""

    segment_id: str
    p10_s: float
    p25_s: float
    p50_s: float
    p75_s: float
    p90_s: float
    mean_s: float
    std_s: float
    n_observations: int
    confidence: str  # high | medium | low | low_confidence
    fallback_level: str  # segment_hour_day | segment_all | route_hour | osm_free_flow
    provenance: ProvenanceLabel


@dataclass
class SegmentTravelModel:
    """Lookup table + 4-level fallback hierarchy for simulator & planner segments."""

    model_version: str
    min_observations: int
    by_seg_band_day: dict[tuple[str, str, str], dict[str, float]] = field(
        default_factory=dict
    )
    by_seg: dict[str, dict[str, float]] = field(default_factory=dict)
    by_route_band: dict[tuple[str, str], dict[str, float]] = field(
        default_factory=dict
    )
    osm_fallback_speed_kmh: dict[str, float] = field(default_factory=dict)
    segment_lengths_m: dict[str, float] = field(default_factory=dict)
    default_free_flow_kmh: float = 20.0

    def lookup(
        self,
        segment_id: str,
        *,
        hour_band_name: str,
        day_type: str,
        route_id: str | None = None,
        length_m: float | None = None,
        free_flow_kmh: float | None = None,
    ) -> SegmentTravelStat:
        """Resolve travel-time quantiles via the 4-tier fallback hierarchy (§6.2)."""
        seg = str(segment_id)
        if (seg, hour_band_name, day_type) in self.by_seg_band_day:
            stat = self.by_seg_band_day[(seg, hour_band_name, day_type)]
            if stat["n"] >= self.min_observations:
                return _to_stat(
                    seg, stat, "high", "segment_hour_day", self.model_version
                )

        if seg in self.by_seg and self.by_seg[seg]["n"] >= self.min_observations:
            return _to_stat(
                seg, self.by_seg[seg], "medium", "segment_all", self.model_version
            )

        if route_id is not None and (str(route_id), hour_band_name) in self.by_route_band:
            stat = self.by_route_band[(str(route_id), hour_band_name)]
            if stat["n"] >= self.min_observations:
                return _to_stat(
                    seg, stat, "low", "route_hour", self.model_version
                )

        # Level 4: OSM free-flow speed fallback (explicitly low_confidence)
        dist = length_m if length_m is not None else self.segment_lengths_m.get(seg, 400.0)
        speed_kmh = (
            free_flow_kmh
            if free_flow_kmh is not None
            else self.osm_fallback_speed_kmh.get(seg, self.default_free_flow_kmh)
        )
        speed_mps = max(1.0, float(speed_kmh) / 3.6)
        base_s = float(dist) / speed_mps
        return SegmentTravelStat(
            segment_id=seg,
            p10_s=round(base_s * 0.85, 2),
            p25_s=round(base_s * 0.92, 2),
            p50_s=round(base_s, 2),
            p75_s=round(base_s * 1.15, 2),
            p90_s=round(base_s * 1.35, 2),
            mean_s=round(base_s, 2),
            std_s=round(base_s * 0.2, 2),
            n_observations=0,
            confidence="low_confidence",
            fallback_level="osm_free_flow",
            provenance=ProvenanceLabel(
                source_type="estimated",
                source_id=f"model_b:{self.model_version}:osm_fallback",
                model_version=self.model_version,
                confidence="low_confidence",
            ),
        )

    def to_dataframe(self) -> pd.DataFrame:
        """Export level-1 segment_travel_stat table rows for persistence."""
        rows: list[dict[str, Any]] = []
        for (seg, band, dtype), stat in sorted(self.by_seg_band_day.items()):
            rows.append(
                {
                    "segment_id": seg,
                    "hour_band": band,
                    "day_type": dtype,
                    "p10_s": stat["p10"],
                    "p25_s": stat["p25"],
                    "p50_s": stat["p50"],
                    "p75_s": stat["p75"],
                    "p90_s": stat["p90"],
                    "mean_s": stat["mean"],
                    "std_s": stat["std"],
                    "n_observations": int(stat["n"]),
                    "source_type": "estimated",
                }
            )
        return pd.DataFrame(rows)


def build_segment_travel_stats(
    df: pd.DataFrame,
    *,
    model_version: str = "model_b_v1",
    min_observations: int = 5,
    time_col: str = "actual_arrival",
    segment_meta: pd.DataFrame | None = None,
) -> SegmentTravelModel:
    """Compute segment travel-time empirical quantiles from observed stop events (§6.2)."""
    assert_observed_only(df, context="build_segment_travel_stats")
    work = df.copy()
    if "segment_id" not in work.columns:
        if {"from_stop_id", "to_stop_id"}.issubset(work.columns):
            work["segment_id"] = (
                work["from_stop_id"].astype(str) + "->" + work["to_stop_id"].astype(str)
            )
        elif {"from_stop_id", "stop_id"}.issubset(work.columns):
            work["segment_id"] = (
                work["from_stop_id"].astype(str) + "->" + work["stop_id"].astype(str)
            )
        else:
            raise ValueError("DataFrame must contain segment_id or (from_stop_id, stop_id).")

    work["run_time_seconds"] = pd.to_numeric(work["run_time_seconds"], errors="coerce")
    work = work[work["run_time_seconds"].notna() & (work["run_time_seconds"] > 0)].copy()
    if work.empty:
        raise ValueError("No positive observed run_time_seconds rows available for Model B.")

    ts = pd.to_datetime(work[time_col], utc=True).dt.tz_convert("Asia/Kolkata")
    work["_band"] = hour_band(ts.dt.hour).astype(str)
    work["_day_type"] = np.where(ts.dt.day_of_week >= 5, "weekend", "weekday")

    by_seg_band_day = {
        (str(seg), str(band), str(dtype)): _summarise(grp["run_time_seconds"].to_numpy(dtype=float))
        for (seg, band, dtype), grp in work.groupby(["segment_id", "_band", "_day_type"])
    }
    by_seg = {
        str(seg): _summarise(grp["run_time_seconds"].to_numpy(dtype=float))
        for seg, grp in work.groupby("segment_id")
    }
    by_route_band: dict[tuple[str, str], dict[str, float]] = {}
    if "route_id" in work.columns:
        by_route_band = {
            (str(r), str(band)): _summarise(grp["run_time_seconds"].to_numpy(dtype=float))
            for (r, band), grp in work.groupby(["route_id", "_band"])
        }

    lengths: dict[str, float] = {}
    speeds: dict[str, float] = {}
    if segment_meta is not None and not segment_meta.empty:
        for _, row in segment_meta.iterrows():
            sid = str(row["segment_id"])
            if "length_m" in row and pd.notna(row["length_m"]):
                lengths[sid] = float(row["length_m"])
            if "free_flow_kmh" in row and pd.notna(row["free_flow_kmh"]):
                speeds[sid] = float(row["free_flow_kmh"])

    return SegmentTravelModel(
        model_version=model_version,
        min_observations=min_observations,
        by_seg_band_day=by_seg_band_day,
        by_seg=by_seg,
        by_route_band=by_route_band,
        osm_fallback_speed_kmh=speeds,
        segment_lengths_m=lengths,
    )


def _summarise(vals: np.ndarray) -> dict[str, float]:
    q10, q25, q50, q75, q90 = np.quantile(vals, [0.10, 0.25, 0.50, 0.75, 0.90])
    return {
        "p10": float(q10),
        "p25": float(q25),
        "p50": float(q50),
        "p75": float(q75),
        "p90": float(q90),
        "mean": float(np.mean(vals)),
        "std": float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0,
        "n": float(len(vals)),
    }


def _to_stat(
    segment_id: str,
    stat: dict[str, float],
    confidence: str,
    fallback_level: str,
    model_version: str,
) -> SegmentTravelStat:
    return SegmentTravelStat(
        segment_id=segment_id,
        p10_s=round(stat["p10"], 2),
        p25_s=round(stat["p25"], 2),
        p50_s=round(stat["p50"], 2),
        p75_s=round(stat["p75"], 2),
        p90_s=round(stat["p90"], 2),
        mean_s=round(stat["mean"], 2),
        std_s=round(stat["std"], 2),
        n_observations=int(stat["n"]),
        confidence=confidence,
        fallback_level=fallback_level,
        provenance=ProvenanceLabel(
            source_type="estimated",
            source_id=f"model_b:{model_version}:{fallback_level}",
            model_version=model_version,
            confidence=confidence,
        ),
    )
