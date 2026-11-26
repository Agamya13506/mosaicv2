# MOSAIC v3.1 — Codex Context & Engineering Handoff

> **Read alongside:** `MOSAIC_PRD_v3.md` (v3.1, single source of truth) and `delhi-v3-ui-plan.md` (UI architecture & visual contracts).

---

## 1. Non-Negotiable Rules (from `MOSAIC_PRD_v3.md`)
1. **Delhi-only, real data only:** Never invent, mock, or generate synthetic ridership, fake vehicles, or fake events in the UI or app database.
2. **Five strict provenance labels on every number:** `Scheduled`, `Observed`, `Predicted`, `Estimated`, `Simulated` — always show the text label, never colour alone (`SourceTag` in `apps/web/app/delhi/parts.tsx`).
3. **Null means unknown:** If occupancy, bearing, or an endpoint/route metric is missing, display `"Unknown"` or `"Unavailable"` — never turn `null` into `0`.
4. **Published timetable is an estimate:** Static `mdb-3666` bus stop times average `18.0 km/h (IQR 0.13)`. Never show "delay vs. timetable" as a performance metric; use actual arrival/run times, headway regularity, bunching, and run-time variability.
5. **Advisory / Copy rules:**
   - Anomaly alerts must say `"behaviour consistent with a disruption"` (never assert a physical cause).
   - Advisory / recommendation UI must state `"Advisory only. The driver or dispatcher decides."`
   - Keep Next.js thin (UI, typed fetches, MapLibre, Recharts); all ML, routing, and simulation stay in Python (`apps/api`, `ml/`).
6. **Visual system ("Ice & Butter" in `apps/web/app/delhi/delhi.css`):**
   - Preserve exact §15.2 CSS tokens (`--navy: #2F4860`, `--cobalt: #7DA7D9`, `--cobalt-strong: #4A7BB8`, `--butter: #FFF7CC`, `--ice: #DCEEFF`, Instrument Serif + Inter, tabular numerals).
   - **Never blur the map.** Use `glass-dense` for tables, charts, and forms; max 2 stacked `backdrop-filter` layers.
   - Do **not** break the separate v1 prototype at `/prototype` or existing `apps/api/tests/test_api.py`.

---

## 2. What Is Already Built & Verified

### A. Real Delhi Datasets (`data/` — gitignored)
- **Static GTFS (`data/raw/gtfs_static/` & `data/processed/gtfs_static/`):**
  - `mdb-3666-202611231654`: Delhi Bus (DTC + DIMTS `v32`) — 2,574 routes, 6,862 stops, 80,357 trips, 2.74M stop_times.
  - `mdb-3668-202611231654`: Delhi Metro (DMRC) — 36 routes, 262 stops, 5,438 trips.
  - `mdb-3667-202611231654`: DMRC Accessibility Pathways — 2,653 stations/gates/lifts/platforms, 1,635 pathways.
  - `mdb-2867-202608310026`: Indian Railways (reference only).
- **Delhi OpenStreetMap (`data/raw/osm/delhi.osm.pbf`):** 26 MB extract covering full NCT Delhi (`76.839–77.345°E, 28.405–28.881°N`; 2.36M nodes, 168.8K highways, 13.2K walkways).
- **Live Delhi OTD Collector (`apps/collector/mosaic_collector/`):**
  - Actively polling `https://otd.delhi.gov.in/api/realtime/VehiclePositions.pb` every 30 s (key in `.env` as `OTD_API_KEY`, server-side only).
  - Writes date-partitioned Parquet to `data/raw/vehicle_positions/YYYY-MM-DD/positions_*.parquet` and health to `data/raw/collector_health.json`.
  - Note: OTD `position.speed` is always `0.0` (speeds are derived from consecutive GPS pings), `occupancy` & `bearing` are `NULL`, and `TripUpdates.pb`/`ServiceAlerts.pb` return `404`.
- **Open-Meteo Weather (`apps/collector/mosaic_collector/weather.py`):**
  - Archived to `data/raw/weather/weather_delhi.parquet` (past hours tagged `observed`, future hours tagged `predicted`).

### B. Dedicated ML Package (`ml/mosaic_ml/`) — Trained (`preliminary_v1`)
- `contracts.py`: 5-label provenance + `assert_observed_only()` guard.
- `matching.py`: Matches OTD live `trip_id` (`295_13_33`) against `mdb-3666` (`295_FULL_06_00`) via route + shape + start-time fallback (`low_confidence`), producing `data/processed/matched/latest/{stop_events.parquet, headways.parquet, validation_report.json}`.
- `arrival_model.py` (**Model A**): XGBoost vs. `TimetableBaseline` & `HistoricalMedianBaseline` with chronological splits + empirical $P_{10}/P_{50}/P_{90}$ intervals.
- `segment_model.py` (**Model B**): Segment travel-time quantiles + 4-tier fallback to OSM free-flow speed.
- `anomaly_model.py` (**Model C**): Operational rules + `IsolationForest` with `"behaviour consistent with a disruption"` phrasing.
- `datasets.py`, `reliability.py`, `splits.py`, `metrics.py`, `registry.py`, `gtfs_static.py`, `osm_roads.py`, `cli.py`.
- Trained artifacts are saved in `artifacts/` (`registry_summary.json`, `model_a_arrival/`, `model_b_segment_stats/`, `model_c_anomaly/`) with model cards in `docs/MODEL_CARDS/`. Tagged `preliminary: true` (1 service day so far; re-run `PYTHONPATH=ml .venv/bin/python -m mosaic_ml.cli train-all --version v2` as more days accumulate).

### C. FastAPI Live v3 Endpoints (`apps/api/app/v3_router.py`, mounted in `main.py`)
These endpoints are **live and tested** right now:
- `GET /api/v1/data/status` — collector health, archived days, matching summary.
- `GET /api/v1/stops/search?q=&limit=` — searches real Delhi bus & metro stops (`scheduled`).
- `GET /api/v1/vehicles/live?route_id=&limit=` — latest observed bus positions (`observed`, `occupancy: null`).
- `GET /api/v1/routes/{route_id}/reliability` — `headway_cv`, `bunching_rate`, `expected_random_wait_s`, `run_time_spread` ($P_{10}/P_{50}/P_{90}$).
- `GET /api/v1/models` — trained Model A/B/C registry & baseline comparison metrics.
- `GET /api/v1/forecast/routes?horizon=15|30|60&limit=` — Model A predicted route slowdowns (`predicted`).
- `GET /api/v1/anomalies?limit=` — Model C rule + Isolation Forest disruption signals (`predicted`).

### D. Frontend UI Skeleton (`apps/web/app/(delhi)/` & `apps/web/app/delhi/`)
- All 10 App Router routes exist (`/`, `/plan`, `/itinerary`, `/alerts`, `/reliability`, `/scenarios`, `/advisory`, `/coverage`, `/models`, `/evaluation`) with the Ice & Butter shell, `SourceTag`, and offline/empty states.
- Currently static wireframes: `apps/web/package.json` only has `next`, `react`, `react-dom`, `lucide-react`.

---

## 3. What Remains To Be Done

### Phase 1 — Frontend Wiring for Already-Live v3 Endpoints (Do First)
1. Install frontend packages in `apps/web`: `maplibre-gl`, `react-map-gl`, `recharts`, `@tanstack/react-query`, `zustand`, `zod` (and `openapi-typescript` for `packages/api-types`).
2. Set up typed API client + TanStack Query + loading/empty/stale/error-retry states using `NEXT_PUBLIC_API_URL` (`http://localhost:8000/api/v1`) and `NEXT_PUBLIC_MAP_STYLE_URL` (`https://tiles.openfreemap.org/styles/positron`, already in `.env`).
3. Wire screens backed by live `v3_router.py` endpoints:
   - **`/` (`LiveMap`):** Replace OpenStreetMap `<iframe>` with sharp **MapLibre GL JS** + OpenFreeMap vector tiles + ODbL attribution; render `/api/v1/vehicles/live`, `/api/v1/stops/search`, and `/api/v1/forecast/routes` strip.
   - **`/coverage` (`Coverage`):** Wire `/api/v1/data/status` (live collector health, archived days, matched trips, discard reasons).
   - **`/models` (`Models`):** Wire `/api/v1/models` (Model A vs. baselines, Model B coverage, Model C stats, preliminary banner).
   - **`/reliability` (`Reliability`):** Wire `/api/v1/routes/{route_id}/reliability` + `/api/v1/anomalies` with real Recharts charts.

### Phase 2 — Remaining Backend + Frontend Features (Build Backend Before Wiring Those Screens)
- **M2 Map GeoJSON & SSE:** Add `GET /api/v1/network/geojson` (from `mdb-3666` / `mdb-3668` shapes & stops) and `SSE /api/v1/vehicles/stream`.
- **M5 Journey Planner (`/plan`, `/itinerary`):** Set up OpenTripPlanner (Docker) or Python RAPTOR over `mdb-3666` + `mdb-3668` + `mdb-3667` + `delhi.osm.pbf`; implement `POST /api/v1/plan` with Model A $P_{10}$–$P_{90}$ re-ranking & Monte Carlo transfer probabilities.
- **M6 Alerts & Evaluation (`/alerts`, `/evaluation`):** Implement `GET/POST /api/v1/alerts`, `SSE /api/v1/alerts/stream`, `network_override` closure re-planning, and `GET /api/v1/evaluation/summary` replay backtest.
- **M7–M8 Tier 2 Simulator & Scenarios (`/scenarios`):** Trace-driven `Simulator`, route calibration (`GET /api/v1/simulation/calibration`), job queue + SSE, scenario runner, and accessibility maps.
- **M9–M10 Tier 3 Advisory & Continual Learning (`/advisory`):** Bounded hold advisor (`GET /api/v1/advisory`), offline RL policy gate, scheduled retraining, and drift reports.
- **M0/M2 Infra:** Migrate local Parquet/SQLite persistence to PostgreSQL 16 + PostGIS + Alembic via `docker-compose.yml`.

---

## 4. Verification Commands
```sh
# ML + Collector unit tests (17 passed)
PYTHONPATH=ml:apps/collector .venv/bin/python -m pytest -q ml/tests apps/collector/tests

# API unit tests (6 passed)
cd apps/api && ../../.venv/bin/python -m pytest -q

# Start API & Web
make api
make web4
```

