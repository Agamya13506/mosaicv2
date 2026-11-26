# MOSAIC — Product Requirements Document (PRD)

**Product:** MOSAIC — AI-Powered Urban Mobility Intelligence
**Version:** 1.0
**Date:** 13 November 2026
**Context:** CS1224 Artificial Intelligence, JK Lakshmipat University (IET), Jaipur. Faculty guide: Dr. Akshat Agrawal.
**Team:** Tanya Jain, Agamya Singh Chauhan, Daksh Kumar, Vansh Sharma, Naina Singh Rao.
**Audience:** Developers and AI coding assistants (Cursor, Windsurf, Claude Code, Copilot, etc.) implementing the project.
**Project state:** **Greenfield. Nothing has been built yet.** There is no repository, no frontend, no backend, no data, no models and no simulator. Everything in this document is built from scratch, starting at Milestone 0.

---

## 0. How to use this document (read first, AI IDE)

This file is the **single source of truth** for building MOSAIC. Follow these rules while implementing:

1. **Build in milestone order** (Section 21). Do not start a later milestone until the earlier one's acceptance criteria pass.
2. **Never invent data silently.** Every data record, prediction, chart number and scenario result carries a provenance label: `real`, `synthetic` or `simulated`. This is the most important invariant in the product (Section 4).
3. **MOSAIC recommends; humans decide.** No feature may imply that MOSAIC controls real vehicles, signals or infrastructure.
4. **Keep the Next.js layer thin.** UI, routing, and typed API calls only. All ML, simulation, optimization and data logic lives in the Python backend.
5. **Prefer a modular monolith.** One Next.js app, one FastAPI app, one Postgres/PostGIS database. Do **not** add Kafka, Kubernetes, GraphQL, microservices per model, or reinforcement learning.
6. **Baselines before fancy models.** Every ML module ships with a simple baseline, and the report must show whether the advanced model actually beats it.
7. **Match the visual direction exactly** (Section 14). Use the design tokens; do not introduce new colours, fonts or radii without updating this document.
8. **When something is ambiguous or blocked** (for example, no real ridership data), choose the option that is honest and reversible, document it in `docs/DECISIONS.md`, and continue.
9. **Wording rules** (Section 22) apply to all UI copy, code comments, README text and generated reports.
10. **Assume an empty starting point.** Do not look for, import, or refer to any existing code, prototype, screens, datasets or trained models. Create every file, schema, component, dataset generator and model described here from nothing, in milestone order.

---

## 1. Product overview

### 1.1 One-sentence pitch
MOSAIC is a web-based, digital-twin-driven decision-support platform that forecasts passenger demand and transit disruption, tests possible interventions in simulation, and recommends operational plans so public transport can be more reliable, efficient and resilient.

### 1.2 The problem
A city's public transport behaves like one connected network, not a set of separate routes. A blocked road delays the buses on it, passengers pile up at the next stops, and the delay spreads to other routes. A cricket match or festival can suddenly fill a station when there are not enough spare buses to respond. People who run these networks struggle with three things:

- **Seeing the whole picture.** Routes, vehicles and delays live in different places, so there is no single network view.
- **Knowing what comes next.** A timetable shows what was planned, not how crowded a stop will be in the next hour or which route is about to fall behind.
- **Choosing the best response.** Even after a problem is spotted, it is hard to try out options (more buses, higher frequency) and compare them before committing.

### 1.3 The solution
MOSAIC runs a five-step loop:

**Observe → Predict → Simulate → Optimize → Explain**, with a feedback loop that compares predictions to what actually happened.

| Step | What MOSAIC does | Main technology |
|---|---|---|
| Observe | Ingest and validate transit schedules (GTFS), live feeds where available, road network (OSM), weather, events; tag everything with provenance | Python, GTFS parser, PostGIS |
| Predict | Forecast demand, travel time/delay, crowding; detect anomalies | scikit-learn, XGBoost, Isolation Forest |
| Simulate | Run "what-if" scenarios (road closure, event surge, fleet shortage) on a digital twin | Custom Python discrete-time simulator |
| Optimize | Choose the best feasible plan under fleet, headway and budget constraints | OR-Tools |
| Explain | Show the recommendation with reasons, trade-offs, assumptions and uncertainty | Next.js dashboard (optional grounded LLM later) |

### 1.4 What MOSAIC is not
- Not a consumer navigation app and not a Google Maps replacement. Google Maps helps one traveller get from A to B; MOSAIC helps an **operator** decide how to run the network.
- Not a controller of real buses or traffic signals.
- Not one LLM pretending to predict transport conditions. Numbers come from validated models, the simulator and the optimizer.
- Not dependent on privileged access to any private transit system.

### 1.5 Current status: starting from scratch
Nothing is done. The project starts from an empty repository, and every part of MOSAIC has to be built:

- the monorepo, tooling, Docker setup and CI;
- the database schema and the data foundation (demo network, GTFS import, validation, provenance);
- the Next.js frontend and the whole visual design system;
- the FastAPI backend, jobs and API;
- the ML models, with data generated or collected from nothing;
- the digital-twin simulator and the optimizer;
- the evaluation, experiments and documentation.

Because there is no existing prototype, no screen, number or model output may be shown until the backend that produces it exists. Early screens MUST be built against real API responses (even if the data is synthetic and labelled), not hard-coded placeholder numbers. The milestone plan in Section 21 is the build order from zero.

---

## 2. Goals and non-goals

### 2.1 Goals (MVP)
- G1. One **bounded transit network** loaded end to end (real GTFS if available, otherwise a synthetic demo network), visualised on a map with data freshness and provenance.
- G2. At least **one supervised prediction model with valid labels** (demand or ETA), compared honestly against a baseline on a chronologically held-out period.
- G3. **Rule-based plus ML anomaly detection** with measured false-alarm rate.
- G4. A **passenger-flow/crowding estimator**, clearly labelled as an estimate.
- G5. A **digital twin** that runs at least **three repeatable scenarios** (road closure, demand surge, fleet shortage).
- G6. **One feasible optimization task** (allocate buses and set headways) producing a recommended plan with trade-offs.
- G7. A **Next.js operations dashboard** showing forecasts, scenario comparison, recommendations and provenance.
- G8. A **repeatable end-to-end demo** (Section 17) that shows the decision loop, not just charts and moving bus icons.

### 2.2 Non-goals (MVP)
- Direct control of real traffic signals or vehicles.
- Claims of city-wide real-time performance without real feeds.
- Training an LLM from scratch.
- Claims of accurate real-world occupancy without measurements.
- Supporting every city. One bounded network must work first.
- A polished consumer passenger app. (An optional lightweight passenger view is a later extension.)
- Authentication, multi-tenancy, billing.

### 2.3 Primary research question
> Does forecast-informed bus allocation reduce **simulated** passenger waiting time compared with fixed allocation under disruptions, and how sensitive is that benefit to forecast error?

Secondary questions: Does demand forecasting beat a seasonal-naive baseline on held-out dates? Which disruptions hurt network performance most? How do waiting time, operating cost and capacity violations trade off?

---

## 3. Users and use cases

### 3.1 Primary persona: Transit operations planner ("Asha")
Works in a control room or planning office of a city bus operator. Wants a network-wide view, early warning of trouble, and a way to compare responses before acting. Not a data scientist; needs plain explanations and visible assumptions.

**Key jobs to be done:**
1. See the state of the network and how fresh each data source is.
2. See where demand, delay and crowding are predicted to rise in the next 15, 30 and 60 minutes.
3. Get alerted to unusual behaviour (anomalies) without being told a false cause.
4. Pick a disruption (road closure, event surge, fleet shortage) and see its predicted effect.
5. Compare candidate responses side by side under the same assumptions.
6. Read why MOSAIC recommends one option, with trade-offs and uncertainty.
7. Record a human decision (accept, reject, note). MOSAIC never executes it.

### 3.2 Secondary persona: Project evaluator / faculty reviewer
Needs to verify that results are honest: provenance labels visible, baselines reported, held-out evaluation, simulated gains described as simulated.

### 3.3 Later persona: Passenger (optional extension)
Journey alternatives, predicted delay and crowding. Out of MVP scope.

---

## 4. Product principles and invariants

These are **hard requirements**, enforced in code and tests.

**P1. Provenance everywhere.** Every row in every observation, prediction and result table has `source_type` in (`real`, `synthetic`, `simulated`) and a `source_id`. The UI renders a provenance tag next to every chart, KPI and table that shows such data. Real, synthetic and simulated data are never mixed in one metric without being split and labelled.

**P2. Null means unknown.** If occupancy or any other field was not observed, store `NULL`. Never silently fill it. Derived estimates are stored in separate columns/tables and labelled `estimated`.

**P3. Honest evaluation.** Chronological train/validation/test splits only. No random shuffling of time series. No leakage from overlapping windows or duplicate trips. Report results on real and synthetic/simulated data separately. Always report the baseline.

**P4. Recommendation, not control.** Every recommendation view shows "Recommendation only. No action is sent to real vehicles or signals." A human review step is recorded.

**P5. Anomaly is not cause.** An anomaly score means "behaviour is unusual versus expected." Copy must say "consistent with a disruption," never "an accident occurred."

**P6. Show uncertainty and assumptions.** Forecasts show intervals. Scenario results show a range across random seeds. Every recommendation lists its assumptions.

**P7. Reproducibility.** Simulations are seeded; same seed and inputs produce identical outputs. Datasets, feature sets and models are versioned. The dataset can be rebuilt from archived inputs.

**P8. Fairness check.** Recommendations include a simple equity indicator: whether low-service or underserved zones are made worse off compared with baseline.

---

## 5. Scope by phase

| Capability | MVP (must) | Later (could) |
|---|---|---|
| GTFS import + map | Yes | Multi-city adapters |
| GTFS-Realtime ingestion | If feed available | Streaming pipeline |
| Data provenance system | Yes | Data catalogue UI extensions |
| Demand forecast (baseline + XGBoost) | Yes | LSTM/TCN, spatio-temporal GNN |
| ETA/travel-time model | Yes if labels exist; otherwise simulation-derived and labelled | Segment-level graph models |
| Crowding estimate (passenger-flow accounting) | Yes | Learned occupancy model with real labels |
| Anomaly detection (rules + Isolation Forest) | Yes | Autoencoders |
| Digital twin (custom simulator) | Yes, 3 scenarios | SUMO co-simulation, 5+ scenarios |
| Optimizer (OR-Tools) | Yes | EV charging, energy, emissions |
| Recommendation panel | Yes | Grounded LLM copilot |
| Passenger view | No | Optional |
| Auth | No | Auth.js |

---

## 6. System architecture

```
┌──────────────────────────────┐
│  Browser: Next.js dashboard  │  (App Router, TypeScript)
└──────────────┬───────────────┘
               │ REST (JSON) + SSE (job progress)
┌──────────────▼───────────────────────────────────────────────┐
│  FastAPI backend (Python 3.12) — modular monolith             │
│  ├─ ingestion/   GTFS, GTFS-RT, OSM, weather, events          │
│  ├─ provenance/  source_type enforcement, validation          │
│  ├─ ml/          demand, eta, crowding, anomaly               │
│  ├─ simulation/  digital twin + scenario engine               │
│  ├─ optimization/ OR-Tools allocation + plan ranking          │
│  ├─ recommend/   assembles recommendation + explanation       │
│  ├─ jobs/        background job runner + progress events      │
│  └─ api/         routers, schemas (Pydantic)                  │
└──────────────┬───────────────────────────────────────────────┘
               │
┌──────────────▼───────────────────────────────────────────────┐
│  PostgreSQL + PostGIS · Parquet datasets · file/object store  │
│  (raw feeds, simulation outputs, model artifacts)             │
└──────────────────────────────────────────────────────────────┘
```

**Runtime flow:** new feed or simulation events → validate and normalise → update canonical network state → generate features → demand and ETA forecasts → crowding estimate → anomaly detection → digital-twin current state → run candidate scenarios → optimizer → recommendation with trade-offs → dashboard.

**Why Python for the backend and Next.js for the frontend:** the ML, optimization and geospatial ecosystem (XGBoost, OR-Tools, GeoPandas) is Python. Do not run ML in Node.

---

## 7. Technology stack (decided)

### 7.1 Frontend
| Concern | Choice |
|---|---|
| Framework | **Next.js (latest stable, App Router) + TypeScript (strict)** |
| Styling | Tailwind CSS + CSS variables for design tokens (Section 14) |
| Components | shadcn/ui primitives (Radix-based), restyled to the glass system |
| Maps | **MapLibre GL JS** via `react-map-gl`; **deck.gl** only if heatmaps/animated vehicles need it |
| Charts | Recharts (default); Apache ECharts if dense time series require it |
| Server state | TanStack Query |
| Client state | Zustand (selected network, scenario, map layers, time cursor) |
| Live updates | Server-Sent Events (SSE) for job progress and simulated vehicle ticks |
| Forms/validation | React Hook Form + Zod |
| API types | Generated from FastAPI OpenAPI with `openapi-typescript` |
| Fonts | `next/font`: **Instrument Serif** (display), **Inter** (UI) |
| Icons | lucide-react, plus custom sparkle SVG |
| Animation | CSS transitions first; Framer Motion only for connector-line draw and card stacks |
| Tests | Vitest + Testing Library; Playwright for the end-to-end demo path |

**Next.js rules:**
- Server Components fetch initial data from FastAPI using `API_INTERNAL_URL`.
- Anything with the map, live updates or interactive controls is a Client Component (`"use client"`).
- Browser calls go directly to `NEXT_PUBLIC_API_URL` (CORS enabled on FastAPI). This also avoids proxy buffering problems with SSE.
- No business logic in Route Handlers. They are only allowed for health checks or future auth.

### 7.2 Backend
| Concern | Choice |
|---|---|
| Language/runtime | Python 3.12 |
| API | FastAPI + Pydantic v2, Uvicorn |
| ORM/migrations | SQLAlchemy 2.x, GeoAlchemy2, Alembic |
| Data | Polars or Pandas; GeoPandas, Shapely; GTFS via `gtfs-kit` or `partridge` |
| ML | scikit-learn, XGBoost (LightGBM optional) |
| Optimization | Google OR-Tools (CP-SAT / MIP) |
| Simulation | **Custom discrete-time transit and passenger-flow simulator** (Section 11) behind a `Simulator` interface so SUMO can be added later |
| Jobs | In-process background worker with a `job` table in Postgres and SSE progress; upgrade to RQ/Redis only if runs become too slow |
| Experiment tracking | MLflow (optional) or versioned Parquet + JSON metrics under `artifacts/` |
| Tests | pytest, hypothesis (property tests), schemathesis optional |
| Lint/format | ruff, mypy; ESLint, Prettier on the frontend |

### 7.3 Data and infra
- PostgreSQL 16 + PostGIS for relational and geospatial data.
- Parquet for analytical and training datasets.
- Local disk (or MinIO) for raw feeds, simulation outputs, model artifacts.
- Docker Compose with three services: `web`, `api`, `db`.
- GitHub Actions: lint, type-check, unit tests on every PR.
- Hosting for demo: one VPS with Docker Compose is sufficient. Frontend may go to Vercel if the API is publicly reachable.

### 7.4 Simulator decision (recorded)
**Decision:** build a small custom passenger-flow and bus-movement simulator for the MVP, not SUMO.
**Reason:** a custom model on one network delivers three repeatable scenarios faster, is fully seedable, and does not require calibrated road-traffic demand. SUMO needs OSM conversion, demand calibration and more setup time.
**Escape hatch:** the `Simulator` interface (Section 11.1) lets SUMO be added later as a second implementation. Revisit if the team has spare time after Milestone 5.

---

## 8. Repository structure

```
mosaic/
├─ apps/
│  ├─ web/                      # Next.js app
│  │  ├─ app/
│  │  │  ├─ (shell)/layout.tsx  # global glass shell, nav, provenance legend
│  │  │  ├─ page.tsx            # Home / overview
│  │  │  ├─ network/[id]/page.tsx            # Map + layers
│  │  │  ├─ network/[id]/forecast/page.tsx   # Forecasts + anomalies
│  │  │  ├─ network/[id]/scenarios/page.tsx  # Scenario lab
│  │  │  ├─ scenarios/[id]/page.tsx          # Results + recommendation
│  │  │  ├─ pipeline/page.tsx               # Pipeline (folders + connectors)
│  │  │  ├─ models/page.tsx                 # Model registry + metrics
│  │  │  └─ data/page.tsx                   # Data sources + provenance
│  │  ├─ components/ (glass/, map/, charts/, scenario/, provenance/)
│  │  ├─ lib/ (api client, query keys, formatters)
│  │  ├─ stores/ (zustand)
│  │  └─ styles/ (tokens.css, globals.css)
│  └─ api/                      # FastAPI app
│     ├─ app/
│     │  ├─ api/ (routers, schemas)
│     │  ├─ core/ (config, db, logging)
│     │  ├─ ingestion/
│     │  ├─ ml/
│     │  ├─ simulation/
│     │  ├─ optimization/
│     │  ├─ recommend/
│     │  └─ jobs/
│     ├─ alembic/
│     └─ tests/
├─ packages/
│  └─ api-types/                # generated TS types from OpenAPI
├─ data/
│  ├─ raw/                      # archived feeds (gitignored), with manifest.json
│  ├─ processed/                # parquet (gitignored)
│  └─ seed/                     # synthetic demo network generator output
├─ artifacts/                   # models, metrics, model cards (gitignored)
├─ docs/ (DECISIONS.md, DATA_AUDIT.md, MODEL_CARDS/, EXPERIMENTS.md)
├─ docker-compose.yml
├─ .env.example
└─ README.md
```

---

## 9. Data strategy

### 9.1 Provenance labels
| Label | Meaning | Examples |
|---|---|---|
| `real` | Observed public or authorized data | GTFS schedule from an agency, GTFS-RT feed, OSM roads, observed weather |
| `synthetic` | Generated records imitating stated statistical patterns | Generated ridership with daily/weekly seasonality |
| `simulated` | Outcomes produced by the simulator | Delay, waiting time, load from a scenario run |

Preserve `source_id` (feed name/version, generator config hash, or scenario run id) and `license` where relevant.

### 9.2 Data sources
1. **GTFS Schedule** (routes, stops, trips, stop_times, calendar, shapes). Describes the plan, not actual vehicle positions or passenger counts.
2. **GTFS-Realtime** (vehicle positions, trip updates, alerts, sometimes occupancy). Availability varies and some feeds require authorization. If unavailable, MOSAIC uses clearly labelled simulated vehicle feeds.
3. **OpenStreetMap** for roads and mapped infrastructure. Respect attribution/licence (ODbL).
4. **Weather** joined by time and location (rainfall, temperature, wind, visibility). Use an open source or manual CSV; label source.
5. **Events** table (location, start/end, type, attendance estimate, source, confidence). Manually curated events stay separate from observed transport data.
6. **Passenger demand/ridership**: the hardest category. A schedule is not a passenger count. If real labels are unavailable, train and evaluate on clearly labelled synthetic or simulated demand, and limit claims about real-world predictive validity.

Do not make proprietary Google Maps traffic data a dependency.

### 9.3 City selection and the demo network
Candidate cities: Delhi (Open Transit Data portal documents static DTC GTFS; real-time access is described for authorized users), Bengaluru, Mumbai. **City choice is not final.** Verify current availability, licensing, feed quality and authorization before committing.

To avoid blocking development on the audit, the repo MUST ship a **synthetic demo network generator** (`apps/api/app/ingestion/demo_network.py`):
- Generates a bounded network of about 6 routes, about 60 stops, about 24 buses, with a grid-and-corridor topology around a configurable centre (`DEMO_CENTER_LAT/LON`, default near Delhi to match the candidate city).
- Every generated row is `synthetic` with `source_id = "demo_network_v1:<config_hash>"`.
- The UI shows a persistent "Demo network (synthetic)" provenance tag whenever it is loaded.

When a real GTFS zip is imported, the same pipeline runs; rows become `real` for schedule data. Ridership remains `synthetic` unless real labels are obtained.

### 9.4 City data audit checklist (`docs/DATA_AUDIT.md`)
For each candidate: static GTFS and licence; GTFS-RT access; historical depth; ridership labels; vehicle-position history; traffic/incident data; weather join feasibility; OSM coverage; freshness; missing values; known inaccuracies; redistribution rights. Record the decision and date.

### 9.5 Synthetic demand generator
`apps/api/app/ingestion/synthetic_demand.py` generates stop-level boardings per 15-minute bin:
- Base rate per stop (by zone type: residential, commercial, interchange).
- Time-of-day profile (morning and evening peaks), weekday/weekend factor.
- Weather multiplier (rain reduces walking trips, raises bus demand slightly; configurable).
- Event multiplier near event stops during event windows.
- Poisson noise.
- Stored with `source_type = 'synthetic'`, generator config hash in `source_id`.

At least **8 weeks** of history for training, plus held-out later weeks for testing.

### 9.6 Validation (every ingest)
Check schema, IDs, coordinate bounds, timestamp ordering/time zones (store UTC, display `Asia/Kolkata`), duplicates, missing values. Write a validation report to `data/raw/<feed>/validation.json` and surface warnings in the UI.

---

## 10. Canonical data model

All tables include `source_type source_type NOT NULL` and `source_id text NOT NULL` where they hold observations, predictions or results.

```sql
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE TYPE source_type AS ENUM ('real','synthetic','simulated');

CREATE TABLE network (
  id uuid PRIMARY KEY, name text NOT NULL, description text,
  center geography(Point,4326), source_type source_type NOT NULL,
  source_id text NOT NULL, license text, created_at timestamptz DEFAULT now()
);

CREATE TABLE route (
  id uuid PRIMARY KEY, network_id uuid REFERENCES network(id),
  external_id text, short_name text, long_name text, color text,
  shape geography(LineString,4326), source_type source_type NOT NULL, source_id text NOT NULL
);

CREATE TABLE stop (
  id uuid PRIMARY KEY, network_id uuid REFERENCES network(id),
  external_id text, name text, location geography(Point,4326) NOT NULL,
  zone text, is_interchange boolean DEFAULT false,
  source_type source_type NOT NULL, source_id text NOT NULL
);

CREATE TABLE route_stop (
  route_id uuid REFERENCES route(id), stop_id uuid REFERENCES stop(id),
  direction smallint NOT NULL, seq int NOT NULL, PRIMARY KEY (route_id, direction, seq)
);

CREATE TABLE road_segment (
  id uuid PRIMARY KEY, network_id uuid REFERENCES network(id),
  from_stop_id uuid REFERENCES stop(id), to_stop_id uuid REFERENCES stop(id),
  length_m real NOT NULL, free_flow_kmh real NOT NULL,
  geometry geography(LineString,4326), source_type source_type NOT NULL, source_id text NOT NULL
);

CREATE TABLE trip (
  id uuid PRIMARY KEY, route_id uuid REFERENCES route(id),
  external_id text, direction smallint, service_id text, start_time time
);

CREATE TABLE scheduled_stop_time (
  trip_id uuid REFERENCES trip(id), stop_id uuid REFERENCES stop(id),
  seq int NOT NULL, arrival_time interval, departure_time interval,
  PRIMARY KEY (trip_id, seq)
);

CREATE TABLE vehicle (
  id uuid PRIMARY KEY, network_id uuid REFERENCES network(id),
  external_id text, capacity int NOT NULL, home_route_id uuid REFERENCES route(id),
  vehicle_type text DEFAULT 'bus'
);

CREATE TABLE vehicle_observation (
  ts timestamptz NOT NULL, vehicle_id uuid REFERENCES vehicle(id),
  route_id uuid, trip_id uuid, location geography(Point,4326),
  speed_kmh real, delay_seconds int, occupancy real NULL,  -- NULL = not observed
  source_type source_type NOT NULL, source_id text NOT NULL
);

CREATE TABLE passenger_count (
  ts_bin timestamptz NOT NULL, stop_id uuid REFERENCES stop(id), route_id uuid,
  boardings int, alightings int,
  source_type source_type NOT NULL, source_id text NOT NULL
);

CREATE TABLE weather_observation (
  ts timestamptz NOT NULL, network_id uuid, rainfall_mm real, temp_c real,
  wind_kmh real, visibility_km real, source_type source_type NOT NULL, source_id text NOT NULL
);

CREATE TABLE event (
  id uuid PRIMARY KEY, network_id uuid, name text, type text,
  location geography(Point,4326), starts_at timestamptz, ends_at timestamptz,
  attendance_estimate int, confidence text, source_id text NOT NULL
);

CREATE TABLE model_version (
  id uuid PRIMARY KEY, name text, kind text,  -- demand|eta|crowding|anomaly
  algorithm text, trained_on_source_types text[], dataset_version text,
  metrics jsonb, baseline_metrics jsonb, artifact_path text, created_at timestamptz DEFAULT now()
);

CREATE TABLE prediction (
  id uuid PRIMARY KEY, model_version_id uuid REFERENCES model_version(id),
  kind text, target_id uuid, target_type text,       -- stop|route|segment|vehicle
  made_at timestamptz, horizon_min int, valid_for timestamptz,
  value real, lower real, upper real, label text,    -- label: forecast|estimated|anomaly_score
  source_type source_type NOT NULL, source_id text NOT NULL
);

CREATE TABLE scenario (
  id uuid PRIMARY KEY, network_id uuid REFERENCES network(id),
  name text, template text,  -- road_closure|demand_surge|fleet_shortage|heavy_rain
  params jsonb NOT NULL, seed_base int NOT NULL, n_seeds int DEFAULT 20,
  created_at timestamptz DEFAULT now()
);

CREATE TABLE scenario_run (
  id uuid PRIMARY KEY, scenario_id uuid REFERENCES scenario(id),
  strategy text,           -- static|reactive|forecast_opt|forecast_opt_twin
  plan jsonb, seed int, metrics jsonb NOT NULL,
  source_type source_type NOT NULL DEFAULT 'simulated', source_id text NOT NULL
);

CREATE TABLE recommendation (
  id uuid PRIMARY KEY, scenario_id uuid REFERENCES scenario(id),
  chosen_strategy text, plan jsonb, summary jsonb,   -- issue, signals, action, tradeoffs, assumptions, uncertainty
  equity jsonb, created_at timestamptz DEFAULT now(),
  review_status text DEFAULT 'pending', review_note text, reviewed_at timestamptz
);

CREATE TABLE job (
  id uuid PRIMARY KEY, kind text, status text,  -- queued|running|succeeded|failed
  progress real DEFAULT 0, message text, result_ref jsonb,
  created_at timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now()
);
```

Index `vehicle_observation(ts, vehicle_id)`, `passenger_count(ts_bin, stop_id)`, and GiST indexes on geography columns. Add a CHECK/constraint test that no table with `source_type` contains NULLs.

**Shared TypeScript types** (generated, but this is the contract):

```ts
export type SourceType = "real" | "synthetic" | "simulated";

export interface Provenance {
  source_type: SourceType;
  source_id: string;
  generated_at: string;       // ISO 8601
  model_version?: string;
  license?: string;
}

export interface Forecast {
  target_id: string;
  target_type: "stop" | "route";
  horizon_min: 15 | 30 | 60;
  valid_for: string;
  value: number;
  lower: number;
  upper: number;
  label: "forecast" | "estimated";
  provenance: Provenance;
}
```

Every API response that carries numeric data includes a `provenance` object (or a list of them).

---

## 11. Backend modules

### 11.1 Simulator (digital twin)
**Interface:**

```python
class Simulator(Protocol):
    def run(self, network: NetworkState, scenario: ScenarioSpec,
            plan: ServicePlan, seed: int) -> RunResult: ...
```

**Custom simulator design (`simulation/engine.py`):**
- **Time step:** 1 simulated minute, default horizon 6 hours (configurable), starting from a chosen clock time.
- **Entities:** routes (ordered stops), buses (capacity, route, position, load, state), stops (waiting passenger queues), road segments (length, speed multiplier, blocked flag).
- **Passenger arrivals:** Poisson per stop per minute from the demand profile (synthetic by default), multiplied by scenario demand factors.
- **Bus movement:** travel time per segment = length / (free-flow speed × speed multiplier) plus dwell time (base + per-passenger boarding time). Blocked segments cause a reroute penalty or hold, depending on scenario parameters.
- **Boarding/alighting:** passengers board in arrival order up to remaining capacity; the rest stay and accumulate wait. Alighting uses a destination-share matrix per route (simple, documented).
- **Dispatch:** terminal departures follow the active `ServicePlan` (headway per route per time block, number of buses assigned).
- **Outputs per run:** per-stop wait distribution, per-route delay, load factor over time, capacity violations (load > capacity), bus utilisation, vehicle-km (for cost), recovery time after the disruption ends.
- **Determinism:** all randomness from `numpy.random.Generator(seed)`. Same inputs and seed produce identical outputs (tested).

**Scenario templates (MVP requires first three):**
| Template | Parameters | Effect |
|---|---|---|
| `road_closure` | segment ids, start, duration, reroute penalty (min) | Blocks segments; routes using them take penalty or short-turn |
| `demand_surge` | stop ids (event venue), start, duration, multiplier, ramp shape | Multiplies arrivals at stops; post-event outflow spike |
| `fleet_shortage` | number of buses unavailable, start, duration | Removes buses from service |
| `heavy_rain` (optional) | speed multiplier, demand multiplier, window | Slows segments, shifts demand |
| `station_closure` (optional) | stop ids, window | Removes stops from service |

Each run executes `n_seeds` times (default 20). Report mean and 5th–95th percentile band for each metric.

### 11.2 ML modules (`ml/`)
Each module exposes `train()`, `evaluate()`, `predict()`, writes a **model card** to `docs/MODEL_CARDS/<name>.md` (data used, provenance mix, metrics, limitations), and registers a `model_version` row.

**Split rule (all modules):** train on earliest weeks, validate on later weeks, test on the latest held-out weeks. Never shuffle across time. Drop overlapping windows that straddle split boundaries.

**Model 1: Demand forecasting.** Target: boardings per stop (and aggregated per route) per 15-minute bin at horizons 15/30/60 min.
- Baselines: seasonal-naive (same time last week), historical average by (stop, weekday, time-bin).
- Main model: XGBoost with features: lags (1, 2, 4, 96, 672 bins), rolling means, hour, day of week, holiday flag, rainfall, event flag/distance, route/zone category.
- Uncertainty: empirical residual quantiles (5th/95th) from the validation set give `lower`/`upper`.
- Metrics: MAE, RMSE (MAPE only with zero-safe handling). Report vs baselines.

**Model 2: ETA / travel time.** Target: segment travel time or arrival delay.
- Baseline: historical mean by (segment, hour). Main: XGBoost regression with distance remaining, prior delay, recent speed, time features, weather.
- If targets come from the simulator, store and display them as `simulated`.

**Model 3: Crowding estimate.** Without observed occupancy, implement **deterministic passenger-flow accounting**: load at stop *k* = load at *k−1* + forecast boardings − alightings, divided by vehicle capacity, adjusted by headway/frequency. Output is labelled **"estimated crowding"**. Capacity-pressure flag when estimated load factor exceeds a threshold (default 0.85). If real occupancy labels ever exist, add a supervised model and compare.

**Model 4: Anomaly detection.**
- Rules: stopped vehicle (speed ≈ 0 for N minutes away from a stop), headway gap > K× scheduled, delay beyond threshold, stale telemetry, demand spike > z-score threshold.
- ML: Isolation Forest on features (speed, delay, headway deviation, demand z-score).
- Evaluate on simulation runs with injected disruptions (known ground truth): precision, recall, F1, false alarms per day, detection delay.
- Copy rule: output is "anomaly score" and "consistent with disruption", never a stated cause.

### 11.3 Optimization (`optimization/`)
**Two-stage approach:**
1. **Analytic optimizer (OR-Tools CP-SAT/MIP):** for each time block and route choose integer buses assigned `b[r,t]` (and derived headway `h[r,t] = cycle_time / b[r,t]`) to minimise a weighted objective:
   `w1·expected_wait + w2·overcrowding_penalty + w3·delay_penalty + w4·operating_cost`
   using forecast demand as input and a simple wait approximation (`headway/2` per boarding passenger).
   **Constraints:** total fleet available (reduced by fleet-shortage scenarios), min/max headway per route, minimum service on every route (equity floor), turnaround time, budget cap, optional driver-shift limit.
2. **Twin validation:** take the top-K (default 5) feasible plans plus the static baseline plus a reactive heuristic, run each in the simulator across all seeds, rank by the simulated objective.

**Strategies compared (experiment runner):**
| Strategy key | Description |
|---|---|
| `static` | Fixed timetable, no response |
| `reactive` | Rule: move spare buses to the route with the highest *current* load; no forecast |
| `forecast_opt` | Optimizer using forecast demand, applied directly |
| `forecast_opt_twin` | Optimizer top-K validated and selected through the digital twin |

**Sensitivity analysis:** re-run `forecast_opt_twin` with synthetic forecast error injected (0%, 10%, 20%, 40% multiplicative noise) to measure how recommendation quality degrades.

**Feasibility:** a post-check function `validate_plan(plan, constraints)` must pass before any plan is shown. Infeasible plans are never displayed as recommendations.

### 11.4 Recommendation assembly (`recommend/`)
Builds the structured recommendation object:

```json
{
  "issue": {"summary": "...", "affected_routes": [], "supporting_signals": []},
  "action": {"plan": {}, "human_readable": "..."},
  "expected_effect": {"metric": "mean_wait_min", "baseline": 0, "recommended": 0, "band": [0, 0], "provenance": {}},
  "tradeoffs": [{"metric": "operating_cost", "delta": 0}],
  "assumptions": ["..."],
  "uncertainty": "range across 20 seeds; forecast error sensitivity shown",
  "equity": {"zones_worse_off": []},
  "disclaimer": "Recommendation only. Simulated improvement, not a proven real-world result."
}
```

Plain-language explanation text is **template-generated from these fields**. An optional LLM copilot (later phase) may rephrase the explanation but MUST NOT produce numbers; it receives only the structured object.

### 11.5 Jobs
Long operations (ingestion, training, scenario batch runs, optimization) run as jobs: `POST` returns `{job_id}`; progress comes through `GET /jobs/{id}` and SSE `GET /jobs/{id}/events`. A job's `status` moves `queued → running → succeeded|failed`.

---

## 12. API specification

Base path `/api/v1`. JSON. Errors use `{ "error": { "code", "message", "details" } }`. OpenAPI served at `/openapi.json`; the frontend generates types from it.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness and DB check |
| GET | `/networks` | List networks with provenance and counts |
| GET | `/networks/{id}` | Network metadata |
| GET | `/networks/{id}/geojson` | Routes (lines), stops (points), segments, with properties and provenance |
| POST | `/networks/import-gtfs` | Upload GTFS zip → returns `job_id` |
| POST | `/networks/demo` | Generate the synthetic demo network → `job_id` |
| GET | `/networks/{id}/state?at=ISO` | Current (or simulated) network state: vehicle positions, loads, delays |
| GET | `/data-sources` | Data layers with `last_updated`, freshness status, `source_type`, row counts, warnings |
| GET | `/networks/{id}/forecasts?kind=demand&horizon=30&at=ISO` | Forecasts with intervals |
| GET | `/networks/{id}/crowding?at=ISO&horizon=30` | Estimated crowding per route/stop |
| GET | `/networks/{id}/anomalies?from=&to=` | Anomaly list with score, rule/model, consistent-with text |
| GET | `/scenarios/templates` | Templates and parameter schemas |
| POST | `/scenarios` | Create scenario `{network_id, template, params, n_seeds}` |
| GET | `/networks/{id}/scenarios` | List scenarios |
| POST | `/scenarios/{id}/run` | Run baseline and impact simulation → `job_id` |
| POST | `/scenarios/{id}/optimize` | Generate and validate candidate plans → `job_id` |
| GET | `/scenarios/{id}/results` | Per-strategy metrics (mean, p5, p95) with provenance |
| GET | `/scenarios/{id}/recommendation` | Structured recommendation |
| POST | `/recommendations/{id}/review` | `{status: accepted|rejected, note}` (records a human decision only) |
| GET | `/models` | Model registry, metrics vs baselines, provenance mix |
| GET | `/experiments/summary` | Strategy comparison and sensitivity results |
| GET | `/jobs/{id}` | Job state |
| GET | `/jobs/{id}/events` | SSE stream of progress |

**Contract rules:** every numeric payload includes provenance; every forecast includes `lower`/`upper`; every scenario result includes `n_seeds`, `p5`, `p95`.

---

## 13. Frontend requirements

### 13.1 Global shell
- Full-viewport gradient background (Section 14) with a large frosted main panel, rounded 32 px, holding the app. A slim left rail of icon pills for navigation (Home, Map, Forecast, Scenarios, Pipeline, Models, Data).
- Top bar inside the panel: network switcher, current time cursor (live vs scenario time), and a **provenance legend** (Real / Synthetic / Simulated tags).
- Global banner when a demo network or any synthetic/simulated source is active: "Showing synthetic demo data."
- Footer note on recommendation screens: "Recommendation only. No actions are sent to real vehicles or signals."

### 13.2 Screens

**S1. Home / Overview (`/`)**
- Greeting in display serif ("Good evening, Asha") with a quiet subtitle showing network and data freshness.
- Left column: **Recent scenarios** (compact list with route/scenario names and last-run time) and a **Data inbox** of alerts (anomalies, stale feeds) as expandable pills.
- Right: 2×2 grid of **pocket cards** (stacked-paper look): Networks, Active scenario, Latest forecast summary, Latest recommendation. Each card has a count badge and "edited/run N ago".
- States: empty (no network yet → button "Generate demo network" and "Import GTFS"), loading skeletons, error.

**S2. Network map (`/network/[id]`)**
- Full-bleed MapLibre map (muted ice-blue basemap; **not blurred**). Routes in cobalt; stops as small white dots with navy ring; selected route emphasised; disruptions highlighted in butter yellow with a soft glow.
- Floating glass panels: **Layers** (pill accordion; each pill = a data layer with freshness subtitle and provenance tag; toggle by "+"/Open), **Time cursor** (past/now/+15/+30/+60 min), **Selection card** (stop/route details).
- Optional animated vehicle dots driven by SSE; throttle to 1 update/second.

**S3. Forecast and anomalies (`/network/[id]/forecast`)**
- Horizon selector (15/30/60). Chart: forecast vs baseline vs actual (where actual exists) with shaded interval. Table of top-N stops/routes by predicted demand and by estimated crowding pressure.
- Anomaly feed: cards with score, rule/model, time, and the phrase "consistent with a disruption."
- Every chart has a provenance tag and a model-version chip.

**S4. Scenario lab (`/network/[id]/scenarios`)**
- Template picker as **capsule pills** (Road closure, Demand surge, Fleet shortage, Heavy rain). Selecting one expands a parameter form (map picker for segments/stops, sliders for duration/multipliers, seed count).
- "Run simulation" button → job progress inside the pill (sparkle loader + percent).
- List of past scenarios as pocket cards.

**S5. Scenario results and recommendation (`/scenarios/[id]`)**
- Top: scenario summary and baseline impact (KPIs: mean wait, p95 wait, avg delay, capacity violations, cost) with Simulated tags and ranges.
- Middle: **strategy comparison**, side-by-side columns for Static / Reactive / Forecast+Optimizer / Forecast+Optimizer+Twin with metric bars and uncertainty whiskers.
- Hero: **Recommendation card** (larger glass card, faint butter tint, sparkle badge) with sections Issue, Supporting signals, Action, Expected effect, Trade-offs, Assumptions, Uncertainty, Equity check, and the disclaimer. Buttons: "Accept (record)", "Reject", "Add note". These only record a review.
- A sensitivity mini-chart: benefit vs forecast error level.

**S6. Pipeline (`/pipeline`)**
- Folder-and-connector view: folders **Data**, **Models**, **Scenarios** with rows (files/models/runs) ending in round nodes; thin curved connector lines draw from inputs to forecasts to optimizer. Click a node to open its detail drawer (source, provenance, last updated, version).

**S7. Models (`/models`)**
- Table of model versions with algorithm, trained-on provenance mix, baseline vs model metrics, date; link to the model card. Highlight if the advanced model does **not** beat the baseline (this must be stated honestly).

**S8. Data and provenance (`/data`)**
- Data layers list with freshness, row counts, validation warnings, licence and attribution text (OSM, GTFS agency).

### 13.3 Core components
| Component | Responsibility |
|---|---|
| `GlassPanel` | Frosted container (variants: panel, card, pill, drawer) |
| `PocketCard` | Stacked-sheet card with count badge and timestamp |
| `PillRow` | Capsule row with icon, title, subtitle, action; supports active state |
| `FolderCard` + `ConnectorLayer` | Tabbed folder with rows and SVG curved connectors |
| `ProvenanceTag` | Real / Synthetic / Simulated pill (required on all data displays) |
| `FreshnessBadge` | Fresh / Stale / Unknown with timestamp |
| `MetricTile` | Big serif number, label, delta, range, provenance |
| `ForecastChart` | Line + interval + baseline overlay |
| `StrategyCompare` | Side-by-side strategy metrics with whiskers |
| `RecommendationCard` | Structured recommendation display |
| `SparkleStar` | Brand motif SVG; also loader and empty-state icon |
| `NetworkMap` | MapLibre wrapper with layers and selection |
| `JobProgress` | SSE-driven progress UI |
| `Disclaimer` | Standard "recommendation only" and "simulated" notices |

### 13.4 Data fetching and state
- TanStack Query keys: `["network", id]`, `["forecasts", id, kind, horizon, at]`, `["scenario", id]`, `["job", id]`.
- Poll stale data every 30 s; SSE for jobs and vehicle ticks.
- Zustand store: `selectedNetworkId`, `timeCursor`, `activeLayers`, `selectedEntity`, `activeScenarioId`.
- Every request has loading, empty and error states; error states offer retry and never show raw stack traces.

### 13.5 Accessibility and responsiveness
- Target WCAG AA contrast for text (see 14.7). Full keyboard navigation, visible focus ring (butter-yellow glow plus navy outline), ARIA labels on map controls and tags. Respect `prefers-reduced-motion`.
- Desktop-first (1280 px+). Tablet layouts collapse the left rail to icons. Mobile shows a read-only overview (not a priority).

---

## 14. Visual design direction: "Ice & Butter" frosted glass

### 14.1 Feel
Calm, airy and tactile, like looking at a transit network through frosted glass on a cold morning. Nothing is flat or boxed in. Surfaces are translucent, softly blurred layers floating over a gradient with out-of-focus colour blobs behind them. The interface feels like a physical object rather than a spreadsheet, which makes a dense, connected network feel understandable.

### 14.2 Reference patterns
1. **Card dashboard:** large frosted panel on a soft gradient, quiet greeting top-left, compact lists on the left, a grid of stacked "paper in a pocket" cards on the right, each with a small count badge and "edited" timestamp.
2. **Folders with connectors:** tabbed folder shapes holding rows with small file-type icons; each row ends in a round node with a thin curved line leading to the next thing (the visual language for "this feeds into that").
3. **Capsule list:** fully rounded rows with icon, title and quiet subtitle. The active row is tinted and shows an "Open" button; inactive rows are clear glass with a "+".
4. **Palette board:** tall arch-topped swatches, a four-point sparkle star as the signature motif, and an editorial serif for display text.

### 14.3 Colour palette (official hex values)
| Token | Name | Hex |
|---|---|---|
| `--navy` | Deep navy | `#2F4860` |
| `--white` | Clean white | `#FFFFFF` |
| `--cobalt` | Soft cobalt | `#7DA7D9` |
| `--butter` | Butter yellow | `#FFF7CC` |
| `--ice` | Ice blue | `#DCEEFF` |

> The source palette image printed the hex labels shifted by one swatch. The values above match the actual swatch colours. Do not use the printed order.

**Derived tokens (allowed, computed from the palette, verify contrast with a checker):**
| Token | Hex | Use |
|---|---|---|
| `--navy-deep` | `#223548` | Dark gradient start, pressed states |
| `--cobalt-strong` | `#4A7BB8` | Chart lines and icons on light surfaces (about 4.3:1 on white) |
| `--butter-edge` | `#E8D98A` | 1 px edge/glow for butter fills |
| `--ice-soft` | `#EEF6FF` | Lightest row fills |

**Roles:**
- **Background:** vertical gradient `navy → cobalt → ice` with 2–3 large blurred cobalt/white blobs.
- **Glass:** white tint over the gradient.
- **Primary text:** navy on light glass; white on navy zones.
- **Accent/active:** butter yellow, used sparingly and always for "look here" (recommended plan, selected scenario, primary button, disruption highlight).
- **Secondary:** cobalt for decorative lines, borders and inactive icons; `cobalt-strong` for data-bearing strokes.
- **Fills:** ice blue for inputs, chart backgrounds and subtle row fills.

### 14.4 Design tokens (copy into `styles/tokens.css`)

```css
:root {
  /* palette */
  --navy: #2F4860;
  --navy-deep: #223548;
  --white: #FFFFFF;
  --cobalt: #7DA7D9;
  --cobalt-strong: #4A7BB8;
  --butter: #FFF7CC;
  --butter-edge: #E8D98A;
  --ice: #DCEEFF;
  --ice-soft: #EEF6FF;

  /* glass */
  --glass-bg: rgba(255, 255, 255, 0.28);
  --glass-bg-strong: rgba(255, 255, 255, 0.78);   /* tables, charts, dense data */
  --glass-border: rgba(255, 255, 255, 0.55);
  --glass-highlight: inset 0 1px 0 rgba(255, 255, 255, 0.65);
  --glass-blur: 24px;
  --glass-shadow: 0 20px 60px rgba(47, 72, 96, 0.18);

  /* radii */
  --r-pill: 9999px;
  --r-card: 28px;
  --r-panel: 32px;
  --r-input: 16px;

  /* spacing scale (px): 4 8 12 16 24 32 48 64 */
  /* motion */
  --ease: cubic-bezier(0.22, 1, 0.36, 1);
  --dur-fast: 180ms;
  --dur-base: 300ms;
  --dur-slow: 500ms;

  /* type */
  --font-display: "Instrument Serif", Georgia, serif;
  --font-ui: "Inter", system-ui, sans-serif;
}

body {
  background:
    radial-gradient(60% 50% at 20% 15%, rgba(125,167,217,.55), transparent 70%),
    radial-gradient(50% 45% at 85% 80%, rgba(255,247,204,.45), transparent 70%),
    linear-gradient(180deg, #2F4860 0%, #7DA7D9 55%, #DCEEFF 100%);
  background-attachment: fixed;
  color: var(--navy);
  font-family: var(--font-ui);
}

.glass {
  background: var(--glass-bg);
  backdrop-filter: blur(var(--glass-blur)) saturate(140%);
  -webkit-backdrop-filter: blur(var(--glass-blur)) saturate(140%);
  border: 1px solid var(--glass-border);
  box-shadow: var(--glass-shadow), var(--glass-highlight);
  border-radius: var(--r-card);
}
.glass-dense { background: var(--glass-bg-strong); }
.accent-fill  { background: var(--butter); border: 1px solid var(--butter-edge); color: var(--navy); }

@media (prefers-reduced-motion: reduce) {
  * { transition: none !important; animation: none !important; }
}
```

Map these tokens into the Tailwind theme (colours `navy`, `cobalt`, `butter`, `ice`; radii; font families) so utilities such as `bg-butter`, `text-navy`, `rounded-pill` are available.

### 14.5 Shape, surface and depth rules
- Very large radii: cards 24–32 px, pills fully rounded, inputs 16 px.
- Glass: white at about 20–35% over a heavy blur, 1 px lighter edge, faint inner top highlight.
- Depth: soft, wide, low-opacity navy shadows. No hard borders, no black drop shadows.
- Generous spacing; let panels breathe.
- **Dense data (tables, charts, forms) uses `glass-dense` (70–85% white)** for legibility. Full-glass effect is for navigation, cards and panels.
- **The map is never blurred.** Floating controls over it are small glass panels.
- Limit stacked `backdrop-filter` layers to two to protect performance.

### 14.6 Typography
- **Display/headings:** Instrument Serif (fallback Fraunces/Newsreader). Used for greetings, page titles and large KPI numbers.
- **UI:** Inter (or Geist). Labels, tables, body.
- **Numbers:** `font-variant-numeric: tabular-nums` for all data.
- Scale (px): 12 / 14 / 16 / 20 / 28 / 40 / 56. Body 14–16, line-height 1.5.

### 14.7 Accessibility and contrast rules
- Body text is **navy at full strength** on light glass (navy on white ≈ 9.5:1; navy on ice ≈ 8:1). Do not copy the pale low-contrast subtitles from the reference images. Subtitles use navy at no less than 70% opacity.
- **Butter yellow is never a text colour on light backgrounds.** It is a fill or glow behind navy text.
- **Soft cobalt (`#7DA7D9`) is decorative only** (about 2.5:1 on white). Use `cobalt-strong` for data strokes and icons that carry meaning.
- Never rely on colour alone: provenance tags also carry text labels, and charts use distinct dash/marker styles.

### 14.8 Provenance tag styles (required)
| Tag | Style |
|---|---|
| **Real** | Solid navy fill, white text |
| **Synthetic** | Cobalt-strong outline, navy text, transparent fill |
| **Simulated** | Butter fill, butter-edge border, navy text |

Small pills (height about 22 px, 12 px type), placed top-right of charts and beside KPIs.

### 14.9 Sparkle motif
A four-point star used sparingly as: logo mark, "Recommended" badge, loading indicator, empty-state icon. Use this SVG:

```svg
<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
  <path d="M12 0C12.8 7 17 11.2 24 12C17 12.8 12.8 17 12 24C11.2 17 7 12.8 0 12C7 11.2 11.2 7 12 0Z" fill="currentColor"/>
</svg>
```

### 14.10 Motion
- Cards lift 2–4 px with a slightly stronger shadow on hover (`--dur-base`, `--ease`).
- Pill rows expand/collapse with height and opacity transitions.
- Connector lines draw via animated `stroke-dashoffset` (`--dur-slow`).
- Sparkle loader: slow rotate and scale pulse.
- Page transitions: gentle fade and 8 px rise. Nothing bounces, nothing is fast.
- All motion disabled under `prefers-reduced-motion`.

### 14.11 Map styling
Muted ice-blue basemap with low-contrast labels; routes cobalt-strong 3 px with white casing; stops white with navy ring; selected route navy 5 px; disruptions butter fill with butter-edge glow; heat layers in the cobalt-to-butter ramp. Use a free vector-tile source such as OpenFreeMap or self-hosted PMTiles (Protomaps), verify its licence and show attribution in the UI. Do not use proprietary tile services as a dependency.

---

## 15. Demo story (the acceptance narrative)

The demo must show the decision loop, not just charts. Scripted flow on the demo network (or the chosen real network):

1. Load the network; show provenance tags and data freshness.
2. Show baseline state and 30-minute forecasts with intervals.
3. Create a **demand surge** scenario at an event-venue stop (or a road closure).
4. Run the scenario; show forecast and simulated effects on demand, delay and crowding.
5. Generate candidate interventions via the optimizer.
6. Simulate each under identical assumptions and seeds.
7. Compare mean and p95 waiting time, delay, capacity violations, cost, equity.
8. Show the recommended plan with the Recommendation card.
9. Show explanation, assumptions, uncertainty and the sensitivity-to-forecast-error chart.
10. Record a human review (accept/reject). Confirm all numbers carry **Simulated/Synthetic/Real** labels.

A Playwright test replays steps 1–10 and asserts that provenance tags are present on every KPI.

---

## 16. Evaluation plan

### 16.1 Metrics
| Area | Metrics |
|---|---|
| Demand/ETA forecasting | MAE, RMSE (MAPE only with zero-safe handling); compared to seasonal-naive and historical-average baselines on held-out dates |
| Crowding | MAE/RMSE on valid labels if any; precision/recall of capacity-exceedance flags against simulated ground truth |
| Anomaly detection | Precision, recall, F1, false alarms per day, detection delay on injected disruptions |
| Optimization | Mean and p95 waiting time, passenger delay, capacity violations, vehicle utilisation, operating cost, recovery time |
| Equity | Number/share of zones whose p95 wait gets worse than baseline |

### 16.2 Experiments
1. **Forecast quality:** model vs baselines on the held-out period; by route, time of day, weather.
2. **Strategy comparison:** `static` vs `reactive` vs `forecast_opt` vs `forecast_opt_twin` across all three scenario templates, identical seeds and assumptions.
3. **Sensitivity:** forecast noise 0/10/20/40%.
4. **Disruption ranking:** which scenario hurts most.
5. **Report separately** results on real data and on synthetic/simulated data. If everything is synthetic, state that the pipeline is validated, not real-world predictive accuracy.

Results are written to `docs/EXPERIMENTS.md` by a script (`make experiments`) so they are reproducible.

### 16.3 Success criteria for the MVP
Given a defined network and disruption, MOSAIC forecasts the expected state, compares feasible interventions in simulation, and recommends the option that performs best under stated metrics and constraints, with every output labelled by provenance.

---

## 17. Non-functional requirements

| Area | Requirement |
|---|---|
| Performance | Read endpoints p95 < 500 ms on the demo network; map renders 60 fps with up to 2,000 stops; a 20-seed scenario batch completes in under 90 s on a laptop (target; optimise simulator with NumPy vectorisation if needed); first load LCP < 2.5 s |
| Reliability | Jobs are idempotent and resumable; failures surface a readable message |
| Reproducibility | Seeded simulation; pinned dependencies (`uv`/`pip-tools`, `pnpm-lock`); data and model versioning |
| Security | No secrets in the repo; `.env` only; CORS allow-list; input validation via Pydantic/Zod; uploaded GTFS size limit and zip-bomb guard; no PII ingested |
| Privacy | Aggregated ridership only; no personal travel histories |
| Compliance | Follow data licences (GTFS agency terms, OSM ODbL attribution); display attribution |
| Observability | Structured JSON logs; request IDs; job event log |
| Accessibility | WCAG AA target (Section 14.7) |
| Maintainability | Type hints everywhere in Python, strict TypeScript, ruff/mypy/eslint clean |

---

## 18. Testing strategy

- **Backend unit tests (pytest):** GTFS parsing and validation; provenance constraint (no NULL `source_type`); simulator determinism (same seed gives identical result) and conservation (passengers boarded ≤ arrived; load ≤ capacity unless flagged); optimizer feasibility (property-based tests with hypothesis: fleet, headway and budget constraints always satisfied); time-split leakage test (no training row after the validation start).
- **ML tests:** model beats or is reported against baseline; metrics computed only on the held-out set; model card generated.
- **API tests:** OpenAPI contract tests; every numeric endpoint includes `provenance`.
- **Frontend tests:** Vitest for formatters and components (`ProvenanceTag` renders correct style per type); Playwright for the demo path (Section 15).
- **Visual checks:** manual review against Section 14; contrast verified for text/background pairs.
- **CI:** all of the above on every PR.

---

## 19. Environment and deployment

`.env.example`:

```
# api
DATABASE_URL=postgresql+psycopg://mosaic:mosaic@db:5432/mosaic
CORS_ORIGINS=http://localhost:3000
ARTIFACTS_DIR=./artifacts
DEMO_CENTER_LAT=28.6139
DEMO_CENTER_LON=77.2090
DEFAULT_N_SEEDS=20
# web
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
API_INTERNAL_URL=http://api:8000/api/v1
NEXT_PUBLIC_MAP_STYLE_URL=   # vector tile style URL (OpenFreeMap or PMTiles)
```

`docker-compose.yml` services: `db` (PostGIS image), `api` (Uvicorn, hot reload in dev), `web` (Next.js dev server). `make` targets: `up`, `migrate`, `seed-demo`, `train`, `experiments`, `test`, `lint`, `gen-types`.

---

## 20. Team workstreams (five members)

Assign owners in `docs/DECISIONS.md`. Suggested split; everyone reviews end-to-end tests and evaluation.

| Workstream | Scope |
|---|---|
| A. Data and geospatial | City audit, GTFS/OSM ingestion, demo network and synthetic demand generators, schema, validation, provenance |
| B. ML and evaluation | Demand and ETA baselines and models, crowding accounting, anomaly detection, splits, metrics, model cards |
| C. Simulation and optimization | Simulator engine, scenarios, OR-Tools optimizer, strategy runner, sensitivity |
| D. Frontend (Next.js) | Shell, design system, map, screens S1–S8, API client, tests |
| E. Integration, QA and docs | FastAPI routers and jobs, SSE, Docker/CI, Playwright demo test, README, experiment reports, project documentation |

---

## 21. Roadmap and milestones with acceptance criteria

**M0. Foundations (week 1).** Starting from an empty folder: create the monorepo, scaffold the Next.js app and the FastAPI app, Docker Compose, CI, `.env`, Alembic baseline, design tokens, shell layout.
*Accept:* `make up` starts web, api, db; `/health` returns OK; the web shell renders the gradient background and a `GlassPanel`.

**M1. Data foundation (weeks 1–2).** Schema, provenance enforcement, demo network generator, GTFS importer, validation report, city data audit document, network GeoJSON endpoint.
*Accept:* demo network generates; a sample GTFS zip imports; the dataset can be rebuilt from archived inputs; DB constraint tests pass.

**M2. Map and data screens (weeks 2–3).** S1 shell content, S2 map with layers, S8 data page, `ProvenanceTag`, `FreshnessBadge`.
*Accept:* the map shows routes and stops from the API with provenance tags; layers toggle; empty/loading/error states exist.

**M3. First intelligence (weeks 3–5).** Synthetic demand generator (8+ weeks), demand baselines and XGBoost, crowding accounting, rules plus Isolation Forest, model registry, S3 and S7.
*Accept:* chronological evaluation report exists; the model's result vs baselines is stated honestly; forecasts display intervals and provenance; the anomaly module reports false alarms per day.

**M4. Digital twin (weeks 5–7).** Simulator engine, three scenario templates, seeded multi-run batches, jobs and SSE, S4.
*Accept:* same seed gives identical results; the three scenarios run end to end and produce metrics with p5/p95; conservation tests pass.

**M5. Optimization and recommendation (weeks 7–9).** OR-Tools allocation, plan validation, top-K twin ranking, strategy runner, recommendation assembly, S5.
*Accept:* every displayed plan passes `validate_plan`; the four strategies are compared under identical assumptions; the recommendation card shows all required sections and the disclaimer.

**M6. Integrated MVP and polish (weeks 9–10).** S6 pipeline view, sensitivity analysis, experiment reports, Playwright demo, performance and accessibility pass, README.
*Accept:* the scripted demo (Section 15) runs repeatably; `docs/EXPERIMENTS.md` is generated by `make experiments`; Lighthouse/axe has no critical issues.

**M7. Extension (optional).** Choose one: GNN forecasting, event-demand forecasting, grounded LLM copilot, EV charging, multi-city adapter, SUMO co-simulation, passenger view.
*Accept:* measured improvement or evaluated new capability documented.

Adjust week numbers to the course deadline; the milestone order is fixed.

---

## 22. Terminology and copy rules

**Prefer:** "AI-assisted mobility decision support", "digital-twin prototype", "simulated operational impact", "estimated crowding" (when occupancy is not observed), "anomaly consistent with a disruption", "forecast accuracy measured on a held-out time period."

**Avoid:** "real-time city-wide control" when using a simulator; "accurate passenger counts" for synthetic data; "proven congestion reduction" from simulation alone; "works for all cities"; "better than Google Maps" as a broad claim.

Use plain, human wording in UI text and docs. Short sentences, no brochure language.

---

## 23. Risks and mitigations

| Risk | Mitigation |
|---|---|
| No public live feed | Static network plus clearly labelled simulated vehicles |
| No passenger counts | Seek aggregate labels; otherwise transparent synthetic generator; limit claims |
| Circular evaluation (synthetic demand → models → simulator → optimizer) | Separate metrics by provenance; report sensitivity to forecast error; state that gains are simulated |
| Poor GTFS quality | Validate, archive, document errors |
| Scope too large for the semester | One network, MVP list in Section 2.1, modular monolith, optional items deferred |
| Deep model loses to baseline | Keep the baseline and report honestly |
| Synthetic data uncalibrated | Document generator assumptions; calibrate where real data exists |
| Infeasible optimization | Hard constraints plus `validate_plan` before display |
| UI looks more finished than the substance | Persistent provenance banner; milestone order puts data and models before polish |
| Glass effects hurt performance | Max two stacked blur layers, no blur over the map, dense surfaces for data |
| Licensing issues with data/tiles | Audit before use; show attribution |
| LLM invents facts (if added) | Give it structured outputs only; no numeric generation |

---

## 24. Open decisions (track in `docs/DECISIONS.md`)

1. **Primary city:** Delhi, Bengaluru or Mumbai after the data audit. Default to the synthetic demo network until decided.
2. **First prediction target:** demand or ETA, chosen by label availability.
3. **Simulator:** custom (decided for MVP); revisit SUMO after M5.
4. **Model count:** target four modules; ship fewer if data does not support them.
5. **LLM copilot:** optional, only after reliable structured outputs exist.
6. **Passenger view:** optional, post-MVP.
7. **Primary research question:** proposed in Section 2.3; confirm with the faculty guide.
8. **Tile provider:** OpenFreeMap vs self-hosted PMTiles.
9. **Authentication:** none for MVP; Auth.js if a login is needed for demos.

---

## 25. Definition of done (project level)

The project is complete when all of these are true:

- [ ] One bounded network is loaded and visualised with provenance and freshness.
- [ ] At least one supervised model (demand or ETA) is trained, evaluated chronologically, and compared to baselines, with a model card.
- [ ] Crowding estimates and anomaly detection are working and labelled correctly.
- [ ] The digital twin runs at least three repeatable, seeded scenarios.
- [ ] The optimizer returns feasible plans that are validated in simulation and compared across the four strategies.
- [ ] The dashboard shows forecasts, scenario comparison, recommendation with trade-offs/assumptions/uncertainty/equity, and records human review.
- [ ] Every number in the UI carries a Real / Synthetic / Simulated tag.
- [ ] The visual system matches Section 14 (tokens, glass, typography, motion, accessibility).
- [ ] The scripted demo passes in Playwright and runs repeatably from a clean `make up`.
- [ ] `docs/` contains the data audit, decisions, model cards and generated experiment report.
- [ ] All claims in the README and report follow the terminology rules in Section 22.

---

## 26. Handoff prompt for AI assistants

> You are implementing MOSAIC from this PRD. The project is greenfield: nothing exists yet, so create everything from scratch starting with an empty repository. Work milestone by milestone (Section 21). Before writing code for a milestone, restate its acceptance criteria and list the files you will create. Respect the invariants in Section 4, especially provenance labelling and the human-in-the-loop rule. Keep the Next.js layer thin and put all ML, simulation and optimization in the FastAPI backend. Use the design tokens in Section 14 exactly. Do not expand scope; challenge any request that adds features outside the MVP. When data is unavailable, use clearly labelled synthetic data and say so in the UI. After each milestone, run the tests and summarise what passed, what is stubbed, and what remains.
