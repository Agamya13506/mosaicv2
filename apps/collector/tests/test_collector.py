"""Unit tests for the Delhi OTD GTFS-RT collector (tiny protobuf fixtures)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from google.transit import gtfs_realtime_pb2
import httpx
import pandas as pd

from mosaic_collector.collector import CollectorConfig, decode_vehicle_positions, poll_once


def _sample_pb_bytes() -> bytes:
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    feed.header.timestamp = 1795680600

    e1 = feed.entity.add()
    e1.id = "V1"
    e1.vehicle.vehicle.id = "DL1PC0001"
    e1.vehicle.trip.trip_id = "295_13_30"
    e1.vehicle.trip.route_id = "295"
    e1.vehicle.position.latitude = 28.6139
    e1.vehicle.position.longitude = 77.2090
    e1.vehicle.position.speed = 6.5

    e2 = feed.entity.add()
    e2.id = "V2"
    e2.vehicle.vehicle.id = "DL1PC0002"
    e2.vehicle.trip.route_id = "999"
    e2.vehicle.position.latitude = 28.6200
    e2.vehicle.position.longitude = 77.2200
    return feed.SerializeToString()


def test_decode_preserves_null_occupancy_and_observed_provenance() -> None:
    df = decode_vehicle_positions(
        _sample_pb_bytes(),
        poll_ts=datetime(2026, 11, 26, 8, 10, 0, tzinfo=timezone.utc),
    )
    assert len(df) == 2
    assert (df["source_type"] == "observed").all()
    assert df["occupancy"].isna().all()
    assert df["bearing"].isna().all()
    assert df.loc[0, "speed"] == 6.5
    assert pd.isna(df.loc[1, "speed"])


def test_poll_once_writes_partitioned_parquet_and_health(tmp_path: Path) -> None:
    payload = _sample_pb_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        assert "key=dummy-secret" in str(request.url)
        return httpx.Response(200, content=payload)

    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport)
    cfg = CollectorConfig(
        api_key="dummy-secret",
        out_dir=tmp_path / "vehicle_positions",
        health_path=tmp_path / "collector_health.json",
        manifest_path=tmp_path / "manifest.json",
    )

    health = poll_once(
        cfg,
        client=client,
        poll_ts=datetime(2026, 11, 26, 8, 10, 0, tzinfo=timezone.utc),
    )
    assert health["rows_last_poll"] == 2
    assert health["unique_vehicles_today"] == 2
    assert Path(health["last_file"]).exists()
    manifest_text = (tmp_path / "manifest.json").read_text(encoding="utf-8")
    assert "dummy-secret" not in manifest_text
    assert json.loads(manifest_text)["source_type"] == "observed"



def test_empty_poll_and_restart(tmp_path: Path) -> None:
    cfg = CollectorConfig(api_key="unit-test", route_filter=frozenset({"absent"}),
                          out_dir=tmp_path / "positions", health_path=tmp_path / "health.json",
                          manifest_path=tmp_path / "manifest.json")
    when = datetime(2026, 11, 26, 8, 10, tzinfo=timezone.utc)
    calls = []
    def respond(request):
        calls.append(request)
        return httpx.Response(200, content=_sample_pb_bytes())
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        health = poll_once(cfg, client=client, poll_ts=when)
        assert health["rows_today"] == 0
        assert "vehicle_id" in pd.read_parquet(health["last_file"]).columns
        assert poll_once(cfg, client=client, poll_ts=when) == health
        assert len(calls) == 1
