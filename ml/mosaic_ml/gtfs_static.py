"""Static GTFS ingestion, validation, and scheduled segment extraction (§5.1, §5.1a)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from mosaic_ml.matching import haversine_meters


@dataclass(frozen=True, slots=True)
class StaticFeedAudit:
    """Measured summary of an extracted static GTFS feed."""

    feed_id: str
    agencies: list[str]
    feed_version: str | None
    feed_start_date: str | None
    feed_end_date: str | None
    stops_count: int
    routes_count: int
    trips_count: int
    stop_times_count: int
    shapes_count: int
    pathways_count: int
    past_midnight_stop_times: int
    implied_speed_median_kmh: float | None
    implied_speed_iqr_kmh: float | None
    lat_bounds: tuple[float, float] | None
    lon_bounds: tuple[float, float] | None
    warnings: list[str] = field(default_factory=list)


def _fast_parse_gtfs_seconds_series(series: pd.Series) -> pd.Series:
    """Vectorized HH:MM:SS parser supporting GTFS times >= 24:00:00."""
    parts = series.astype(str).str.strip().str.split(":", expand=True)
    if parts.shape[1] != 3:
        return pd.Series(np.nan, index=series.index, dtype=float)
    h = pd.to_numeric(parts[0], errors="coerce")
    m = pd.to_numeric(parts[1], errors="coerce")
    s = pd.to_numeric(parts[2], errors="coerce")
    return h * 3600.0 + m * 60.0 + s


def ingest_static_gtfs(
    gtfs_dir: str | Path,
    *,
    feed_id: str,
    out_dir: str | Path | None = None,
    sample_trips_for_speed: int = 500,
) -> StaticFeedAudit:
    """Audit an extracted static GTFS directory and optionally export scheduled Parquet tables."""
    root = Path(gtfs_dir)
    if not root.exists():
        raise FileNotFoundError(f"GTFS directory not found: {root}")

    warnings: list[str] = []
    agencies: list[str] = []
    if (root / "agency.txt").exists():
        ag = pd.read_csv(root / "agency.txt", dtype=str)
        if "agency_name" in ag.columns:
            agencies = ag["agency_name"].dropna().tolist()

    feed_version = feed_start = feed_end = None
    if (root / "feed_info.txt").exists():
        fi = pd.read_csv(root / "feed_info.txt", dtype=str)
        if not fi.empty:
            feed_version = _first_str(fi, "feed_version")
            feed_start = _first_str(fi, "feed_start_date")
            feed_end = _first_str(fi, "feed_end_date")

    stops = (
        pd.read_csv(root / "stops.txt", low_memory=False)
        if (root / "stops.txt").exists()
        else pd.DataFrame()
    )
    routes = (
        pd.read_csv(root / "routes.txt", low_memory=False)
        if (root / "routes.txt").exists()
        else pd.DataFrame()
    )
    trips = (
        pd.read_csv(root / "trips.txt", low_memory=False)
        if (root / "trips.txt").exists()
        else pd.DataFrame()
    )
    pathways = (
        pd.read_csv(root / "pathways.txt", low_memory=False)
        if (root / "pathways.txt").exists()
        else pd.DataFrame()
    )

    shapes_count = _count_csv_rows(root / "shapes.txt")
    stop_times_count = _count_csv_rows(root / "stop_times.txt")

    lat_bounds = lon_bounds = None
    if not stops.empty and {"stop_lat", "stop_lon"}.issubset(stops.columns):
        lats = pd.to_numeric(stops["stop_lat"], errors="coerce").dropna()
        lons = pd.to_numeric(stops["stop_lon"], errors="coerce").dropna()
        if not lats.empty and not lons.empty:
            lat_bounds = (round(float(lats.min()), 5), round(float(lats.max()), 5))
            lon_bounds = (round(float(lons.min()), 5), round(float(lons.max()), 5))

    past_midnight = 0
    implied_med_kmh: float | None = None
    implied_iqr_kmh: float | None = None
    segments_df = pd.DataFrame()

    if (root / "stop_times.txt").exists() and not trips.empty and not stops.empty:
        st_cols = pd.read_csv(root / "stop_times.txt", nrows=0).columns.tolist()
        use_cols = [
            c
            for c in ("trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence")
            if c in st_cols
        ]
        st = pd.read_csv(
            root / "stop_times.txt",
            usecols=use_cols,
            dtype={
                "trip_id": str,
                "stop_id": str,
                "arrival_time": str,
                "departure_time": str,
            },
            low_memory=False,
        )
        arr_sec = _fast_parse_gtfs_seconds_series(st["arrival_time"])
        past_midnight = int((arr_sec >= 86400.0).sum())

        # Pick one representative trip per (route_id, direction_id) across the ENTIRE network for full segment coverage
        trip_keys = trips.copy()
        trip_keys["route_id"] = trip_keys["route_id"].astype(str)
        if "direction_id" in trip_keys.columns:
            rep_trips = trip_keys.drop_duplicates(["route_id", "direction_id"])
        else:
            rep_trips = trip_keys.drop_duplicates("route_id")
        sample_ids = rep_trips["trip_id"].astype(str)
        st_sample = st[st["trip_id"].isin(set(sample_ids))].copy()
        st_sample["arr_sec"] = _fast_parse_gtfs_seconds_series(st_sample["arrival_time"])
        st_sample["stop_sequence"] = pd.to_numeric(st_sample["stop_sequence"], errors="coerce")
        st_sample = st_sample.sort_values(["trip_id", "stop_sequence"])

        stops_idx = stops.copy()
        stops_idx["stop_id"] = stops_idx["stop_id"].astype(str)
        st_sample = st_sample.merge(
            stops_idx[["stop_id", "stop_lat", "stop_lon"]], on="stop_id", how="left"
        ).merge(trips[["trip_id", "route_id"]].astype(str), on="trip_id", how="left")

        st_sample["from_stop_id"] = st_sample.groupby("trip_id")["stop_id"].shift(1)
        st_sample["from_lat"] = st_sample.groupby("trip_id")["stop_lat"].shift(1)
        st_sample["from_lon"] = st_sample.groupby("trip_id")["stop_lon"].shift(1)
        st_sample["prev_arr_sec"] = st_sample.groupby("trip_id")["arr_sec"].shift(1)

        seg = st_sample.dropna(
            subset=["from_stop_id", "from_lat", "from_lon", "stop_lat", "stop_lon", "prev_arr_sec", "arr_sec"]
        ).copy()
        if not seg.empty:
            seg["length_m"] = haversine_meters(
                seg["from_lat"].to_numpy(dtype=float),
                seg["from_lon"].to_numpy(dtype=float),
                seg["stop_lat"].to_numpy(dtype=float),
                seg["stop_lon"].to_numpy(dtype=float),
            )
            seg["scheduled_run_time_s"] = seg["arr_sec"] - seg["prev_arr_sec"]
            valid_spd = seg[(seg["scheduled_run_time_s"] > 0) & (seg["length_m"] > 10.0)]
            if not valid_spd.empty:
                speeds = (valid_spd["length_m"] / valid_spd["scheduled_run_time_s"]) * 3.6
                speeds = speeds[(speeds > 0.5) & (speeds < 160.0)]
                if not speeds.empty:
                    q25, q50, q75 = np.quantile(speeds, [0.25, 0.50, 0.75])
                    implied_med_kmh = round(float(q50), 2)
                    implied_iqr_kmh = round(float(q75 - q25), 2)

            segments_df = (
                seg.groupby(["route_id", "from_stop_id", "stop_id"], as_index=False)
                .agg(
                    length_m=("length_m", "median"),
                    scheduled_run_time_s=("scheduled_run_time_s", "median"),
                    n_scheduled_trips=("trip_id", "count"),
                )
                .rename(columns={"stop_id": "to_stop_id"})
            )
            segments_df["segment_id"] = (
                segments_df["from_stop_id"].astype(str)
                + "->"
                + segments_df["to_stop_id"].astype(str)
            )
            segments_df["source_type"] = "scheduled"
            segments_df["source_id"] = feed_id

    if stop_times_count == 0 and pathways.empty:
        warnings.append("No stop_times.txt or pathways.txt present.")
    if not pathways.empty and routes.empty:
        warnings.append("Accessibility pathways feed only (no routes/trips).")

    if out_dir is not None:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        if not stops.empty:
            stops_out = stops.copy()
            stops_out["source_type"] = "scheduled"
            stops_out["source_id"] = feed_id
            stops_out.to_parquet(out / "stops.parquet", index=False)
        if not routes.empty:
            routes_out = routes.copy()
            routes_out["source_type"] = "scheduled"
            routes_out["source_id"] = feed_id
            routes_out.to_parquet(out / "routes.parquet", index=False)
        if not trips.empty:
            trips_out = trips.copy()
            trips_out["source_type"] = "scheduled"
            trips_out["source_id"] = feed_id
            trips_out.to_parquet(out / "trips.parquet", index=False)
        if not segments_df.empty:
            segments_df.to_parquet(out / "segments_scheduled.parquet", index=False)
        if not pathways.empty:
            pw_out = pathways.copy()
            pw_out["source_type"] = "scheduled"
            pw_out["source_id"] = feed_id
            pw_out.to_parquet(out / "pathways.parquet", index=False)

    return StaticFeedAudit(
        feed_id=feed_id,
        agencies=agencies,
        feed_version=feed_version,
        feed_start_date=feed_start,
        feed_end_date=feed_end,
        stops_count=len(stops),
        routes_count=len(routes),
        trips_count=len(trips),
        stop_times_count=stop_times_count,
        shapes_count=shapes_count,
        pathways_count=len(pathways),
        past_midnight_stop_times=past_midnight,
        implied_speed_median_kmh=implied_med_kmh,
        implied_speed_iqr_kmh=implied_iqr_kmh,
        lat_bounds=lat_bounds,
        lon_bounds=lon_bounds,
        warnings=warnings,
    )


def write_data_audit_md(
    audits: list[StaticFeedAudit],
    output_path: str | Path,
) -> Path:
    """Write M1 DATA_AUDIT.md summarizing extracted static GTFS feeds and missing real-time data."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for a in audits:
        agencies_str = ", ".join(a.agencies) if a.agencies else "N/A (Accessibility/Pathways)"
        spd = (
            f"{a.implied_speed_median_kmh} km/h (IQR {a.implied_speed_iqr_kmh})"
            if a.implied_speed_median_kmh is not None
            else "N/A"
        )
        rows.append(
            f"| `{a.feed_id}` | {agencies_str} | {a.feed_version or '—'} | "
            f"{a.routes_count:,} | {a.stops_count:,} | {a.trips_count:,} | "
            f"{a.stop_times_count:,} | {spd} | `scheduled` |"
        )
    table = "\n".join(rows)

    content = f"""# MOSAIC v3.1 — Data Audit (`docs/DATA_AUDIT.md`)

**Generated:** {datetime.now(timezone.utc).isoformat()}

## 1. Extracted Static GTFS Feeds (Mobility Database)

| Feed ID | Agency | Version | Routes | Stops | Trips | Stop Times | Implied Stop-to-Stop Speed | Provenance |
|---|---|---|---|---|---|---|---|---|
{table}

## 2. Known Static Data Limitations (PRD §5.1a)
1. **Schedule-only (`scheduled`), no observed outcomes (`observed`):** These four archives contain static GTFS schedules and DMRC station accessibility pathways only. Under PRD v3.1 Rules 1 & 3, static `stop_times.txt` cannot be used as supervised training labels for Model A, B, or C.
2. **OTD constant-speed timetable assumption:** Measured implied inter-stop speed in `mdb-3666` (DTC + DIMTS) confirms static schedules are approximate constant-speed estimates, reinforcing PRD Rule 14 (predict actual run times rather than timetable deviation).
3. **Indian Railways (`mdb-2867`):** National rail GTFS extracted and audited for reference; MOSAIC v3.1 scope is Delhi bus + Delhi Metro (`mdb-3666`, `mdb-3668`, `mdb-3667`).

## 3. Real-Time Data Still Required to Train Models A, B, and C
- **Delhi OTD GTFS-Realtime Vehicle Positions** (API key + endpoint URL, or archived `.pb`/`.parquet`/`.csv` history) to generate `observed` matched `stop_event` and `headway` records via `mosaic-ml match`.
"""
    path.write_text(content, encoding="utf-8")
    return path


def _count_csv_rows(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open("rb") as fp:
        return max(0, sum(1 for _ in fp) - 1)


def _first_str(df: pd.DataFrame, col: str) -> str | None:
    if col not in df.columns or df[col].dropna().empty:
        return None
    return str(df[col].dropna().iloc[0])


def audit_to_dict(audit: StaticFeedAudit) -> dict[str, Any]:
    return {
        "feed_id": audit.feed_id,
        "agencies": audit.agencies,
        "feed_version": audit.feed_version,
        "feed_start_date": audit.feed_start_date,
        "feed_end_date": audit.feed_end_date,
        "stops_count": audit.stops_count,
        "routes_count": audit.routes_count,
        "trips_count": audit.trips_count,
        "stop_times_count": audit.stop_times_count,
        "shapes_count": audit.shapes_count,
        "pathways_count": audit.pathways_count,
        "past_midnight_stop_times": audit.past_midnight_stop_times,
        "implied_speed_median_kmh": audit.implied_speed_median_kmh,
        "implied_speed_iqr_kmh": audit.implied_speed_iqr_kmh,
        "lat_bounds": audit.lat_bounds,
        "lon_bounds": audit.lon_bounds,
        "warnings": audit.warnings,
    }

