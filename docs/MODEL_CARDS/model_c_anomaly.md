# Model Card: model_c_anomaly (`preliminary_v1`)

**Generated:** 2026-11-26T09:59:45.224347+00:00
**Training source policy:** `observed` real Delhi transit records only (PRD v3.1 Rule 3)

## Data Window & Counts
- **Window:** 2026-11-26 08:03:09+00:00 -> 2026-11-26 09:56:15.827778101+00:00
- **Coverage:** Preliminary model trained on 1 service day(s); PRD §5.3 targets 3-4 weeks for production evaluation.

```json
{
  "telemetry_rows": 642454,
  "flagged_rows": 180321
}
```

## Evaluation vs Baselines (Chronological Holdout)
```json
{
  "rule_flagged_rows": 176012,
  "ml_flagged_rows": 19274,
  "flagged_per_day": 180321.0
}
```

## Limitations & Disclosures
- Preliminary model trained on 1 service day(s); PRD §5.3 targets 3-4 weeks for production evaluation.
- No official OTD ServiceAlerts.pb feed; flagged events require manual verification.
