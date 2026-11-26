# Delhi v3.1 acceptance review

Reviewed 26 November 2026 against PRD §§17 and 20. The water landing page lives at /, transit map at /map, and the earlier synthetic application at /prototype. Only the Delhi application counts toward acceptance.

| Milestone | Implemented | Remaining acceptance work |
|---|---|---|
| M0 · partial | Next.js shell and tokens, Python API, CI, Compose definitions for web, API, PostGIS and collector, database health probe | Boot from a clean checkout with the real deployment configuration. Verify database and collector restart. Pin compatible runtime and model-library versions. The routing service is outstanding. |
| M1 · partial | Static bus/metro/accessibility archives, SHA-256 receipts, OTD probe, partitioned real observations, nullable fields, polling health and basic coverage UI | Verify ongoing collection across service-day rollover, agreed polling quota and data-use terms. Existing ZIPs have unknown original download time. Establish the continuous host and retain the date and source of subsequent downloads. |
| M2 · partial | Real stop search and recent vehicle REST endpoints, attributed street-map embed | PostGIS schema and dated GTFS import, network GeoJSON, SSE/reconnect, vector map with scheduled stops and observed vehicles, freshness, keyboard/list parity, full-fleet performance check. |
| M3 · partial | Matched arrivals, segment times, headways, fallback confidence and discard summaries | Automated daily processing with dated GTFS, projection against actual trip shapes, route/hour coverage denominator, dwell quality and service-day boundary validation. |
| M4 · preliminary | CPU model artifacts and cards, both arrival baselines, segment stats, anomaly rules and detector, registry and reliability screens | Forecasts currently aggregate archived segments for every horizon. Use actual downstream predictions. Use route-specific scheduled headways for bunching. Audit feature availability and missing-value defaults. The current origin-headway join uses destination time, nearest-hour weather can look ahead, and the test split influences model selection. Refit and evaluate on independent later days. Measure interval coverage, false alarms and reviewed precision. |
| M5 · UI only | Planner preferences and itinerary layout | Walking plus bus/metro routing, candidates, actual-arrival distributions, transfer probability calibration, ranking explanation and journey replay. |
| M6 · UI only | Alerts layout and model anomaly review | Verified notices, protected manual entry, event stream, overrides, expiry, inferred penalties, removed itineraries and alternative journeys. Complete held-out Tier 1 replay before simulator work. |
| M7 · unstarted for v3 | Calibration placeholder | Deterministic trace replay and resampling, route calibration against held-out days, tolerance decisions and suppression of failing routes. |
| M8 · UI only | Scenario lab templates and comparison layout | Real graph edits, job progress, paired simulated bands, calibration badge and accessibility map. |
| M9 · UI only | Advisory screen with decision notice | Bounded rule baseline, hazard suppression, offline policy evaluation against both baselines, promotion gate and shadow log. |
| M10 · unstarted for v3 | Preliminary model registry and Evaluation layout | Scheduled retraining, drift reports, champion/challenger promotion, rollback, reproducible final replay, evaluation report and clean-machine demonstration. |

## Release checks

The archive inspected contains one Delhi service day. The model cards describe preliminary within-day splits. Neither future-day accuracy nor policy impact has been established. The ML and collector tests, API tests and webpack production build pass locally. The Compose smoke job exercises a fresh database and empty archive in CI. Running that job, checking real browser requests and testing the collector over successive days remain open.

The frontend uses Zod and direct REST polling for Coverage, Models and Reliability. MapLibre, react-map-gl, Recharts, TanStack Query, Zustand and generated OpenAPI types are outstanding. Verify cross-origin requests, provenance in charts, mobile map performance, accessibility and endpoint latency under representative load.
