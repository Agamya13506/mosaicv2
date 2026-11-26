"""Unit tests for static GTFS audit and scheduled segment extraction."""

from __future__ import annotations

from pathlib import Path

from mosaic_ml.gtfs_static import ingest_static_gtfs, write_data_audit_md


def test_ingest_static_gtfs_and_audit(tmp_path: Path) -> None:
    gtfs_dir = tmp_path / "gtfs"
    gtfs_dir.mkdir()
    (gtfs_dir / "agency.txt").write_text(
        "agency_id,agency_name\nDTC,Delhi Transport Corporation\n", encoding="utf-8"
    )
    (gtfs_dir / "stops.txt").write_text(
        "stop_id,stop_name,stop_lat,stop_lon\nS1,Stop 1,28.610,77.200\nS2,Stop 2,28.615,77.200\n",
        encoding="utf-8",
    )
    (gtfs_dir / "routes.txt").write_text(
        "route_id,agency_id,route_short_name\nR1,DTC,101\n", encoding="utf-8"
    )
    (gtfs_dir / "trips.txt").write_text(
        "route_id,service_id,trip_id\nR1,WKD,T1\n", encoding="utf-8"
    )
    (gtfs_dir / "stop_times.txt").write_text(
        "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        "T1,24:05:00,24:05:00,S1,1\n"
        "T1,24:08:00,24:08:00,S2,2\n",
        encoding="utf-8",
    )

    out_dir = tmp_path / "processed"
    audit = ingest_static_gtfs(gtfs_dir, feed_id="test_delhi", out_dir=out_dir)

    assert audit.stops_count == 2
    assert audit.routes_count == 1
    assert audit.trips_count == 1
    assert audit.past_midnight_stop_times == 2
    assert audit.implied_speed_median_kmh is not None
    assert (out_dir / "stops.parquet").exists()
    assert (out_dir / "segments_scheduled.parquet").exists()

    md = write_data_audit_md([audit], tmp_path / "DATA_AUDIT.md")
    assert "test_delhi" in md.read_text(encoding="utf-8")

