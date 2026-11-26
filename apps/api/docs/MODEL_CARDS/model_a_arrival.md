# Model Card: model_a_arrival (`v_20261126T183558Z`)

**Generated:** 2026-11-26T18:35:58.094254+00:00
**Training source policy:** `observed` real Delhi transit records only (PRD v3.1 Rule 3)

## Data Window & Counts
- **Window:** 2026-11-26 07:00:00+00:00 -> 2026-11-26 08:52:00+00:00
- **Coverage:** Promoted via continual gate (1 day(s)).

```json
{
  "train": 13,
  "validation": 2,
  "test": 4
}
```

## Evaluation vs Baselines (Chronological Holdout)
```json
{
  "timetable": {
    "mae_s": 400.0,
    "rmse_s": 400.24992192379
  },
  "historical_median": {
    "mae_s": 10.0,
    "rmse_s": 12.24744871391589
  },
  "xgboost": {
    "mae_s": 10.270614624023438,
    "rmse_s": 15.853884576615508
  },
  "interval_coverage_80pct": 0.0,
  "validation_mae_s": {
    "historical_median": 25.0,
    "xgboost": 5.553253173828125
  },
  "beats_median_baseline": false,
  "selected_on_validation": "xgboost",
  "recommended_model": "xgboost",
  "split_counts": {
    "train": 13,
    "validation": 2,
    "test": 4
  },
  "train_end_utc": "2026-11-26T08:12:00+00:00",
  "validation_end_utc": "2026-11-26T08:28:00+00:00",
  "feature_names": [
    "distance_remaining_m",
    "stop_seq",
    "stops_remaining",
    "hour_of_day",
    "day_of_week",
    "is_weekend",
    "is_holiday",
    "current_speed_kmh",
    "recent_speed_kmh",
    "time_since_last_stop_s",
    "prev_segment_run_time_s",
    "recent_headway_s",
    "hist_median_remaining_s",
    "rain_mm"
  ]
}
```

## Limitations & Disclosures
- Trained on 1 service day(s).
