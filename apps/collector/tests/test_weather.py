"""Unit tests for Open-Meteo weather parser and archival."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import httpx

from mosaic_collector.weather import fetch_and_save_weather, parse_open_meteo_payload


def test_open_meteo_tags_past_observed_and_future_predicted(tmp_path: Path) -> None:
    payload = {
        "timezone": "Asia/Kolkata",
        "hourly": {
            "time": ["2026-11-26T12:00", "2026-11-26T16:00"],
            "temperature_2m": [24.0, 22.5],
            "rain": [0.0, 1.2],
            "precipitation": [0.0, 1.2],
            "precipitation_probability": [0, 60],
            "wind_speed_10m": [8.0, 10.0],
            "visibility": [6000.0, 4500.0],
        },
    }
    now = datetime(2026, 11, 26, 9, 0, 0, tzinfo=timezone.utc)  # 14:30 IST
    df = parse_open_meteo_payload(payload, now_utc=now)
    assert df["source_type"].tolist() == ["observed", "predicted"]
    assert df["visibility_km"].tolist() == [6.0, 4.5]

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    res = fetch_and_save_weather(
        out_path=tmp_path / "weather.parquet",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    assert res["rows"] == 2
    assert Path(res["path"]).exists()

