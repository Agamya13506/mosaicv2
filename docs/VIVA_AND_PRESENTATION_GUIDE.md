# MOSAIC v3.1 — Plain-English Viva, Code & Presentation Guide

> **What is MOSAIC?**  
> **MOSAIC** (*Multimodal Operational & Statistical Analytics for Intelligent Commuting*) is a real-data Delhi bus & Metro transit platform.  
> Think of it as **two connected brains**:
> 1. A **Data & ML Brain (Python)** that collects real Delhi bus GPS pings every 30 seconds, figures out true road speeds, predicts arrival time **windows** (never a fake single minute), catches sudden traffic slowdowns, and tests "what-if" policy changes.
> 2. A **Web App (Next.js + MapLibre)** that shows live moving buses, step-by-step multimodal trips (Bus + Metro + Walk + Fares + Lifts), and operations analytics in plain, non-technical language.

---

## Quick 10-Second Viva Soundbites (Memorize These!)

- **Why build MOSAIC instead of using static timetables?**  
  Static DTC schedules assume buses move at a flat ~18 km/h all day, and Delhi OTD live feeds send `speed = 0.0` with mismatched `trip_id`s. MOSAIC recovers true road behaviour from consecutive GPS pings and reports honest `P10–P50–P90` arrival ranges.
- **Why Parquet instead of CSV?**  
  Columnar compression: 5–10× smaller on disk and dramatically faster in Pandas when reading ~4,136 bus positions archived every 30 seconds.
- **Why XGBoost + Empirical Residual Quantiles (Model A)?**  
  XGBoost captures nonlinear rush-hour/weather patterns better than simple averages (beating Historical Median MAE **57.33s vs 64.10s**), and adding validation residual quantiles gives honest `P10–P90` uncertainty bands without assuming bell-curve errors.
- **Why Isolation Forest + Operational Rules (Model C)?**  
  Delhi OTD returns `404` on official `ServiceAlerts.pb` feeds, so there are no labeled "traffic jam" logs. Unsupervised Isolation Forest + 5 simple rules detect slowdowns without needing labeled incident ground truth.
- **Why Chronological Split with a 300s Purge Gap?**  
  Random shuffling leaks future traffic (e.g. 9:10 AM pings) into predicting 9:05 AM buses. Time-ordered splitting + boundary purging ensures zero data leakage.
- **Why Docker & Docker Compose?**  
  XGBoost needs C++ OpenMP (`libgomp1`), and our stack has 4 connected services (PostGIS database, FastAPI + ML server, 30s GPS Collector, Next.js UI). Docker guarantees the exact same environment on a laptop, CI, and Render cloud.
- **Why PostgreSQL + PostGIS *and* SQLite fallback?**  
  PostGIS natively indexes GPS points (`geography(Point, 4326)` + `GIST`) for production, while SQLite lets anyone clone and run the whole app locally with zero database setup.

---

## Table of Contents
1. [End-to-End Architecture (How Data Flows)](#1-end-to-end-architecture-how-data-flows)
2. [Our Tech Stack & Why We Use Every Tool (Including Docker)](#2-our-tech-stack--why-we-use-every-tool-including-docker)
3. [Real Data Sources, Delhi OTD Quirks & Data Contracts](#3-real-data-sources-delhi-otd-quirks--data-contracts)
4. [ML Models & Algorithms (Intuition + How the Code Works)](#4-ml-models--algorithms-intuition--how-the-code-works)
5. [Core Backend, Database & Frontend Code Walkthrough](#5-core-backend-database--frontend-code-walkthrough)
6. [Docker, CI & Cloud Deployment (Render + Vercel)](#6-docker-ci--cloud-deployment-render--vercel)
7. [Honest Limitations & Ethical Guardrails](#7-honest-limitations--ethical-guardrails)
8. [11-Slide Presentation Outline & 3-Minute Demo Script](#8-11-slide-presentation-outline--3-minute-demo-script)
9. [Comprehensive Viva Q&A Bank](#9-comprehensive-viva-qa-bank)

---

## 1. End-to-End Architecture (How Data Flows)

```text
 [1] REAL DELPHI FEEDS
     • Delhi OTD GTFS-RT (VehiclePositions.pb every 30s)
     • Static GTFS Schedules (Bus mdb-3666, Metro mdb-3668, Lifts mdb-3667)
     • OpenStreetMap (delhi.osm.pbf -> landmarks & street grid)
     • Open-Meteo API (hourly Delhi rain, visibility, wind)
            │
            ▼
 [2] COLLECTOR WORKER (`apps/collector/mosaic_collector/collector.py`)
     • Polls OTD protobuf every 30s -> saves Parquet per day (`data/raw/vehicle_positions/`)
            │
            ▼
 [3] PYTHON ML ENGINE (`ml/mosaic_ml/`)
     • `matching.py`      -> Maps raw GPS onto road shapes & stops -> `stop_events` + `headways`
     • `arrival_model.py` -> Model A (XGBoost + Baselines + P10/P50/P90 intervals)
     • `segment_model.py` -> Model B (4-tier empirical road segment lookup table)
     • `anomaly_model.py` -> Model C (5 threshold rules + Isolation Forest disruption detector)
     • `planner.py`       -> 0/1/2-transfer Bus+Metro+Walk router, Monte Carlo transfers, fares, lifts
     • `simulator.py`     -> Trace-driven what-if simulator (7 templates + 12-hub Delhi grid)
     • `advisory.py`      -> 90s-capped bus hold advisor with hazard safety guards
     • `continual.py`     -> Champion vs. Challenger retraining gate + 1-click rollback
            │
            ▼
 [4] FASTAPI SERVER (`apps/api/app/`) + DATABASE (`pg_store.py`)
     • Serves REST APIs + 4s live SSE streams + background Scenario Lab jobs
     • Saves alerts, rider notes & jobs in PostGIS (or SQLite fallback `mosaic.db`)
            │
            ▼
 [5] NEXT.JS WEB APP (`apps/web/app/`)
     • Interactive MapLibre Delhi Map (pulsing bus icons, live route tracker, animated loop)
     • Commuter Trip Planner, Rider Reports, Scenario Lab & Model Evidence Pages
```

---

## 2. Our Tech Stack & Why We Use Every Tool (Including Docker)

### Backend, Data & ML Stack
- **Python 3.12 + Pandas + NumPy + PyArrow:** Python is the standard ecosystem for ML; **PyArrow/Parquet** stores compressed columnar tables so scanning tens of thousands of bus pings takes milliseconds instead of seconds.
- **FastAPI (`apps/api`) + Pydantic + Uvicorn:** Fast, async-capable Python web framework. Validates every request automatically (e.g., lat/lon types, horizon `15|30|60`), auto-generates `/docs`, and supports **Server-Sent Events (`StreamingResponse`)** to push live bus positions every 4 seconds without browser polling overhead.
- **XGBoost (`XGBRegressor`):** Gradient boosted decision trees for tabular transit features (rain, hour, distance, recent speed). Outperforms linear baselines without requiring massive GPU clusters.
- **Scikit-learn (`IsolationForest`, `StandardScaler`):** Used in Model C to detect unusual traffic/bus telemetry without needing labeled crash/closure ground truth.
- **Joblib:** Fast binary serialization (`model.joblib`) for saving and hot-loading trained XGBoost and Isolation Forest pipelines.
- **GTFS-Realtime Bindings (`gtfs-realtime-bindings`):** Google's official Python protobuf decoder for reading Delhi OTD's binary `.pb` bus location streams.
- **Osmium (`pyosmium`):** Parses raw OpenStreetMap `.osm.pbf` binary files in C++/Python to extract 2.35M Delhi nodes into searchable landmarks (`delhi_places.parquet`).
- **PostgreSQL + PostGIS (with SQLite fallback):** PostGIS stores `location geography(Point, 4326)` with spatial `GIST` indexes and `JSONB` payloads for multi-user deployment; `mosaic.db` SQLite acts as an automatic zero-config fallback for local runs & tests.

### Frontend Stack (`apps/web`)
- **Next.js 15 + React 19 + TypeScript:** Organizes the 11 routes (`/`, `/map`, `/plan`, `/itinerary`, `/alerts`, `/reliability`, `/scenarios`, `/advisory`, `/coverage`, `/models`, `/evaluation`) cleanly, builds static/prerendered bundles quickly (`next build --webpack`), and catches type mismatches at compile time (`tsc --noEmit`).
- **Zod (`evidence-api.ts`):** Runtime schema validator checking API responses before React renders charts or numbers—preventing `NaN` or malformed server payloads from breaking the UI.
- **MapLibre GL JS (`map-canvas.tsx`) + OpenFreeMap / OpenStreetMap:** Open-source WebGL map renderer (no paid Mapbox key needed) drawing vector bus/metro networks, 250+ color-coded live buses, highlighted journey stops, pulsing custom HTML bus icon markers, and an animated traveler loop.
- **WebGL Water Shader (`water-shader.ts`) + Frosted Glass CSS (`delhi.css`):** Gives MOSAIC its signature **"Ice & Butter"** translucent aesthetic while respecting `prefers-reduced-motion` and `prefers-reduced-transparency`.

### Why Docker & Docker Compose (`Dockerfile`, `docker-compose.yml`)
Without Docker, running MOSAIC on a new server requires manually matching Node 22, Python 3.12, PostgreSQL 16, PostGIS 3.4, system C libraries like **`libgomp1`** (which XGBoost needs on Linux or it crashes with `libgomp.so.1 not found`), and running 4 separate terminal processes (`db`, `api`, `collector`, `web`).
- **`apps/api/Dockerfile`:** Uses `python:3.12-slim`, installs `libgomp1`, installs ML + API dependencies (`apps/api/requirements.txt`), copies `ml/mosaic_ml`, `apps/api/app`, and `apps/collector/mosaic_collector`, and starts Uvicorn on dynamic `${PORT:-8000}` (so both local port 8000 and Render's dynamic `$PORT` work automatically).
- **`apps/web/Dockerfile`:** Uses `node:22-alpine`, installs npm packages, bakes `NEXT_PUBLIC_API_URL` at build time, runs `npm run build`, and serves on port `3000`.
- **`docker-compose.yml`:** Starts **all 4 containers together** (`db`, `api`, `collector`, `web`) with healthchecks (`pg_isready` waits for PostGIS before `api` boots) and persistent named volumes (`transit-db`, `mosaic-data`, `./data`, `./artifacts`).

---

## 3. Real Data Sources, Delhi OTD Quirks & Data Contracts

### 3.1 Real Feeds Audited (`docs/DATA_AUDIT.md`)

| Feed / File | Agency / Source | Size in Workspace | Key Fact | Provenance |
| --- | --- | --- | --- | --- |
| `mdb-3666` | DTC + DIMTS Delhi Bus | **2,574 routes**, **6,862 stops**, **2.73M stop times** | Implied timetable speed = **18.0 km/h (IQR 0.13)** | `scheduled` |
| `mdb-3668` | DMRC Delhi Metro | **36 lines**, **262 stations**, **128k stop times** | Implied speed = **29.47 km/h** (no live Metro GPS) | `scheduled` |
| `mdb-3667` | DMRC Accessibility | **2,653 nodes** (`pathways.parquet`) | `pathway_mode == 5` identifies working elevators/lifts | `scheduled` |
| Delhi OTD | `VehiclePositions.pb` | ~**4,136 active buses**, **1,444 routes** (~431 KB / 30s) | 94.0% of live route IDs match `mdb-3666` | `observed` |
| OpenStreetMap | `delhi.osm.pbf` | **2.35M nodes**, **168k highways** | Powers neighborhood/landmark autocomplete | `scheduled` |
| Open-Meteo | Hourly Weather API | Rain mm, temperature, visibility, wind | Past hours = `observed`; future = `predicted` | `observed` / `predicted` |

### 3.2 Real-World Delhi Data Quirks We Solved
1. **OTD `speed` is always `0.0` (`bearing` and `occupancy` are `NULL`):**  
   *Code fix (`apps/api/app/v3_router.py` -> `compute_live_kinematics`):* We compare the last **2** archived Parquet files, calculate haversine distance and compass bearing per `vehicle_id` when timestamps differ by `5–600s`, and derive true `speed_kmh` (filtering GPS spikes `> 95 km/h`).
2. **`0 / 4,136` direct `trip_id` matches:**  
   Live OTD sends `295_13_33`, while static `mdb-3666` stores `295_FULL_06_00`.  
   *Code fix (`ml/mosaic_ml/matching.py`):* Falls back to matching by `route_id` + GPS proximity to stops/shapes + nearest scheduled trip time, explicitly flagging these matches as `low_confidence`.
3. **Missing OTD `ServiceAlerts.pb` & `TripUpdates.pb` (`404`):**  
   *Code fix:* Combines **Model C anomaly warnings**, **admin manual closure notices**, and **45-minute unverified rider notes**.

### 3.3 The 5 Provenance Labels & Leak Guard (`ml/mosaic_ml/contracts.py`)
Every metric carries one of five honest tags (`SourceType`):
`scheduled` | `observed` | `predicted` | `estimated` | `simulated`

```python
# Inside ml/mosaic_ml/contracts.py
def assert_observed_only(df: pd.DataFrame, *, source_col: str = "source_type", context: str = "supervised training") -> None:
    invalid = sorted(set(df[source_col].dropna().astype(str)) - {"observed"})
    if invalid:
        raise ValueError(f"PRD Rule 3 violation in {context}: found non-observed source_type {invalid}.")
```
*Why this matters in Viva:* It proves structurally in code that neither Model A, B, nor C can ever accidentally train on schedule guesses or simulated outputs.

---

## 4. ML Models & Algorithms (Intuition + How the Code Works)

### 4.1 Step 0 — GPS Map-Matching (`ml/mosaic_ml/matching.py`)
**Plain Idea:** Raw GPS points say *"bus X is at lat/lon at 9:03:15 AM"*. To train ML models, we must convert pings into *"bus X reached Stop S2 after taking 192 seconds from Stop S1"*.
- **Code flow (`match_positions_to_stops`):**
  1. Indexes curved road geometries from GTFS `shapes.txt` (`shape_index`) so distances track curved roads instead of straight lines.
  2. Groups incoming positions by `(vehicle_id, trip_id)`. Rejects sparse trips or broken trajectories where GPS gap exceeds `max_gap_seconds` (`gps_gap_exceeded`).
  3. Projects each ping onto the route's cumulative distance curve and linearly interpolates exact stop crossing timestamps (`stop_events.parquet`).
  4. `compute_headways()` sorts arrivals at each `(route_id, stop_id)` and takes consecutive arrival differences (`headway_seconds`).

### 4.2 Zero-Leakage Chronological Split (`ml/mosaic_ml/splits.py`)
**Code flow (`chronological_split`):**
- Sorts rows strictly ascending by `observed_at`.
- Splits **`65% train / 15% validation / 20% test`** and deletes rows inside a `purge_gap_seconds` (300s) window around split cuts so overlapping trips never span train and test.
- Asserts `train_max_time < val_min_time` and `val_max_time < test_min_time`.

---

### 4.3 Model A — Arrival & Run-Time Predictor (`ml/mosaic_ml/arrival_model.py`, `features.py`)
- **Purpose:** Predicts actual segment travel time (`run_time_seconds`) plus realistic **P10 (fast) / P50 (typical) / P90 (slow)** arrival bounds.
- **Exact 14 Input Features (`ARRIVAL_FEATURE_COLUMNS` in `features.py`):**
  - Trip geometry: `distance_remaining_m`, `stop_seq`, `stops_remaining`
  - Calendar/Time (IST): `hour_of_day`, `day_of_week`, `is_weekend`, `is_holiday`
  - Live telemetry state: `current_speed_kmh`, `recent_speed_kmh`, `time_since_last_stop_s`, `prev_segment_run_time_s`, `recent_headway_s`
  - Prior context: `hist_median_remaining_s`, `rain_mm` (Open-Meteo)
- **Code flow (`train_arrival_models`):**
  ```python
  tt_base = TimetableBaseline().fit(split.train)          # Static schedule baseline
  med_base = HistoricalMedianBaseline().fit(split.train)  # Primary empirical baseline
  xgb = XGBRegressor(n_estimators=200, max_depth=5, learning_rate=0.05, subsample=0.85, colsample_bytree=0.85)
  xgb.fit(x_train, y_train)
  ```
  1. Evaluates `XGBRegressor` vs `HistoricalMedianBaseline` strictly on the **validation split** to pick `recommended_model`.
  2. **Uncertainty (`_quantiles`):** Calculates validation residuals `residuals = y_val - chosen_val_pred`, computes the 10th, 50th, and 90th percentiles per `(route_id, hour_band)` (minimum 5 samples, else global residual quantiles), and adds them during `predict_frame()` so wider-variance routes automatically get wider P10–P90 bands.
- **Preliminary Observed Results (`docs/MODEL_CARDS/model_a_arrival.md`, 1 service day — 56,602 train / 13,062 val / 17,416 test rows):**
  - Historical Median Test MAE: **64.10 s** (RMSE **201.18 s**)
  - XGBoost Test MAE: **57.33 s** (RMSE **152.90 s**) — outperforms the historical baseline!
  - Nominal 80% Interval Coverage: **72.08%**.

---

### 4.4 Model B — Segment Travel-Time Quantile Database (`ml/mosaic_ml/segment_model.py`)
- **Purpose:** Empirical empirical lookup (`SegmentTravelModel`) holding `p10, p25, p50, p75, p90, mean, std, n` across **9,582 segment-hour buckets** (`1,580` bus routes covered in `preliminary_v1`).
- **4-Tier Fallback Hierarchy (`lookup()`):**
  1. `(segment_id, hour_band, day_type)` -> `high` confidence
  2. `segment_id` across all hours -> `medium` confidence
  3. `(route_id, hour_band)` -> `low` confidence
  4. OSM road free-flow speed estimate (`length_m / 20 km/h`) -> `low_confidence`

---

### 4.5 Model C — Hybrid Disruption Detector (`ml/mosaic_ml/anomaly_model.py`)
- **Purpose:** Flags abnormal slowdowns or bunching clusters (`source_type="predicted"`).
- **Two Layers Combined in `AnomalyDetector.detect()`:**
  1. **5 Human-Readable Rules (`_evaluate_rules`):**
     - `stopped_away_from_stop`: speed $\le 1\text{ km/h}$ for $\ge 4\text{ min}$ while $\ge 60\text{ m}$ from a stop.
     - `headway_gap`: bus spacing $> 2\times$ typical headway.
     - `run_time_spike`: segment took $> 2\times$ normal time.
     - `stale_telemetry`: GPS older than `180s`.
     - `quiet_busy_segment`: busy corridor suddenly reports zero activity.
  2. **Unsupervised ML (`IsolationForest`):** `StandardScaler` + `IsolationForest(n_estimators=150, contamination=0.03)` trained on 4 observed features (`speed_kmh`, `run_time_ratio`, `headway_ratio`, `segment_speed_drop`). Outliers (`predict == -1`) trigger alerts even when no single threshold rule trips.
- **Safe Language Guardrail:** Messages always say `"behaviour consistent with a disruption (...)"`—never claiming unverified physical causes like *"accident"*.

---

### 4.6 Reliability Formula, Multimodal Planner, Simulator, Advisory & Continual Retraining
- **Reliability Metrics (`ml/mosaic_ml/metrics.py`, `reliability.py`):**
  - **Random-Arrival Expected Wait:** $E[W] = \frac{E[H^2]}{2 \, E[H]}$ — when buses bunch (`2m, 18m` instead of `10m, 10m`), wait time jumps from `5 min` to **`8.2 min`**.
  - **Headway CV:** $\sigma_H / \bar{H}$ (lower = steadier gaps).
  - **Bunching Rate:** Share of headways $< 0.25 \times H_{\text{scheduled}}$.
- **Multimodal Journey Planner (`ml/mosaic_ml/planner.py` -> `plan_journeys`):**
  - `_nearest_stops()` reserves up to **4 Metro stations within 2.8 km** alongside nearest stops so dense bus stops don't drown out Metro stations.
  - Searches **0-, 1-, and 2-transfer** paths across Bus, Metro, and explicit Walk steps (`>= 60 m`).
  - Runs **1,000 Monte Carlo draws** (`_monte_carlo_transfer_prob`) to compute transfer connection probability (`overall_success_prob`).
  - Reads `mdb-3667/pathways.parquet` (`pathway_mode == 5`) for **step-free Metro lift filtering**, computes **INR fare estimates** (`_estimate_fare_inr`: ₹10–₹25 bus / ₹10–₹60 DMRC distance slab), flags **late-night departures (`22:30–05:30 IST`)**, and excludes routes/stops listed in active official closure overrides.
- **Trace-Driven Simulator (`ml/mosaic_ml/simulator.py` -> `run_what_if_scenario`):**
  - Resamples real recorded segment travel times (`Model B`) 5–100 times across **7 intervention templates** (`road_closure`, `add_service`, `change_service`, `remove_service`, `new_road`, `metro_closure`, `rain_or_event_replay`) returning **P5 / P50 / P95** distributions + a **12-hub Delhi `accessibility_grid`** + calibration check (`calibrate_simulator`).
- **Bus Holding Advisory (`ml/mosaic_ml/advisory.py` -> `compute_hold_advice`):**
  - If leader gap drops below `70%` of scheduled headway, recommends a hold bounded to **`MAX_HOLD_SECONDS = 90`**, cut in half if a follower bus is also bunched close behind, and forced to **`0s`** if `hazard_at_stop` or `is_terminal` is true. Always outputs `"Advisory only. The driver or dispatcher decides."`
- **Continual Retraining & Rollback (`ml/mosaic_ml/continual.py`):**
  - Trains a Model A challenger on newest `stop_events`, scores **both** challenger and active champion on the same latest 20% holdout window, promotes **only if challenger MAE $\le$ champion MAE**, logs to `continual_log.json`, and supports 1-click `rollback_champion()`.

---

## 5. Core Backend, Database & Frontend Code Walkthrough

### 5.1 Backend (`apps/api/app/`)
- **`main.py`:** Initializes FastAPI, mounts both `v3_router` and `full_router`, configures `CORSMiddleware` (`CORS_ORIGINS`, headers `Content-Type` + `X-Admin-Token`), exposes `/api/v1/health`.
- **`v3_router.py`:**
  - `resolve_artifact_path(model_name, preferred_version)`: Resolves `model.joblib` cleanly across Model A/B/C even when Model A is promoted by continual retraining to a new timestamp version while Model B/C stay at `preliminary_v1`.
  - `compute_live_kinematics()`: Two-poll haversine speed & compass bearing derivation for `/vehicles/live`.
  - `/forecast/routes`: Supports `horizon` (`15|30|60`) and rush-hour `hour` (`0..23` IST).
- **`v3_full_router.py`:**
  - `/vehicles/stream`: 4-second live SSE bus feed.
  - `/routes/search` & `/routes/{route_id}/track`: Live bus count sorting, full route polyline geometry, cumulative stop ETAs, and next 5 upcoming stops (IST) per live bus.
  - `/plan`: Calls `plan_journeys()` with active closure overrides (`banned_stops`, `banned_routes`, `penalized_routes`) and attaches `active_closures` + `service_warning`.
  - `/scenarios/v3*` + `/jobs/*`: Async background thread simulator execution polled cleanly by the frontend.
  - `/reports`: Community crowding/AC/gate notes with **45-minute automatic expiry**.
  - `/models/history`, `/models/retrain`, `/models/rollback`, `/models/auto-schedule` (02:00 IST nightly background loop).
- **`pg_store.py`:** Creates PostGIS `source_type` enum, `v3_state (JSONB)`, and `stop_geo (GIST)` when `PGHOST`/`PGDATABASE`/`PGUSER` are present; falls back automatically to SQLite (`mosaic.db`).

### 5.2 Frontend (`apps/web/app/delhi/`)
- **`shell.tsx` & `delhi.css`:** Persistent **"Ice & Butter"** frosted-glass layout (`--navy-deep #223548`, `--cobalt #4A7BB8`, `--butter #FFF7CC`, `--ice #DCEEFF`), WebGL water backdrop, shared `JourneyContext`, and non-overlapping map overlay grid (`.atlas-right-stack`).
- **`map-canvas.tsx` (`DelhiAtlas`):**
  - Renders MapLibre GL JS layers (`routes-bus`, `routes-metro`, `stops-layer`, `vehicles-layer` colored coral `< 6 km/h` vs butter moving, `routes-planned-glow`, `plan-stops`, looping animated `plan-traveler` dot, and pulsing HTML `Marker` `.live-bus-marker` bus icons synced to the 4s SSE stream).
  - Includes SVG visuals (`TripTravelFigure` and `RouteProgressFigure`) inside the side panel alongside ordered trip steps and live next-stop ETAs.
- **`travel.tsx`:** `LiveMap` (with Peak-Hour scrubber & Saved Commutes), `Planner` (step-free lift checkbox, explicit walk steps, INR fares, night warning, share link), `Itinerary`, and `Alerts` (official closures + Model C warnings + 45-min unverified rider notes).
- **`analysis.tsx` & `evidence.tsx`:** Interactive Scenario Lab (with 12-hub grid), Dispatcher Hold Advisory, Coverage, Models (retrain/rollback/nightly schedule toggle), auto-triggered Reliability (`?route=...`), and Replay Evaluation.

---

## 6. Docker, CI & Cloud Deployment (Render + Vercel)

- **Verified Checks:**
  - `PYTHONPATH=ml:apps/collector .venv/bin/python -m pytest -q ml/tests apps/collector/tests` -> **23 passed**
  - `cd apps/api && ../../.venv/bin/python -m pytest -q` -> **7 passed**
  - `cd apps/web && npm run typecheck && npm run build` -> **0 errors**, **15/15 static pages**
- **Cloud Split:**
  - **Vercel (`apps/web`):** Hosts the Next.js frontend with `NEXT_PUBLIC_API_URL=https://<your-render-api>/api/v1` (zero secrets on Vercel).
  - **Render (`apps/api/Dockerfile`):** Hosts the Dockerized Python API (+ optional 30s collector), using dynamic `${PORT:-8000}`, health check `/api/v1/health`, Persistent Disk mounted for `data/` + `artifacts/` + `mosaic.db`, and env vars `CORS_ORIGINS`, `OTD_API_KEY`, `MOSAIC_DATA_DIR`, `ARTIFACTS_DIR`, `MOSAIC_DB`, `MOSAIC_ADMIN_TOKEN`.

---

## 7. Honest Limitations & Ethical Guardrails

1. **No Live Metro GPS:** DMRC does not publish live Metro train telemetry; Metro legs clearly show `"Scheduled"` timetable estimates.
2. **Preliminary Multi-Day Window:** Collector should archive 3–4 continuous weeks for full seasonal ML accuracy (`preliminary: True` disclosure stays visible until then).
3. **No Public Ridership Counts:** OTD `occupancy_status` is `NULL`, so Scenario Lab explicitly discloses it measures transit time changes, not car traffic or passenger volume shifts.
4. **Human-in-the-Loop Advisory:** Holding advice always carries `"Advisory only. The driver or dispatcher decides."` and never overrides safety hazards.

---

## 8. 11-Slide Presentation Outline & 3-Minute Demo Script

1. **Title:** MOSAIC v3.1 — Uncertainty-Aware Delhi Transit Intelligence
2. **Problem Statement:** Constant-speed schedules, bunching, OTD feed gaps (`speed=0`, `404` alerts, mismatched `trip_id`)
3. **Architecture & Real-Data Guarantee:** Collector → ML → FastAPI → Next.js + 5 Provenance Labels & `assert_observed_only`
4. **Map-Matching & Telemetry Recovery:** `shapes.txt` projection + 2-poll speed/bearing recovery
5. **Model A (Arrival Time):** 14 features, chronological 65/15/20 purged split, XGBoost (57.33s MAE) + P10–P90 bands
6. **Models B & C (Segments & Anomalies):** 4-tier segment stats + 5 rules + Isolation Forest
7. **Commuter App:** Bus+Metro+Walk planner, DMRC lifts, Monte Carlo transfers, fares, closures & rider notes
8. **Live Map Demo Highlights:** Pulsing bus icons, 4s SSE updates, animated traveler path & SVG diagrams
9. **Operations & Simulation:** Scenario Lab (7 templates + 12-hub grid) & 90s-capped hold advisor
10. **MLOps & Deployment:** Continual champion/challenger gate, rollback, Docker, Render + Vercel
11. **Limitations & Next Steps:** Multi-week archive, shareable commutes, peak-hour corridor analytics

**3-Minute Live Demo Flow:**  
`Coverage` (live collector proof) -> `Live Map` (click bus -> **Track Bus live**, inspect pulsing bus icon + next 5 stops + 6 PM scrubber) -> `Plan` (*Delhi Cantt -> Rajiv Chowk*, step-free toggle, explicit Walk steps + `~₹` fare -> **Show on map**) -> `Scenarios` (**Metro closure** + 12-hub grid) -> `Models` (XGBoost vs Median + continual retrain history).

---

## 9. Comprehensive Viva Q&A Bank

**1. Why couldn't you train ML directly on `stop_times.txt`?**  
Static schedules assume constant speed (~18 km/h all day). Training on schedules teaches fake guesses; `assert_observed_only()` blocks non-`observed` targets at runtime.

**2. How did you fix OTD `speed = 0.0` and mismatched `trip_id`s?**  
`compute_live_kinematics` derives `speed_kmh` and `bearing_deg` from haversine distance between the last 2 GPS polls (`5–600s`, capped at `95 km/h`). `matching.py` bridges `295_13_33` vs `295_FULL_06_00` via `route_id` + proximity + closest scheduled start time (`low_confidence`).

**3. Why XGBoost instead of Deep Learning (LSTM/Transformers)?**  
Tabular features (~14 numeric/time columns) with medium-scale daily transit records train in seconds, resist overfitting, don't require GPUs on Render, and beat the historical median baseline (`57.33s` vs `64.10s` MAE).

**4. Why empirical residual quantiles instead of $\pm 1.96 \sigma$?**  
Traffic delays are skewed (right-tailed—a bus can't arrive 20 minutes early, only late). Quantiles on validation residuals preserve natural asymmetry per `(route_id, hour_band)`.

**5. Why Expected Wait $E[W] = E[H^2] / (2 E[H])$ instead of $E[H]/2$?**  
In renewal theory, random passengers arrive more often during long gaps than short gaps. Uneven spacing (`2 min, 18 min`, mean `10 min`) raises average wait from `5.0 min` to `8.2 min`.

**6. How does Model C work without labeled accident datasets?**  
It pairs 5 interpretable operational rules (`stopped_away_from_stop`, `run_time_spike`, `headway_gap`, `stale_telemetry`, `quiet_busy_segment`) with unsupervised `IsolationForest` outlier scoring, always phrased cautiously as *"behaviour consistent with a disruption"*.

**7. Why didn't Model A continually retraining break Model C alerts, and how did you prevent it?**  
Originally continual retraining bumped `registry_summary.json` version to `v_20261126T...` while Model C remained under `preliminary_v1`. Adding `resolve_artifact_path()` lets every model family resolve its active version cleanly with fallback to `preliminary_v1`.

**8. How does the planner prevent dense bus stops from hiding Delhi Metro stations?**  
`_nearest_stops()` reserves up to 4 nearest `metro:` stations within `2.8 km` alongside nearest bus stops, and sorts `metro:` connections first during transfer hub expansion.

**9. What safety checks exist in the Holding Advisor (`advisory.py`)?**  
Holds are strictly capped at `90s`, halved if a follower bus is already bunched behind, forced to `0s` when `hazard_at_stop` or `is_terminal` is true, and always labeled `"Advisory only. The driver or dispatcher decides."`

**10. Why Docker and why split Vercel + Render?**  
Docker packages XGBoost's native `libgomp1`, PostGIS, Collector, API, and Web consistently across machines. In cloud hosting, Vercel serves fast static Next.js pages while Render hosts stateful Python ML artifacts, SSE streams, persistent disks, and background collectors.
