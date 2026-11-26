"""Open-Meteo Delhi weather archival with strict observed vs forecast provenance (§5.1)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

DEFAULT_OPEN_METEO_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude=28.6139&longitude=77.209"
    "&hourly=temperature_2m,rain,precipitation,precipitation_probability,wind_speed_10m,visibility"
    "&past_days=2&timezone=auto"
)


def parse_open_meteo_payload(
    payload: dict[str, Any],
    *,
    now_utc: datetime | None = None,
) -> pd.DataFrame:
    """Convert Open-Meteo JSON hourly arrays into a provenance-tagged DataFrame."""
    ref_utc = pd.Timestamp(now_utc or datetime.now(timezone.utc))
    if ref_utc.tzinfo is None:
        ref_utc = ref_utc.tz_localize("UTC")

    hourly = payload.get("hourly", {})
    times = hourly.get("time", [])
    if not times:
        return pd.DataFrame()

    tz_name = str(payload.get("timezone") or "Asia/Kolkata")
    ts = pd.to_datetime(times)
    if ts.tz is None:
        ts = ts.tz_localize(tz_name).tz_convert("UTC")
    else:
        ts = ts.tz_convert("UTC")

    is_past = ts <= ref_utc
    vis_m = pd.to_numeric(pd.Series(hourly.get("visibility")), errors="coerce")
    df = pd.DataFrame(
        {
            "ts": ts,
            "temp_c": pd.to_numeric(pd.Series(hourly.get("temperature_2m")), errors="coerce"),
            "rain_mm": pd.to_numeric(pd.Series(hourly.get("rain")), errors="coerce"),
            "precipitation_mm": pd.to_numeric(pd.Series(hourly.get("precipitation")), errors="coerce"),
            "precip_prob_pct": pd.to_numeric(
                pd.Series(hourly.get("precipitation_probability")), errors="coerce"
            ),
            "wind_kmh": pd.to_numeric(pd.Series(hourly.get("wind_speed_10m")), errors="coerce"),
            "visibility_km": vis_m / 1000.0,
            "source_type": ["observed" if p else "predicted" for p in is_past],
            "source_id": ["open_meteo_delhi" if p else "open_meteo_forecast" for p in is_past],
        }
    )
    return df


def fetch_and_save_weather(
    *,
    url: str = DEFAULT_OPEN_METEO_URL,
    out_path: str | Path = Path("data/raw/weather/weather_delhi.parquet"),
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Fetch Open-Meteo hourly weather for Delhi and save partitioned provenance Parquet."""
    owns = client is None
    http = client or httpx.Client(timeout=20.0)
    try:
        resp = http.get(url)
        resp.raise_for_status()
        df = parse_open_meteo_payload(resp.json())
    finally:
        if owns:
            http.close()

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(target, index=False)
    obs_count = int((df["source_type"] == "observed").sum()) if not df.empty else 0
    return {
        "rows": int(len(df)),
        "observed_rows": obs_count,
        "predicted_rows": int(len(df) - obs_count),
        "path": str(target),
    }

