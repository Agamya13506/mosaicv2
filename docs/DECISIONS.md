# Implementation decisions

- User approved building the application now with Groq instead of trained ML (2026-11-13). Paper designs supply visual direction.
- Thin Next.js client, FastAPI business logic; no API keys in browser code.
- Groq demand estimates are synthetic, unvalidated LLM outputs. Speculative ranges are not statistical confidence intervals. No ML evaluation claims.
- The provider is created by `get_provider()` in `apps/api/app/main.py`. Team implementations should preserve route IDs, nonnegative values and ordered bounds. Later route through the ML provider first and use Groq only on explicit provider failure, with output provenance preserved.
- Local SQLite persistence permits running without PostGIS. PostgreSQL/PostGIS migrations, GTFS imports, jobs/SSE, OR-Tools, calibrated simulation, equity evaluation and trained models remain follow-up work. This is a working prototype, not completed PRD milestones M0–M6.
- Scenario comparisons calculate static/reactive queue metrics in Python using common seeds. Forecast optimization strategies are deliberately absent until implemented. Fleet counts are validated. Capacity violations mean departures leaving queued passengers (capacity pressure), not onboard overload.
- Simplifications: independent route queues, 60 seats per departure, fixed cycle times, 180-minute horizon. Unserved passengers have censored waits; no claim of real-world accuracy. Road closures slow the stadium route for the entire horizon; fleet shortages apply to the entire horizon. Temporal disruption windows and transfers are deferred.

- 2026-11-24. The Delhi v3.1 frontend opens at the root with an anonymous, map-first workspace. Local preferences can be explored before services are connected. An attributed OpenStreetMap embed supplies street context only. Transit overlays and analytical outputs require verified sources. The earlier SQLite/Groq prototype remains independently accessible at /prototype.

## Delhi evidence integration · 26 November 2026

Keep the water landing page at / and the map at /map. Connect Coverage and Models first using validated read-only REST snapshots. Use the timestamp of the last successful poll for freshness and mark the observation stale after two minutes. Keep the last response visible if a refresh fails.

Before enabling the horizon controls, implement and evaluate distinct horizon-specific predictions. The current forecast handler computes one aggregate over archived segments and echoes the requested horizon. Before displaying bunching as a route metric, replace the fixed scheduled-headway default with dated route-specific schedule evidence or return unknown.

## Foundation acceptance · 26 November 2026

Compose exposes the existing Delhi Parquet archive and model artifacts read-only to the API. The collector writes to the raw archive. PostgreSQL 16 with PostGIS has a separate internal service and durable volume. SQLite remains scoped to prototype records. Track the database import and routing service separately in the [PRD acceptance review](PRD_STATUS.md).

Store supplied static Delhi snapshots under data/raw/static_snapshots by feed and SHA-256. Record archive receipt time. Original download time stays unknown for previously supplied files.

## Delhi homepage conditions

The homepage requests current values for a fixed central Delhi location from Open-Meteo's public weather and air-quality endpoints. The browser refreshes the feeds independently every 15 minutes. Label model temperature and humidity as Predicted and the US AQI calculated from CAMS data as Estimated. Include source timestamps in Delhi time, and mark retained readings stale after an hour. These display values do not enter the transit archive or training pipeline. [Weather API](https://open-meteo.com/en/docs) · [Air Quality API](https://open-meteo.com/en/docs/air-quality-api) · [API terms](https://open-meteo.com/en/terms)
