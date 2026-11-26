# Model Card: model_b_segment_stats (`preliminary_v1`)

**Generated:** 2026-11-26T09:58:30.298041+00:00
**Training source policy:** `observed` real Delhi transit records only (PRD v3.1 Rule 3)

## Data Window & Counts
- **Window:** 2026-11-26 08:03:09+00:00 -> 2026-11-26 09:56:15.827778101+00:00
- **Coverage:** Preliminary model trained on 1 service day(s); PRD §5.3 targets 3-4 weeks for production evaluation.

```json
{
  "segment_hour_day_buckets": 9582,
  "segments": 9582
}
```

## Evaluation vs Baselines (Chronological Holdout)
```json
{
  "buckets": 9582,
  "segments": 9582
}
```

## Limitations & Disclosures
- Preliminary model trained on 1 service day(s); PRD §5.3 targets 3-4 weeks for production evaluation.
- Sparse segments fall back to route-hour or OSM free-flow estimates (low_confidence).
