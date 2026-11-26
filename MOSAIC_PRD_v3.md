# MOSAIC v3 — PRD (Delhi, real data only, full analytics)

**Version:** 3.1 (supersedes the v1 PRD and the v2 mini PRD)
**Date:** 24 November 2026
**Project:** CS1224 Artificial Intelligence, JK Lakshmipat University, Jaipur
**Audience:** Developers and AI coding assistants implementing the project
**State:** **Greenfield. Nothing is built yet.** Create everything from scratch, starting with an empty repository.

**Changes in 3.1:** (1) The main model now predicts **actual arrival and run times**, not "delay against the timetable", because OTD states that its static stop times are rough constant-speed estimates. (2) Reliability is measured by **headway regularity, bunching and run-time variability**, not timetable-based on-time performance. (3) Baselines are strengthened with a **historical median run-time** baseline. (4) M1 now includes the OTD key check and the trip-ID match-rate check. (5) Known data limitations are listed in Section 5.1a.

---

## 0. Rules for the AI IDE (read first)

1. **Real data only means: never generate or invent input data.** No synthetic ridership, no fake vehicles, no made-up events, in training, demos or the app database. Unit tests may use tiny hand-written fixtures, and these never reach the app database.
2. **Three kinds of derived output are allowed, and each must be labelled** (Section 5.2): `predicted` (model output), `estimated` (computed from real inputs by a documented method) and `simulated` (output of the trace-driven simulator).
3. **Hard rule:** predicted, estimated and simulated values are **never** used as training labels for the supervised models and are **never** reported as observations. The one exception is stated in Section 11.2: the holding policy may be trained in the trace-driven simulator, because that simulator replays recorded real travel times.
4. **Label every number** as `scheduled`, `observed`, `predicted`, `estimated` or `simulated`. A number without a label is a bug.
5. **Delhi only.** One city, one data stack. No multi-city abstractions.
6. **Advice, not control.** MOSAIC recommends. It never sends commands to buses, drivers, signals or infrastructure, and the UI must say so wherever a recommendation appears.
7. **Honest evaluation.** Chronological splits, baselines first, results from replaying real archived data. Never claim accuracy or impact that was not measured. Simulated gains are described as simulated.
8. **No autonomous live learning.** Models improve through scheduled, gated retraining on newly archived real data (Section 11.3), never through unsupervised live weight updates.
9. **Keep Next.js thin.** UI and typed API calls only. Routing, ML, simulation and data logic live in Python services. The real-time API key is used only server-side.
10. **Do not invent missing data.** If a field is absent (for example occupancy or passenger counts), store `NULL` and show "unknown".
11. **Build in milestone order** (Section 17), by tier. Do not start a later milestone before the earlier acceptance criteria pass.
12. **Use the design tokens in Section 15 exactly.**
13. **Record decisions** in `docs/DECISIONS.md` whenever you choose between options.
14. **The published timetable is an estimate, not ground truth.** OTD states that its static stop times assume a constant travel speed. Never present "delay versus timetable" as a measure of bus performance. Predict actual arrival and run times, and measure reliability by headway regularity, bunching and run-time variability.

---

## 1. Product summary

**MOSAIC** is a Delhi transit intelligence platform built entirely on real data. It does four jobs:

1. **Journey planning that tells you how reliable each option is.** A traveller picks a start and a destination. MOSAIC finds candidate journeys from the official schedules, predicts the actual arrival time of each bus leg from a model trained on archived real-time data, and ranks options by arrival range and the probability of making each transfer.
2. **A real-time network picture.** A live map of buses, current delays, bunching and active alerts, with short-horizon forecasts of arrival times and run-time slowdowns.
3. **What-if analysis.** A trace-driven simulator, driven by recorded real travel times, answers questions such as "what happens to bus and journey times if this road is closed, if a service is added, or if a new road opens?"
4. **Operational advice.** For a bus approaching a stop, MOSAIC advises whether to proceed or hold briefly, based on the real headway situation and historical records for that stop and time. A reinforcement-learning policy, trained offline and promoted only after beating a rule-based baseline, is the stretch version of this.

**One-sentence pitch:** MOSAIC shows which Delhi journey you can actually count on, why, and what would change if the network changed.

### 1.1 Difference from Google Maps
Google Maps already plans point-to-point journeys in Delhi using the live bus feed, so route planning alone is not a differentiator. MOSAIC's differences are uncertainty shown to the user (arrival ranges, transfer probabilities), measured accuracy against real outcomes, what-if and closure analysis for planners, operational hold advice, and a transparent, explainable scoring rule. Do not claim to be "better than Google Maps".

### 1.2 Research questions
1. Do journey suggestions built on predicted real arrival times land closer to their predicted time, and succeed more often at transfers, than suggestions built on the published timetable (an estimate) or on historical median run times, when replayed against real archived data?
2. In the trace-driven simulator, does a learned or rule-based holding policy reduce bunching and expected waiting time compared with the status quo, on held-out real days?

---

## 2. Scope

### 2.1 What "real data only" changes, and what it does not
Nothing is removed because it needs data, as long as the data can be real. But some features need a real input that does not exist in the public Delhi feeds, and the design adapts instead of inventing it.

| Feature | Needs | Available? | Design decision |
|---|---|---|---|
| Arrival-time and run-time (ETA) prediction | Real-time archive plus static GTFS | Yes (your API) | Main supervised model |
| Real-time map | Live vehicle positions | Yes | `observed` layer |
| Journey planning | Static GTFS plus OSM | Yes | Routing engine plus re-ranking |
| Closure and delay alerts | Alert source | Partly | Official alerts if available, manual entry, and inference from vehicle behaviour (Section 10) |
| Simulation and what-if | Travel times, dwell times, schedules | Yes (from the archive) | Trace-driven simulator; outputs labelled `simulated` |
| Passenger demand and crowding | Passenger counts | **No** | Not modelled. Waiting time is computed for a passenger arriving at random, which needs only headways. Stop importance uses observed dwell time and optional open population data, labelled `estimated`. |
| Effect on general road traffic | Car and road traffic data | **No** (buses are a small probe sample) | MVP reports effects on **bus and transit journey times only**. Area-wide traffic claims require a real traffic data source (Section 21). |
| Metro live status | Live metro feed | **No** (open data is schedules) | Metro legs are schedule-based; closures come from alerts |
| Reinforcement learning | Actions and outcomes | Partly | Offline, in the trace-driven simulator, with a rule baseline and gated promotion |

### 2.2 Non-goals
- Passenger demand forecasting, occupancy, crowding.
- Claims about city-wide car traffic without a real traffic data source.
- Autos, cabs, bikes, or any mode without Delhi data.
- Stop-skipping recommendations (their cost to waiting passengers cannot be observed).
- Autonomous control of real vehicles; live self-modifying models.
- Multi-city support, accounts, payments, ticketing, native mobile apps.

### 2.3 Priority tiers (so scope can be cut safely)
- **Tier 1 (must):** collector, matching pipeline, arrival-time model, anomaly detection, live map, journey planner, alerts with closure-aware rerouting, reliability dashboard, replay backtest.
- **Tier 2 (should):** trace-driven simulator with calibration, what-if scenarios (closure, service change, new road), accessibility maps.
- **Tier 3 (stretch):** hold advisor with offline RL, continual retraining loop with drift monitoring and shadow evaluation.

---

## 3. Users
- **Traveller:** wants a trustworthy way to get from A to B and to know the risk, including when something is closed.
- **Planner / transit analyst:** wants real reliability, what-if results for closures and new services, and honest uncertainty.
- **Dispatcher / bus operator (advisory):** wants hold-or-proceed advice for buses approaching a stop, based on the live situation and history.
- **Evaluator:** wants to verify that results are honest: labels visible, baselines reported, replay evaluation.

---

## 4. Principles
- **P1. Provenance on every number** (labels in Section 5.2).
- **P2. Null means unknown.**
- **P3. No leakage.** Train on earlier weeks, validate on later, test on the latest. Never shuffle time.
- **P4. Show uncertainty.** Medians come with ranges; simulations run many resamples and report a band; probabilities are checked for calibration.
- **P5. Predictions are advice.** Say "predicted", "likely", "consistent with"; never "will" or "is caused by".
- **P6. Respect data terms.** Record licence, rate limits and redistribution rules. Keys live in `.env` only.
- **P7. Show coverage and confidence.** Tell the user when a route has no live data or a segment has few observations.
- **P8. Validate the simulator before trusting it.** Simulate a real past day and compare with what was observed (Section 7.4). Show the calibration error next to what-if results.
- **P9. Safety first.** Hold advice has hard bounds (maximum hold, never during an alert-flagged hazard) and is advisory only.

---

## 5. Data

### 5.1 Sources
| Source | Use | Label |
|---|---|---|
| Delhi static GTFS, buses (Open Transit Data portal) | Network, schedules, stop sequences, shapes | `scheduled` |
| Delhi Metro static GTFS (same portal; verify availability and licence) | Metro legs, schedule-based | `scheduled` |
| Delhi GTFS-Realtime vehicle positions (your API key; verify terms and rate limits) | Training labels, live map, reliability, simulator inputs | `observed` |
| GTFS-Realtime trip updates and service alerts, if the feed provides them | Extra labels and alerts | `observed` |
| OpenStreetMap, Delhi extract | Walking and road network, base map (ODbL attribution) | `scheduled` (static map data) |
| Official advisories (DMRC, Delhi Traffic Police): only through channels whose terms allow automated use, otherwise human entry with source URL and time | Closure and disruption alerts | `observed` (official) |
| Weather, optional: a real observed source chosen after checking its licence | Model feature | `observed` |
| Open population or land-use data, optional: a real dataset chosen after checking its licence | Stop catchment weights and accessibility opportunities | `estimated` |

### 5.1a Known data limitations (record in `docs/DATA_AUDIT.md`)
- **Timetable quality.** OTD states that the arrival and departure times in static `stop_times.txt` are rough estimates generated by assuming a constant speed. Treat the timetable as structure (routes, stop order, shapes), not as a punctuality benchmark.
- **One provider.** The real-time key is the OTD key, so the real-time feed and the OTD static GTFS should use matching IDs. Verify this in M1 and record the trip-ID match rate.
- **Coverage.** At its launch the feed covered cluster-scheme buses, with DTC and feeder buses expected later. Measure current coverage (unique vehicles and routes) and show it in the app.
- **Schedule history.** Past static GTFS snapshots (for example from Mobility Database) help match old observations to the timetable version valid at the time and show how the network changed. They contain no outcomes and cannot train the models.
- **No passenger, traffic or live metro data** in these sources (Section 2.1).

### 5.2 Labels
| Label | Meaning | Style |
|---|---|---|
| **Scheduled** | From a static timetable or map | Cobalt-strong outline, navy text |
| **Observed** | Measured in a real feed or official notice | Solid navy, white text |
| **Predicted** | Output of a trained MOSAIC model | Butter fill, butter-edge border, navy text |
| **Estimated** | Computed from real inputs by a documented method | Ice fill, cobalt-strong dashed border, navy text |
| **Simulated** | Output of the trace-driven simulator | Ice-soft fill, navy dashed border, navy text |

Labels always include the word as text, never colour alone.

### 5.3 Collector (build this first)
A standalone worker (`apps/collector`):
- Polls the vehicle-position feed every **30 seconds** (configurable; check the API's refresh rate and limits first).
- Decodes the GTFS-Realtime protobuf and writes **Parquet files partitioned by date** under `data/raw/vehicle_positions/YYYY-MM-DD/`, each row carrying `poll_ts`, `feed_ts`, `vehicle_id`, `trip_id`, `route_id`, `lat`, `lon`, `speed`, `bearing`, `occupancy` (nullable).
- Optionally filters to a chosen set of routes or a bounding box to limit volume. Record the filter in `data/raw/manifest.json`.
- Is idempotent and restart-safe, with retry and backoff, and logs: polls succeeded, rows written, vehicles seen, gaps.
- Archives the static GTFS zips with download date and file hash.
- Exposes a health file or endpoint: last successful poll, rows today, unique vehicles today.

**Start the collector as soon as feed access is confirmed. History cannot be recovered later.** Target at least 3 to 4 weeks of data before the first real training run; train earlier only as a preliminary result and say so.

### 5.4 Matching pipeline (positions to arrivals)
The hardest data step. For each archived vehicle track:
1. Join by `trip_id` to the static GTFS trip, stop sequence and shape. If `trip_id` is missing or does not match, fall back to route plus direction plus proximity to the shape, and mark those records `low_confidence`.
2. Project each position onto the trip shape to get distance along the route.
3. Estimate the **actual arrival time at each stop** by interpolating when distance along route crosses the stop's position. Discard stops where GPS gaps exceed a threshold.
4. Compute `actual_arrival` at each stop and `run_time_seconds` between consecutive stops (handle the service-day boundary and GTFS times beyond 24:00 correctly). Also compute `schedule_deviation_seconds = actual_arrival − scheduled_arrival` as a **low-trust diagnostic only**, because the timetable times are estimates.
5. Compute observed **headways** between consecutive buses on a route and stop.
6. Report **coverage**: share of scheduled trips that could be matched, by route and hour. Show it in the app.

Write a validation report per day (matched trips, discarded trips, reasons).

### 5.5 Storage
- PostgreSQL + PostGIS: static network, matched stop events, predictions, anomalies, model registry.
- Parquet: raw feed archive and training datasets.
- Core tables: `route`, `stop`, `trip`, `scheduled_stop_time`, `stop_event` (trip, stop, scheduled, actual, run_time, schedule_deviation, confidence, `source_type='observed'`), `headway`, `prediction`, `anomaly`, `model_version`, `collector_run`.
- Every table holding measured or predicted values has a `source_type` column constrained to `scheduled | observed | predicted | estimated | simulated`.

### 5.6 Additional tables (v3)
`segment_travel_stat` (segment, hour band, day type, empirical quantiles, n observations), `dwell_stat` (stop, route, hour band, day type, quantiles), `service_alert` (type, affected entities, start, end, source, verification `official | manual | inferred`, confidence), `network_override` (closure or edit applied to the routing graph, with source alert), `scenario`, `scenario_run` (`source_type = 'simulated'`), `advisory` (bus, stop, time, recommended action, features, policy version, outcome logged later), `model_version`, `policy_version`, `drift_report`.

---

## 6. Learned models

All models run on CPU. Each writes a model card to `docs/MODEL_CARDS/` (data window, row counts, coverage, metrics vs baselines, limitations) and registers a `model_version`. Supervised models train **only on `observed` data**.

### 6.1 Model A: arrival-time and run-time prediction (main supervised model)
- **Question:** when will this bus actually reach each downstream stop, over the next 15, 30 and 60 minutes?
- **Why not "delay versus timetable":** OTD's static stop times are a constant-speed estimate, so a "delay" measured against them mixes real bus behaviour with timetable error. The target is therefore the **actual** quantity.
- **Target:** `run_time_seconds` from the bus's current position to a downstream stop (equivalently, its actual arrival time). `schedule_deviation_seconds` is kept only as a low-trust diagnostic.
- **Features:** route, stop position in sequence, distance remaining, time of day, day of week, holiday flag, current and recent speed, time since the last stop, run time of the previous segment, recent headway, historical median run time for the remaining segments, optional weather.
- **Baselines (always reported):** (1) the published timetable time, (2) the historical median run time by segment and hour, summed over the remaining segments. The second is the stronger baseline and the one that matters.
- **Main model:** XGBoost (LightGBM optional). **Uncertainty:** empirical residual quantiles (10th, 50th, 90th) by route group and time band.
- **Metrics:** MAE and RMSE of predicted versus actual arrival time, overall and by route, hour and horizon; interval coverage; comparison with both baselines.
- **Aggregations for the live view:** route-level run-time slowdown relative to the historical median for the next hour, derived from vehicle-level predictions.
- If XGBoost does not beat the historical median run-time baseline, report that and keep the simpler model.

### 6.2 Model B: segment travel-time model (simulator input)
- **Question:** how long does a bus take to traverse each road segment at a given hour and day type?
- **Method:** empirical distributions per (segment, hour band, day type) computed from the matched archive, with a fallback hierarchy when observations are sparse: segment and hour, then segment, then route and hour, then OSM free-flow speed by road class (labelled low confidence). Optional gradient-boosted quantile model for smoothing.
- **Outputs:** `segment_travel_stat` rows with quantiles and observation counts. Show confidence in the UI.
- **Evaluation:** held-out real days; compare predicted quantiles with observed travel times.

### 6.3 Model C: anomaly and closure detection
- **Question:** is this bus or route behaving unusually, and is the pattern consistent with a blockage?
- **Rules:** stopped away from a stop for N minutes, headway gap larger than K times the typical observed headway, run-time spike, stale telemetry, several buses taking the same unscheduled path (detour), no buses passing a normally busy segment for a set time.
- **ML:** Isolation Forest on speed, run-time change, headway deviation, segment-level speed drop.
- **Evaluation (no ground truth):** false alarms per day; manual review of a sample of flagged events with precision recorded; stability across days; where an official alert exists, whether detection agreed and how early.
- **Copy:** "behaviour consistent with a disruption" and a confidence value. Never state a cause.

### 6.4 Model D: holding policy (Tier 3)
Covered in Section 11.

### 6.5 Analytic calculations (not learned)
- **Expected wait** for a passenger arriving at random at a stop: `E[H²] / (2·E[H])` over observed headways `H`. Needs no passenger counts.
- **Transfer success probability:** Monte Carlo (about 1,000 samples) drawing leg arrival-time errors from Model A's residual distributions. Assumes independence between legs, and the app states that assumption.
- **Reliability metrics that do not depend on the timetable:** headway regularity (coefficient of variation of headways), bunching rate and run-time variability by route and hour. Timetable-based on-time performance, if shown at all, is labelled low-trust.
- **Bunching rate:** share of headways below a configurable fraction of scheduled headway (default 0.25).

---

## 7. Trace-driven simulation (digital twin)

### 7.1 Why trace-driven
The simulator never invents inputs. Its random quantities (segment travel times, dwell times) are **sampled from, or replayed from, recorded real observations** for the same segment, hour band and day type. Its structure (routes, stop sequences, timetables) comes from static GTFS. Its outputs are labelled `simulated`.

### 7.2 Design (`apps/api/app/simulation`)
- **Engine:** discrete-event simulation of bus trips along their stop sequences.
- **Modes:** (a) **replay** a specific past day using its actual recorded segment travel times, (b) **resample** from empirical distributions with many random seeds, which gives uncertainty bands.
- **Entities:** trips (from the schedule, or from scenario edits), buses, stops, segments (with travel-time distributions), terminals.
- **Dispatch:** terminal departures follow the schedule or a scenario's edited service plan.
- **Passengers:** no passenger counts. Waiting time is computed for a **random-arrival passenger** from simulated headways. Stop importance weights may use observed dwell time or estimated catchment, and results always say how they were weighted.
- **Determinism:** all randomness from a seeded generator; same inputs and seed give identical output (tested).
- **Outputs:** per-route headway distribution, bunching rate, expected wait, trip run time, terminal-to-terminal time, recovery time after a disruption, and (via the routing engine) origin-to-destination journey times.

### 7.3 Interface
```python
class Simulator(Protocol):
    def run(self, network: NetworkState, scenario: ScenarioSpec,
            mode: Literal["replay", "resample"], seed: int) -> RunResult: ...
```
This allows a SUMO-based implementation later. SUMO is not required, and it would still need trip demand that does not exist in real form.

### 7.4 Calibration (required before any scenario result is shown)
Simulate real past days using the real schedule and compare with what was observed: segment travel times, headway distribution, bunching rate, trip run times. Report the errors on a calibration page and display a calibration badge beside every what-if result. Set acceptable tolerances in `docs/DECISIONS.md` after the first calibration run. If calibration is poor for a route, the UI says so and suppresses that route's what-if numbers.

---

## 8. What-if scenarios

Every scenario run uses N resamples (default 30) and reports the median and a 5th to 95th percentile band, always labelled `simulated`, always next to the baseline run of the same days and the calibration badge.

| Scenario | How it is modelled | Reported effect |
|---|---|---|
| **Road or segment closure** | Remove the segment from the network. Re-route affected bus routes along the shortest alternative on the OSM network, using the road's length and observed speeds on the alternative segments (or a stated fallback speed). | Change in route run time, headways, bunching, and journey times for sampled origin-destination pairs |
| **Add or change a bus service** | Edit the schedule (new route, extra trips, changed frequency). Use the Model B hierarchy for travel times on any segment with no observations (flagged low confidence). | Change in headways and expected wait at affected stops; change in accessibility (below) |
| **Remove or reduce a service** | Same edit mechanism | Same outputs |
| **New road or bus lane** | Add the road to the network or apply a speed factor to existing segments. The speed assumption is an explicit user input or road-class default, shown prominently. | Change in bus run time and journey times |
| **Metro station or line closure** | Remove metro legs from the routing graph for the chosen window. Metro has no live model, so this affects journey planning only. | Change in journey times for sampled OD pairs, and which bus alternatives absorb them |
| **Heavy rain or event day (optional)** | Replay or resample from **real past days** with similar conditions, selected by real weather or calendar data | Effect on run times and bunching |

### 8.1 Accessibility analysis
For service and network changes, compute travel times between a grid of Delhi points before and after the change, using the routing engine on the modified GTFS and OSM. Show a map of travel-time change. If an open population dataset is used, report opportunities reachable within a time budget (`estimated`). Without it, report time savings only.

### 8.2 What this cannot tell you
- It does not predict **general road traffic** (cars, two-wheelers). Buses are a small probe sample. Effects on area-wide traffic need a real traffic data source, which is an open decision.
- It does not predict **ridership change** from a new service, because passenger data does not exist.
- A new road's effect depends on a speed assumption; the UI always shows it.

State these limits on the scenario results screen.

---

## 9. Journey planner

### 9.1 Candidate generation
Use a routing engine over Delhi static GTFS (bus and metro) plus the OSM walking network. **Default: OpenTripPlanner** as a separate service (it runs on the JVM; check memory needs on your machines early). A lighter fallback is a small RAPTOR-style implementation limited to Delhi. Decide in `docs/DECISIONS.md`. The engine returns 5 to 10 candidates with legs, times, walking distances and transfers.

For the MVP, origin and destination are chosen on the map or by stop-name search. A text geocoder is optional later (check the terms of any public geocoder before relying on it).

### 9.2 Re-ranking
For each candidate:
1. For each **bus** leg with live coverage, get the predicted arrival-time distribution from Model A. Legs without live data use the published timetable (an estimate) and show "scheduled only".
2. **Metro legs** are always schedule-based, unless an active alert says otherwise.
3. Compute median arrival time, 10th to 90th percentile range, transfer success probability for each connection, overall success probability, walking distance and number of transfers.
4. Score with a visible, adjustable rule. Presets: **Fastest**, **Most reliable**, **Least walking**.
5. Return the ranked list with the score breakdown.

### 9.3 Closure-aware planning
When an active alert closes a station, line, route, stop or road segment, apply a `network_override` (Section 10.3) and re-plan. The response states which original options were removed and why, and shows the best alternatives with the same ranges and probabilities. Verify what the chosen engine supports for banned routes or stops; if it lacks support, filter candidates and re-query with exclusions.

### 9.4 Replay backtest (evaluation)
For many historical (origin, destination, departure time) queries sampled from the held-out period: generate the timetable-based plan, a plan using historical median run times (a stronger baseline than the timetable), and the re-ranked plan, each using only information available at the query time, then replay the **actual archived** bus movements to see when each itinerary really arrived and whether each transfer was made. Report arrival-time error, transfer success rate, calibration of predicted probabilities (reliability diagram), and the difference between MOSAIC's top pick and each baseline's top pick. Only itineraries with matched real data count towards headline numbers; report how many were excluded.

---

## 10. Real-time alerts and closure handling

### 10.1 Alert sources
1. GTFS-Realtime service alerts, if the feed provides them.
2. Official advisories from DMRC and Delhi Traffic Police. Use only channels whose terms allow automated collection. Otherwise provide an **admin entry form** where a person records an official notice with its source URL and timestamp (`verification = manual`).
3. **Inference** from vehicle data (Model C): consistent-with-closure detections, with confidence (`verification = inferred`).
The audit in M1 records which of these are actually available.

### 10.2 Alert object
Type (`road_closure`, `metro_closure`, `station_closed`, `route_diversion`, `delay_cluster`), affected entities (segments, stops, routes, stations), start and expected end, source, verification level, confidence, text. Inferred alerts are shown as "possible disruption" and never as confirmed.

### 10.3 Handling
1. New or updated alerts are pushed to the browser with Server-Sent Events and appear on the live map and an alert feed.
2. A `network_override` is created for official or manual closures. For inferred ones, it is applied only as a **soft penalty** unless a person confirms it.
3. Affected journeys: the planner shows which suggested itineraries are impacted and offers re-planning.
4. Alerts expire or are closed by a person; every change is logged.
5. A "best alternative" panel shows, for a closed metro station or road, the top alternatives with ranges and probabilities.

---

## 11. Driver and dispatcher advisory, and the learning loop

### 11.1 Hold-or-proceed advisor (rule-based baseline, Tier 3 starter)
**Question:** should a bus approaching a control stop proceed or hold briefly?
- **Inputs (real):** current headway to the bus ahead and behind (from live positions), how far the bus is running ahead of or behind its historical typical run time, historical dwell time and run-time variability at this stop, route and hour (`dwell_stat`), and any active alerts.
- **Rule baseline:** a headway-based holding rule. If the gap to the leader is below a threshold fraction of the scheduled headway, hold until the target headway is restored, up to a hard maximum hold.
- **Output:** "proceed" or "hold N seconds", with the reason and the supporting numbers, labelled `predicted`/`estimated`. The screen states: **Advisory only. The driver or dispatcher decides.**
- **Excluded:** stop-skipping advice, because the cost to waiting passengers cannot be observed.
- **Safety bounds:** maximum hold (default 90 seconds), no holds when an alert flags a hazard at that stop, no holds at terminals beyond the schedule.

### 11.2 Reinforcement learning policy (Tier 3 stretch)
- **Why offline:** MOSAIC cannot act on real buses, so there is no way to try actions and observe outcomes. Online exploration on a real network would also be unsafe. RL therefore trains **offline in the trace-driven simulator** (Section 7), which replays recorded real travel times. This is the one place simulated experience is used for training, and it is stated in the model card.
- **Formulation:** per bus at a control stop. **State:** headway to leader and follower, own run-time gap versus the historical median, time of day, stop-level historical dwell, scheduled headway. **Actions:** hold 0, 30, 60 or 90 seconds (bounded). **Reward:** negative expected waiting time plus penalties for added delay and for exceeding hold limits.
- **Algorithms:** start with a contextual bandit or tabular approach, then a deep policy (DQN or PPO, for example with `stable-baselines3`) only if it adds value.
- **Baselines:** status quo (no holding) and the rule-based holding rule from 11.1.
- **Evaluation:** held-out real days replayed in the simulator, many seeds. Report mean and bands for expected wait, p95 headway, bunching rate and added delay.
- **Promotion gate:** the learned policy is shown to users only if its improvement over the rule baseline is statistically distinguishable from zero on held-out days (set the minimum number of days in `docs/DECISIONS.md`; if fewer are available, label results preliminary). If it does not beat the baseline, ship the rule baseline and say so.
- **Limits to disclose:** recorded travel times partly reflect the operator's past actions, so counterfactual holding is approximate. The simulator is calibrated, not exact.

### 11.3 Continual learning (what "keeps learning" means here)
The supervised models and the policy improve **as new real data arrives**, through a controlled loop, not through live weight updates:
1. The collector keeps archiving real data; the matching pipeline runs daily.
2. A scheduled job (default nightly or weekly) retrains Model A and Model B on the newest window and evaluates them on the latest held-out days.
3. **Drift monitor:** compares recent error and feature distributions with the training window; writes a `drift_report`.
4. **Champion and challenger:** the new model is promoted only if it beats the current model (and the baselines) on the latest held-out data. Otherwise the current model stays.
5. **Shadow mode:** a new policy runs in shadow, logging what it would have advised next to what actually happened, before it is shown to users.
6. Every promotion is logged with metrics, data window and version, and can be rolled back.

Reasons for the gate: unsupervised live updating can silently degrade, the data stream is non-stationary (weather, events, holidays), and no one could audit it.

---

## 12. Architecture and stack

```
Browser (Next.js) ── REST + SSE ──► FastAPI (Python 3.12)
                                      ├─ planner (calls routing engine, re-ranks)
                                      ├─ ml (arrival time, segment times, anomaly, policy)
                                      ├─ simulation (trace-driven engine, scenarios)
                                      ├─ alerts (ingest, inference, overrides)
                                      ├─ analytics (headways, OTP stats, bunching)
                                      └─ jobs (scenario runs, training, retraining)
Collector worker ──► Parquet archive ──► matching pipeline ──► PostgreSQL/PostGIS
Routing engine (OpenTripPlanner, JVM) ◄── static GTFS + OSM Delhi
```

| Layer | Choice |
|---|---|
| Frontend | Next.js (latest stable, App Router), TypeScript strict, Tailwind CSS, shadcn/ui, MapLibre GL JS via react-map-gl (deck.gl only if needed), Recharts, TanStack Query, Zustand, Zod |
| Backend | FastAPI, Pydantic v2, SQLAlchemy 2, GeoAlchemy2, Alembic |
| Data and ML | Polars or Pandas, GeoPandas/Shapely, `gtfs-realtime-bindings`, scikit-learn, XGBoost, optional `stable-baselines3` (PyTorch) for Tier 3 |
| Simulation | Custom Python discrete-event engine (NumPy), seeded |
| Routing | OpenTripPlanner (default) |
| Jobs | In-process worker with a `job` table and SSE progress; add RQ/Redis only if runs become too slow |
| Database | PostgreSQL 16 + PostGIS, Parquet files |
| Infra | Docker Compose: `web`, `api`, `db`, `collector`, `otp`; GitHub Actions for lint, types and tests |
| Types | Generated from FastAPI OpenAPI with `openapi-typescript` |

Rules: server components fetch via `API_INTERNAL_URL`; the map and interactive screens are client components using `NEXT_PUBLIC_API_URL`; SSE connects directly to the API with CORS enabled; the real-time API key never reaches the browser. Monorepo: `apps/web`, `apps/api`, `apps/collector`, `data/` and `artifacts/` (gitignored), `docs/` (DECISIONS, DATA_AUDIT, MODEL_CARDS, EVALUATION, CALIBRATION).

---

## 13. API (base `/api/v1`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Service and database check |
| GET | `/data/status` | Collector health, last poll, rows today, unique vehicles, coverage by route |
| GET | `/network/geojson` | Routes, stops, segments with labels |
| GET | `/stops/search?q=` | Stop search |
| GET | `/vehicles/live` and SSE `/vehicles/stream` | Latest observed positions and run-time gaps versus the historical median |
| GET | `/forecast/routes?horizon=` | Predicted route run-time slowdown (15, 30, 60 min) |
| POST | `/plan` | `{origin, destination, depart_at, preset}` returns ranked itineraries; applies active overrides |
| GET | `/routes/{id}/reliability` | Headway regularity, run-time distribution, bunching by hour |
| GET | `/alerts` and SSE `/alerts/stream` | Active and recent alerts |
| POST | `/alerts` | Manual official-notice entry (admin) |
| GET | `/scenarios/templates` | Scenario types and parameters |
| POST | `/scenarios` and `/scenarios/{id}/run` | Create and run a what-if (returns `job_id`) |
| GET | `/scenarios/{id}/results` | Baseline vs scenario metrics with bands, calibration badge, limits |
| GET | `/simulation/calibration` | Calibration results |
| GET | `/advisory?trip_id=&stop_id=` | Hold-or-proceed advice with reasons |
| GET | `/models`, `/policies` | Registry, metrics vs baselines, promotion history |
| GET | `/evaluation/summary` | Replay backtest and policy evaluation |
| GET | `/jobs/{id}` and SSE `/jobs/{id}/events` | Job state and progress |

Every numeric field carries a label. Itinerary responses include per-leg label, arrival-time range, transfer probability and a `live_data` flag. Scenario results include `n_resamples`, band and calibration status.

---

## 14. Screens

1. **Live map (home).** Full-bleed map of Delhi with live buses (`observed`), slowdown colouring (against historical median run time), bunching highlights, alert markers and closed segments. Floating glass panels: Layers (capsule accordion), Alerts feed, Forecast strip (next 15/30/60 minutes by route). A "Plan a journey" panel docks at the top-left.
2. **Plan.** From, To, departure time, preset. Ranked capsule rows with arrival range, reliability percentage, transfers, walking. Best match highlighted in butter with the sparkle badge. Impacted-by-alert options are flagged, with a re-plan button.
3. **Itinerary detail.** Leg timeline (walk, bus, metro) with labels, arrival-range bar per bus leg, transfer-probability chips, "why this ranking" breakdown, "scheduled only" notes.
4. **Reliability.** Route picker, run-time and headway distributions by hour, bunching rate, anomaly feed.
5. **Alerts.** Active and past alerts, source and verification level, affected entities, a "best alternatives" panel, an admin form for manual official notices.
6. **Scenario lab.** Capsule template picker (road closure, service change, new road, metro closure, rain or event day). Map-based parameter entry, N resamples, run with progress. Results: baseline vs scenario, bands, calibration badge, accessibility change map, and a visible "what this cannot tell you" note.
7. **Advisory.** For a selected bus or stop: headway situation, historical dwell and run time at this time, recommended action with reasons, label, and the "advisory only" notice. Shows rule baseline vs learned policy when promoted.
8. **Pipeline and models.** Folder-and-connector view of data to models to outputs; model and policy registry with metrics vs baselines, promotion history, drift reports.
9. **Data and coverage.** Collector health, days archived, trips matched, coverage by route, calibration summary, licences and attribution.

Every screen has loading, empty and error states. When a route lacks live coverage, or a segment has few observations, the UI says so.

---

## 15. Visual direction: "Ice & Butter" frosted glass

**Feel:** calm, airy and tactile, like looking at the city's transit network through frosted glass on a cold morning. Translucent, softly blurred layers float over a gradient with out-of-focus blobs behind them. Nothing is flat or boxed in.

**Reference patterns:** (1) a large frosted panel with a quiet greeting and stacked "paper in a pocket" cards; (2) tabbed folders with rows ending in round nodes and thin connector lines; (3) fully rounded capsule rows with icon, title, subtitle and a highlighted active row; (4) arch-topped swatches and a four-point sparkle star.

### 15.1 Palette (correct hex mapping)
| Token | Name | Hex |
|---|---|---|
| `--navy` | Deep navy | `#2F4860` |
| `--white` | Clean white | `#FFFFFF` |
| `--cobalt` | Soft cobalt | `#7DA7D9` |
| `--butter` | Butter yellow | `#FFF7CC` |
| `--ice` | Ice blue | `#DCEEFF` |

Derived (allowed; verify contrast): `--navy-deep #223548`, `--cobalt-strong #4A7BB8`, `--butter-edge #E8D98A`, `--ice-soft #EEF6FF`.

Roles: gradient background navy to cobalt to ice; white-tinted glass panels; navy text; **butter yellow only as an accent fill or glow** (best match, selected option, primary button), never as text on light backgrounds; soft cobalt for decoration only (low contrast on white); `cobalt-strong` for data strokes and meaningful icons; ice blue for inputs and subtle fills.

### 15.2 Tokens
```css
:root {
  --navy:#2F4860; --navy-deep:#223548; --white:#FFFFFF;
  --cobalt:#7DA7D9; --cobalt-strong:#4A7BB8;
  --butter:#FFF7CC; --butter-edge:#E8D98A;
  --ice:#DCEEFF; --ice-soft:#EEF6FF;

  --glass-bg: rgba(255,255,255,.28);
  --glass-bg-strong: rgba(255,255,255,.78);  /* tables, charts, forms */
  --glass-border: rgba(255,255,255,.55);
  --glass-highlight: inset 0 1px 0 rgba(255,255,255,.65);
  --glass-blur: 24px;
  --glass-shadow: 0 20px 60px rgba(47,72,96,.18);

  --r-pill:9999px; --r-card:28px; --r-panel:32px; --r-input:16px;
  --ease: cubic-bezier(.22,1,.36,1);
  --dur-fast:180ms; --dur-base:300ms; --dur-slow:500ms;
  --font-display:"Instrument Serif",Georgia,serif;
  --font-ui:"Inter",system-ui,sans-serif;
}
body {
  background:
    radial-gradient(60% 50% at 20% 15%, rgba(125,167,217,.55), transparent 70%),
    radial-gradient(50% 45% at 85% 80%, rgba(255,247,204,.45), transparent 70%),
    linear-gradient(180deg,#2F4860 0%,#7DA7D9 55%,#DCEEFF 100%);
  background-attachment: fixed; color: var(--navy); font-family: var(--font-ui);
}
.glass { background:var(--glass-bg); backdrop-filter:blur(var(--glass-blur)) saturate(140%);
  border:1px solid var(--glass-border); box-shadow:var(--glass-shadow),var(--glass-highlight);
  border-radius:var(--r-card); }
.glass-dense { background:var(--glass-bg-strong); }
@media (prefers-reduced-motion: reduce){ *{transition:none!important;animation:none!important} }
```

### 15.3 Rules
- Very large radii; soft wide low-opacity navy shadows; no hard borders or black shadows.
- **Dense data (tables, charts, forms) uses `glass-dense`** (70 to 85% white). Full glass is for navigation, cards and panels.
- **The map is never blurred.** Floating controls over it are small glass panels. Use at most two stacked blur layers.
- Fonts: Instrument Serif for greetings, titles and big numbers; Inter for UI; tabular numerals for all data.
- Text is navy at full strength on light glass (about 9.5:1 on white). Subtitles at least 70% opacity navy. Do not copy the pale low-contrast subtitles from the inspiration images. Target WCAG AA.
- Label tags (Section 5.2) appear beside every number and on every chart; they also carry text, never colour alone.
- Sparkle star (four-point) used sparingly: logo, "best match" badge, loader, empty states.
  `<svg viewBox="0 0 24 24"><path d="M12 0C12.8 7 17 11.2 24 12C17 12.8 12.8 17 12 24C11.2 17 7 12.8 0 12C7 11.2 11.2 7 12 0Z" fill="currentColor"/></svg>`
- Motion: slow, soft easing; cards lift 2 to 4 px on hover; capsule rows expand smoothly; connector lines draw in; everything off under `prefers-reduced-motion`.
- Map: muted ice-blue basemap, routes `cobalt-strong` with white casing, selected itinerary navy, live buses small navy dots, alerts and anomalies butter with a soft glow, closed segments a dashed butter-edge line. Use a free vector tile source (for example OpenFreeMap or self-hosted PMTiles), verify its licence and show attribution.

---

## 16. Non-functional requirements
- **Performance:** `/plan` p95 under 3 s; read endpoints under 500 ms; the live map stays smooth with the full Delhi stop set and live vehicles (clustering or vector tiles, updates throttled to about one per few seconds); a 30-resample scenario completes in a few minutes on a laptop (target; measure and optimise with NumPy vectorisation and parallel resamples).
- **Reliability:** the collector survives restarts and API errors; gaps are logged and visible; jobs report failures readably.
- **Reproducibility:** pinned dependencies; versioned datasets, models and policies; training sets rebuildable from the archive; simulations seeded.
- **Security:** secrets only in `.env`; the real-time API key never reaches the browser; input validation (Pydantic, Zod); CORS allow-list; admin alert form protected (simple auth or an environment-gated route).
- **Privacy:** public vehicle-level data only; no personal travel histories; do not log user queries with identifiers.
- **Compliance:** honour licences and rate limits; show attribution (OSM, Delhi OTD); check terms before automating collection from any advisory channel.
- **Observability:** structured logs, request IDs, job and retraining logs, collector health.
- **Accessibility:** WCAG AA target.

---

## 17. Milestones and acceptance criteria

### Tier 1 (must)
**M0. Foundations.** Monorepo, Docker Compose, CI, `.env.example`, FastAPI and Next.js scaffolds, design tokens, glass shell.
*Accept:* `docker compose up` starts all services; `/health` passes; the shell shows the gradient and a `GlassPanel`.

**M1. Data audit and collector.** Confirm the key is the OTD key and call the endpoint; count unique vehicles and routes; check what share of feed trip IDs exist in the OTD static GTFS and record the match rate; note that OTD static times are estimates; confirm fields, refresh rate, limits and terms; record alert-source availability; build and run the collector; archive static GTFS.
*Accept:* daily Parquet files accumulate; `/data/status` is healthy; an inspection after a day or two reports unique buses, populated fields, whether `trip_id` matches static GTFS, and which alert sources exist. Run the collector continuously from here on.

**M2. Network and live map.** Load static GTFS (bus, and metro if available) into PostGIS; network GeoJSON; live vehicle layer over SSE; stop search; label tags.
*Accept:* routes, stops and live buses render with correct labels; the map is smooth; data freshness is visible.

**M3. Matching pipeline.** Positions to stop arrivals, run times, headways, dwell stats, segment travel-time stats, coverage report, daily validation.
*Accept:* a reproducible matched dataset exists; coverage by route and hour is reported; discard reasons are documented.

**M4. Models A, B (stats) and C.** Baselines, XGBoost arrival-time model with intervals, segment travel-time statistics with fallback hierarchy, anomaly rules plus Isolation Forest, model cards, models page.
*Accept:* chronological evaluation against both baselines is reported honestly; interval coverage is checked; anomaly false alarms per day are reported.

**M5. Journey planner.** Routing service, candidates, re-ranking, transfer probabilities, presets, Plan and Itinerary screens.
*Accept:* `/plan` returns ranked itineraries with ranges and probabilities; legs without live data are flagged; every number is labelled.

**M6. Alerts and closure-aware planning.** Alert ingestion (available sources plus manual form), inference from Model C, overrides, re-planning, alerts screen, SSE push.
*Accept:* creating a metro-station or road closure changes planner results within seconds, shows removed options and alternatives, and inferred alerts are labelled "possible".

### Tier 2 (should)
**M7. Simulator and calibration.** Trace-driven engine with replay and resample modes, seeded, calibration against real past days, calibration page and badge.
*Accept:* same seed gives identical results; calibration errors reported for each route; routes that fail calibration are flagged and suppressed.

**M8. What-if scenarios.** Road closure, service change and new road, metro closure, accessibility maps, scenario lab and results screens with limits note.
*Accept:* each scenario runs end to end with baseline vs scenario bands and the calibration badge; every output labelled `simulated`.

### Tier 3 (stretch)
**M9. Hold advisor and offline RL.** Rule-based baseline, advisory screen, RL formulation in the simulator, evaluation on held-out real days, promotion gate.
*Accept:* rule baseline works with safety bounds; the learned policy is shown only if it beats the baseline under the gate; otherwise the baseline ships and the report says so.

**M10. Continual learning loop and final evaluation.** Scheduled retraining, drift reports, champion and challenger promotion, shadow evaluation, replay backtest, `docs/EVALUATION.md`, README, accessibility and performance pass.
*Accept:* retraining runs unattended on new data and logs its decisions; the backtest runs from one command; the demo works from a clean start.

Adjust timing to the course deadline. Order within a tier is fixed, and nothing in a higher tier starts before Tier 1 passes.

---

## 18. Risks and mitigations
| Risk | Mitigation |
|---|---|
| Feed access, rate limits or terms restrict use | Audit in M1; archive only what is allowed; record terms |
| Feed covers only part of the fleet | Measure and display coverage; fall back to the schedule where there is no live data |
| `trip_id` mismatches static GTFS | Fallback matching with a `low_confidence` flag; report the share |
| Too little history for training | Start the collector first; label early results preliminary; keep baselines |
| Sparse observations on some segments | Fallback hierarchy, confidence flags, suppress low-confidence what-if outputs |
| Simulator not faithful to reality | Mandatory calibration against real days; display error; suppress failing routes |
| No passenger data | No crowding or ridership claims; random-arrival waiting time; stated limits on every scenario screen |
| No road-traffic data | Report bus and transit effects only; add a real traffic source only if one is obtained and licensed |
| No official alert source with an open feed | Manual entry form plus inference labelled "possible" |
| RL does not beat the rule baseline | Ship the baseline and report it; do not hide the result |
| RL learns artefacts of the simulator | Hard safety bounds, shadow evaluation, advisory only, disclosed limits |
| Live learning degrades silently | Gated retraining only, drift monitoring, rollback |
| Looks like a Google Maps clone | Lead with uncertainty, closure handling, what-if analysis and measured accuracy |
| Scope too large for the semester | Tiers (Section 2.3); do not start Tier 2 before Tier 1 passes |
| Routing service is heavy | Check memory early; fall back to a smaller RAPTOR implementation |
| Glass effects slow the map | No blur over the map; at most two blur layers |
| Collector fails silently | Health endpoint, gap logging, visible status |

---

## 19. Demo story
1. Open the Data screen: days archived, polling health, coverage, calibration summary.
2. Open the live map: live buses, slowdowns, forecast strip.
3. Plan a journey: ranked options with ranges and reliability percentages, every number labelled; switch presets.
4. Open an itinerary: arrival-time range per bus leg, transfer probabilities, "why this ranking".
5. Raise a metro-station closure (manual official alert): the planner removes affected options and shows the best alternatives.
6. Open the Scenario lab: close a road segment; show the baseline vs scenario bands, the calibration badge and the limits note. Add a bus service and show the accessibility change map.
7. Open the Advisory screen for a bus approaching a stop: headway situation, history, hold-or-proceed recommendation with reasons.
8. Open Evaluation: replay backtest, calibration chart, model vs baseline metrics, policy vs baseline results (including where nothing beat the baseline), and the retraining log.

---

## 20. Definition of done
- [ ] The collector has archived real Delhi feed data continuously; health is visible.
- [ ] The matching pipeline produces stop events, run times, headways and dwell and segment statistics with reported coverage.
- [ ] The arrival-time model is evaluated on held-out real days against two baselines (historical median run time and the timetable), with a model card.
- [ ] Anomaly and closure detection run with reported false alarms per day.
- [ ] The live map shows real vehicles with labels and freshness.
- [ ] The planner returns ranked multimodal journeys with arrival ranges and transfer probabilities, and flags legs without live data.
- [ ] A closure alert changes planning results and shows alternatives.
- [ ] The simulator is calibrated against real days, and calibration is displayed with every what-if result (Tier 2).
- [ ] What-if scenarios run with bands and a limits note (Tier 2).
- [ ] The hold advisor works with safety bounds; any learned policy is shown only after beating the baseline (Tier 3).
- [ ] The retraining loop runs with drift reports and gated promotion (Tier 3).
- [ ] No generated input data exists in the app, the database or reported results; every number carries a label.
- [ ] Licences, attribution and data terms are documented and displayed.
- [ ] The visual system matches Section 15 and meets the contrast rules.

---

## 21. Open decisions (record in `docs/DECISIONS.md`)
1. **Simulated experience for RL:** accept the trace-driven simulator as the training environment for the holding policy (this document's choice), or restrict learning to logged real data only (weaker, and cannot test new actions).
2. **Road traffic data:** obtain a real, licensed source (government traffic counts or a licensed provider), or keep the effect analysis limited to buses and transit.
3. Which alert sources are available and permitted (Section 10.1).
4. Collector filter: all routes, selected routes or a bounding box.
5. Routing engine: OpenTripPlanner or a smaller RAPTOR implementation.
6. Whether the feed provides trip updates or occupancy, and how to use them.
7. Optional real datasets: weather, population or land use.
8. Tile provider: OpenFreeMap or self-hosted PMTiles.
9. Origin and destination input: map and stop search only, or add a geocoder.
10. Where the collector and nightly retraining run continuously (a lab machine, a spare laptop or a small VPS).
11. Calibration tolerances and the minimum number of held-out days for the RL promotion gate.
12. Whether OTD (or another real source) offers better timetable data or trip-update predictions; if not, keep the run-time-based approach.

---

## 22. Handoff prompt for AI assistants
> You are implementing MOSAIC v3 from this PRD. The project is greenfield: nothing exists, so start from an empty repository. Never generate or invent input data. Label every number as scheduled, observed, predicted, estimated or simulated, and never use predicted, estimated or simulated values as supervised training labels or report them as observations. Build in milestone order by tier (Section 17), starting with the collector, because archived history cannot be recovered. Keep the Next.js layer thin and the real-time API key server-side only. The simulator is trace-driven: it samples or replays recorded real travel times and must be calibrated against real days before its results are shown. MOSAIC gives advice only and never controls vehicles. Reinforcement learning is offline, bounded and gated by a rule-based baseline; models improve through scheduled, gated retraining, never live weight updates. Treat the published timetable as an estimate, not ground truth (OTD states its stop times assume constant speed): predict actual arrival and run times and measure reliability by headway regularity. Compare every model with its baseline and report honestly, including negative results. Use the design tokens in Section 15 exactly. Before each milestone, restate its acceptance criteria; after it, summarise what passed, what is stubbed and what remains.
