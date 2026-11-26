# MOSAIC v3.1 — Data Audit (`docs/DATA_AUDIT.md`)

**Generated:** 2026-11-26T07:58:30.635928+00:00

## 1. Extracted Static GTFS Feeds (Mobility Database)

| Feed ID | Agency | Version | Routes | Stops | Trips | Stop Times | Implied Stop-to-Stop Speed | Provenance |
|---|---|---|---|---|---|---|---|---|
| `mdb-2867-202608310026` | Indian Railways | 2026-08-30-02-22-43 | 10,594 | 8,550 | 10,594 | 207,224 | N/A | `scheduled` |
| `mdb-3666-202611231654` | Delhi Transport Corporation, Delhi Integrated Multi-Modal Transit System Ltd. | v32 | 2,574 | 6,862 | 80,357 | 2,737,136 | 18.0 km/h (IQR 0.13) | `scheduled` |
| `mdb-3667-202611231654` | N/A (Accessibility/Pathways) | — | 0 | 2,653 | 0 | 0 | N/A | `scheduled` |
| `mdb-3668-202611231654` | Delhi Metro Rail Corporation | — | 36 | 262 | 5,438 | 128,434 | 29.47 km/h (IQR 8.67) | `scheduled` |

## 2. Known Static Data Limitations (PRD §5.1a)
1. **Schedule-only (`scheduled`), no observed outcomes (`observed`):** These four archives contain static GTFS schedules and DMRC station accessibility pathways only. Under PRD v3.1 Rules 1 & 3, static `stop_times.txt` cannot be used as supervised training labels for Model A, B, or C.
2. **OTD constant-speed timetable assumption:** Measured implied inter-stop speed in `mdb-3666` (DTC + DIMTS) confirms static schedules are approximate constant-speed estimates, reinforcing PRD Rule 14 (predict actual run times rather than timetable deviation).
3. **Indian Railways (`mdb-2867`):** National rail GTFS extracted and audited for reference; MOSAIC v3.1 scope is Delhi bus + Delhi Metro (`mdb-3666`, `mdb-3668`, `mdb-3667`).

## 3. Live Delhi OTD GTFS-Realtime Audit (M1 Probe)
- **Endpoint:** `https://otd.delhi.gov.in/api/realtime/VehiclePositions.pb` (HTTP 200, ~431 KB protobuf).
- **Coverage snapshot:** 4,136 active vehicles across 1,444 routes; 1,357 / 1,444 live `route_id`s (94.0%) match `mdb-3666`.
- **Populated fields:** `lat`, `lon`, `trip_id` (4,136 / 4,136), `route_id` (4,136 / 4,136). `speed` is always emitted as `0.0` (placeholder, not true speed; speeds are derived from consecutive GPS pings). `bearing` and `occupancy_status` are absent (`0 / 4,136`) and preserved as `NULL`.
- **`trip_id` match rate vs `mdb-3666`:** Exact `trip_id` match is `0 / 4,136` because live OTD uses `<route_id>_<HH>_<MM>` (e.g. `295_13_33`) whereas Mobility Database `mdb-3666` uses `<route_id>_FULL_<HH>_<MM>` (e.g. `295_FULL_06_00`). `mosaic_ml.matching` bridges this via route + shape proximity + start-time fallback (`low_confidence`).
- **Additional feeds:** `TripUpdates.pb` and `ServiceAlerts.pb` return HTTP 404 on OTD (not provided; alerts rely on manual entry + Model C inference).
- **Collector (`apps/collector`):** Built to archive 30s polls into date-partitioned Parquet under `data/raw/vehicle_positions/YYYY-MM-DD/`. Target 3–4 weeks of continuous archive for full Model A/B/C training; earlier runs must be labelled preliminary.

## 4. OpenStreetMap & Weather Sources
- **OSM Extract (`data/raw/osm/delhi.osm.pbf`):** 2,358,794 nodes, 460,749 ways, 168,826 highways, 13,196 walkways covering full NCT Delhi (`76.839–77.345°E, 28.405–28.881°N`; ODbL attribution).
- **Weather (`data/raw/weather/weather_delhi.parquet`):** Open-Meteo hourly observations (`temperature_2m`, `rain`, `precipitation`, `wind_speed_10m`, `visibility`) for `28.6139, 77.2090`; past hours tagged `observed`, future hours tagged `predicted`.

### Portal terms and collection cadence

OTD documents authenticated vehicle positions and describes static bus timings as rough estimates. The access application records intended use. The posted terms describe permission tied to the stated use and time frame. The team must confirm the scope granted for this project, including archive retention and redistribution. The reviewed public documentation does not specify a numeric request quota. The collector interval is a project setting. [OTD documentation](https://otd.delhi.gov.in/documentation/) · [Access application](https://otd.delhi.gov.in/data/realtime/) · [Terms](https://otd.delhi.gov.in/static/assets/terms-and-conditions.pdf)
