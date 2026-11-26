"""Delhi OTD GTFS-Realtime VehiclePositions collector worker (§5.3)."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from typing import Any

from dotenv import load_dotenv
from google.transit import gtfs_realtime_pb2
import httpx
import pandas as pd
import pyarrow.parquet as pq


@dataclass(frozen=True, slots=True)
class CollectorConfig:
    """Runtime configuration for the OTD collector (never log api_key)."""

    api_key: str
    feed_url: str = "https://otd.delhi.gov.in/api/realtime/VehiclePositions.pb"
    poll_interval_seconds: float = 30.0
    out_dir: Path = Path("data/raw/vehicle_positions")
    health_path: Path = Path("data/raw/collector_health.json")
    manifest_path: Path = Path("data/raw/manifest.json")
    route_filter: frozenset[str] = frozenset()
    timeout_seconds: float = 20.0
    max_retries: int = 3

    @classmethod
    def from_env(cls, **overrides: Any) -> "CollectorConfig":
        load_dotenv()
        key = os.getenv("OTD_API_KEY", "").strip()
        if not key:
            raise ValueError("OTD_API_KEY must be set in .env before running the collector.")
        url = os.getenv(
            "OTD_VEHICLE_POSITIONS_URL",
            "https://otd.delhi.gov.in/api/realtime/VehiclePositions.pb",
        ).strip()
        interval = float(os.getenv("OTD_POLL_INTERVAL_SECONDS", "30"))
        routes_raw = os.getenv("OTD_ROUTE_FILTER", "").strip()
        route_filter = frozenset(r.strip() for r in routes_raw.split(",") if r.strip())
        kwargs: dict[str, Any] = {
            "api_key": key,
            "feed_url": url,
            "poll_interval_seconds": interval,
            "route_filter": route_filter,
        }
        kwargs.update(overrides)
        return cls(**kwargs)


def decode_vehicle_positions(
    payload: bytes,
    *,
    poll_ts: datetime | None = None,
    route_filter: frozenset[str] = frozenset(),
) -> pd.DataFrame:
    """Decode GTFS-Realtime protobuf bytes into canonical observed DataFrame."""
    now_utc = poll_ts or datetime.now(timezone.utc)
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(payload)

    header_ts = (
        datetime.fromtimestamp(feed.header.timestamp, tz=timezone.utc)
        if feed.header.HasField("timestamp") and feed.header.timestamp > 0
        else now_utc
    )

    columns = ["poll_ts", "feed_ts", "vehicle_id", "trip_id", "route_id", "lat", "lon",
               "speed", "bearing", "occupancy", "source_type", "source_id"]
    rows: list[dict[str, Any]] = []
    for entity in feed.entity:
        if not entity.HasField("vehicle"):
            continue
        veh = entity.vehicle
        route_id = veh.trip.route_id.strip() if veh.trip.route_id else ""
        if route_filter and route_id not in route_filter:
            continue

        veh_ts = (
            datetime.fromtimestamp(veh.timestamp, tz=timezone.utc)
            if veh.HasField("timestamp") and veh.timestamp > 0
            else header_ts
        )
        if not veh.HasField("position") or not veh.position.IsInitialized():
            continue
        pos = veh.position
        rows.append(
            {
                "poll_ts": pd.Timestamp(now_utc),
                "feed_ts": pd.Timestamp(veh_ts),
                "vehicle_id": veh.vehicle.id.strip() if veh.vehicle.id else entity.id,
                "trip_id": veh.trip.trip_id.strip() if veh.trip.trip_id else None,
                "route_id": route_id or None,
                "lat": float(pos.latitude),
                "lon": float(pos.longitude),
                "speed": float(pos.speed) if pos.HasField("speed") else None,
                "bearing": float(pos.bearing) if pos.HasField("bearing") else None,
                "occupancy": (
                    int(veh.occupancy_status)
                    if veh.HasField("occupancy_status")
                    else None
                ),
                "source_type": "observed",
                "source_id": "otd_gtfs_rt",
            }
        )

    if not rows:
        return pd.DataFrame(
            columns=[
                "poll_ts",
                "feed_ts",
                "vehicle_id",
                "trip_id",
                "route_id",
                "lat",
                "lon",
                "speed",
                "bearing",
                "occupancy",
                "source_type",
                "source_id",
            ]
        )
    return pd.DataFrame(rows, columns=columns)


def fetch_feed_bytes(config: CollectorConfig, client: httpx.Client | None = None) -> bytes:
    """Fetch GTFS-RT protobuf bytes with retries and never expose api_key in errors."""
    last_exc: Exception | None = None
    owns_client = client is None
    http = client or httpx.Client(timeout=config.timeout_seconds)
    try:
        for attempt in range(config.max_retries):
            try:
                resp = http.get(config.feed_url, params={"key": config.api_key})
                if resp.status_code != 200:
                    raise RuntimeError(
                        f"OTD feed returned HTTP {resp.status_code} ({len(resp.content)} bytes)"
                    )
                return resp.content
            except (httpx.HTTPError, RuntimeError) as exc:
                last_exc = RuntimeError(type(exc).__name__) if isinstance(exc, httpx.HTTPError) else exc
                if attempt + 1 < config.max_retries:
                    time.sleep(min(2.0 ** attempt, 8.0))
        raise RuntimeError(f"Failed to fetch OTD feed after {config.max_retries} attempts: {last_exc}")
    finally:
        if owns_client:
            http.close()


def poll_once(
    config: CollectorConfig,
    *,
    client: httpx.Client | None = None,
    poll_ts: datetime | None = None,
) -> dict[str, Any]:
    """Execute one poll, persist partitioned Parquet, and update manifest/health files."""
    now_utc = poll_ts or datetime.now(timezone.utc)
    ist_str = pd.Timestamp(now_utc).tz_convert("Asia/Kolkata").strftime("%Y-%m-%d")
    day_dir = config.out_dir / ist_str
    day_dir.mkdir(parents=True, exist_ok=True)
    stamp = now_utc.strftime("%Y%m%dT%H%M%SZ")
    out_file = day_dir / f"positions_{stamp}.parquet"
    if out_file.exists():
        df = pd.read_parquet(out_file)
    else:
        payload = fetch_feed_bytes(config, client=client)
        df = decode_vehicle_positions(payload, poll_ts=now_utc, route_filter=config.route_filter)
        tmp_file = out_file.with_suffix(".parquet.tmp")
        df.to_parquet(tmp_file, index=False)
        tmp_file.replace(out_file)

    _write_manifest(config)
    health = _update_health(config, df=df, now_utc=now_utc, day_dir=day_dir, last_file=out_file)
    return health


def _publish_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
    temporary.replace(path)


def _write_manifest(config: CollectorConfig) -> None:
    config.manifest_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "feed_url": config.feed_url,
        "poll_interval_seconds": config.poll_interval_seconds,
        "route_filter": sorted(config.route_filter),
        "source_type": "observed",
        "source_id": "otd_gtfs_rt",
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    _publish_json(config.manifest_path, payload)


def _update_health(
    config: CollectorConfig,
    *,
    df: pd.DataFrame,
    now_utc: datetime,
    day_dir: Path,
    last_file: Path,
) -> dict[str, Any]:
    prev: dict[str, Any] = {}
    if config.health_path.exists():
        try:
            prev = json.loads(config.health_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prev = {}

    if prev.get("last_file") == str(last_file) and prev.get("status") == "healthy":
        return prev
    prev_poll_str = prev.get("last_successful_poll_utc")
    gap_seconds: float | None = None
    if isinstance(prev_poll_str, str):
        try:
            prev_dt = datetime.fromisoformat(prev_poll_str)
            gap_seconds = round((now_utc - prev_dt).total_seconds(), 2)
        except ValueError:
            gap_seconds = None

    day_files = sorted(day_dir.glob("positions_*.parquet"))
    rows_today = 0
    vehicles_today: set[str] = set()
    for f in day_files:
        if pq.read_metadata(f).num_rows == 0:
            continue
        part = pd.read_parquet(f, columns=["vehicle_id"])
        rows_today += len(part)
        vehicles_today.update(part["vehicle_id"].dropna().astype(str))

    health = {
        "status": "healthy",
        "last_successful_poll_utc": now_utc.isoformat(),
        "gap_from_previous_poll_s": gap_seconds,
        "last_file": str(last_file),
        "rows_last_poll": int(len(df)),
        "unique_vehicles_last_poll": int(df["vehicle_id"].nunique()) if not df.empty else 0,
        "unique_routes_last_poll": int(df["route_id"].nunique()) if not df.empty else 0,
        "rows_today": rows_today,
        "unique_vehicles_today": len(vehicles_today),
        "polls_succeeded": int(prev.get("polls_succeeded", 0)) + 1,
        "polls_failed": int(prev.get("polls_failed", 0)),
        "last_error": None,
    }
    config.health_path.parent.mkdir(parents=True, exist_ok=True)
    _publish_json(config.health_path, health)
    return health


def _record_failure(config: CollectorConfig, error_msg: str) -> None:
    prev: dict[str, Any] = {}
    if config.health_path.exists():
        try:
            prev = json.loads(config.health_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prev = {}
    prev["status"] = "degraded"
    prev["polls_failed"] = int(prev.get("polls_failed", 0)) + 1
    prev["last_error"] = error_msg
    prev["last_error_at_utc"] = datetime.now(timezone.utc).isoformat()
    config.health_path.parent.mkdir(parents=True, exist_ok=True)
    _publish_json(config.health_path, prev)


def run_collector(config: CollectorConfig, *, max_polls: int | None = None) -> list[dict[str, Any]]:
    """Run the polling loop for `max_polls` iterations (or indefinitely when None)."""
    results: list[dict[str, Any]] = []
    poll_num = 0
    with httpx.Client(timeout=config.timeout_seconds) as client:
        while max_polls is None or poll_num < max_polls:
            started = time.monotonic()
            poll_num += 1
            try:
                health = poll_once(config, client=client)
                if max_polls is not None:
                    results.append(health)
                print(
                    json.dumps(
                        {
                            "poll": poll_num,
                            "rows": health["rows_last_poll"],
                            "vehicles": health["unique_vehicles_last_poll"],
                            "routes": health["unique_routes_last_poll"],
                            "file": health["last_file"],
                        }
                    ),
                    flush=True,
                )
            except Exception as exc:
                _record_failure(config, str(exc))
                print(json.dumps({"poll": poll_num, "error": str(exc)}), flush=True)

            if max_polls is not None and poll_num >= max_polls:
                break
            elapsed = time.monotonic() - started
            sleep_for = max(0.0, config.poll_interval_seconds - elapsed)
            if sleep_for > 0:
                time.sleep(sleep_for)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mosaic-collector", description="MOSAIC Delhi OTD collector")
    parser.add_argument("--max-polls", type=int, default=None, help="Stop after N polls (default: run continuously)")
    parser.add_argument("--interval", type=float, default=None, help="Override poll interval seconds")
    args = parser.parse_args(argv)

    overrides: dict[str, Any] = {}
    if args.interval is not None:
        overrides["poll_interval_seconds"] = args.interval
    config = CollectorConfig.from_env(**overrides)
    run_collector(config, max_polls=args.max_polls)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

