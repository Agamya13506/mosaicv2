# `mosaic-ml` — MOSAIC v3.1 ML & Matching Module

Dedicated Python ML package for **Delhi real-data** transit modeling under `MOSAIC_PRD_v3.md` (v3.1).

## Modules
- `mosaic_ml.contracts`: Provenance labels (`scheduled | observed | predicted | estimated | simulated`) and `assert_observed_only()` guard (Rule 3).
- `mosaic_ml.matching`: Position-to-stop arrival matching, `>24:00:00` GTFS service-day parsing, fallback matching (`low_confidence`), observed headways, and route coverage (§5.4).
- `mosaic_ml.splits`: Chronological train/validation/test splitter with purge gaps and zero time leakage (P3).
- `mosaic_ml.arrival_model`: **Model A** — actual arrival & run-time XGBoost regressor vs. `TimetableBaseline` and `HistoricalMedianBaseline`, empirical $P_{10}/P_{50}/P_{90}$ residual intervals, and honest selection (`recommended_model`).
- `mosaic_ml.segment_model`: **Model B** — empirical segment travel-time quantile model with 4-tier fallback hierarchy (`segment_hour_day` → `segment_all` → `route_hour` → `osm_free_flow`).
- `mosaic_ml.anomaly_model`: **Model C** — rule-based + Isolation Forest anomaly & closure detector using `"behaviour consistent with a disruption"` phrasing (§6.3).
- `mosaic_ml.metrics`: MAE, RMSE, interval coverage, random-arrival expected wait $E[H^2]/(2E[H])$, headway CV, and bunching rate (§6.5).
- `mosaic_ml.registry`: Model persistence (`joblib` + JSON metadata) and Model Card Markdown generator.

## CLI Workflow (once real Delhi data is supplied)
```sh
# 1. Match archived GTFS-RT Parquet against static GTFS
mosaic-ml match --positions data/raw/vehicle_positions/ --gtfs-dir data/raw/gtfs_static/ --out data/processed/

# 2. Train & evaluate Model A (arrival & run time)
mosaic-ml train-arrival --stop-events data/processed/stop_events.parquet

# 3. Build Model B (segment travel-time stats)
mosaic-ml train-segments --stop-events data/processed/stop_events.parquet

# 4. Fit Model C (anomaly detection)
mosaic-ml train-anomaly --telemetry data/processed/telemetry.parquet
```

