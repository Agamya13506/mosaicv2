# Model Card: model_a_arrival (`preliminary_v1`)

**Generated:** 2026-11-26T09:58:27.905639+00:00
**Training source policy:** `observed` real Delhi transit records only (PRD v3.1 Rule 3)

## Data Window & Counts
- **Window:** 2026-11-26 08:03:09+00:00 -> 2026-11-26 09:56:15.827778101+00:00
- **Coverage:** Matched 4989/14172 live trips. Preliminary model trained on 1 service day(s); PRD §5.3 targets 3-4 weeks for production evaluation.

```json
{
  "train": 56602,
  "validation": 13062,
  "test": 17416
}
```

## Evaluation vs Baselines (Chronological Holdout)
```json
{
  "timetable": {
    "mae_s": 50.174915134769876,
    "rmse_s": 82.5289315808916
  },
  "historical_median": {
    "mae_s": 64.09804609602041,
    "rmse_s": 201.1756938193994
  },
  "xgboost": {
    "mae_s": 57.32811077714923,
    "rmse_s": 152.90336412163163
  },
  "interval_coverage_80pct": 0.7207740009186955,
  "validation_mae_s": {
    "historical_median": 58.656852156138314,
    "xgboost": 56.15642677559277
  },
  "beats_median_baseline": true,
  "selected_on_validation": "xgboost",
  "recommended_model": "xgboost",
  "split_counts": {
    "train": 56602,
    "validation": 13062,
    "test": 17416
  },
  "train_end_utc": "2026-11-26T09:24:42.695729733+00:00",
  "validation_end_utc": "2026-11-26T09:37:15.585544109+00:00",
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
- Preliminary model trained on 1 service day(s); PRD §5.3 targets 3-4 weeks for production evaluation.
- OTD live trip_ids differ from Mobility Database static trip_ids; fallback matches flagged low_confidence.
- Recommended model: xgboost (beats_median_baseline=True).
