# MOSAIC

MOSAIC explores Delhi bus and metro service using archived vehicle observations and static schedules. Coverage, Models and Reliability read the Delhi REST API. See the [v3.1 acceptance review](docs/PRD_STATUS.md) for implementation status.

## Run locally

Use Node 20.9+ and Python 3.12+. From the repository root:

```sh
test -f .env || cp .env.example .env
python3 -m venv .venv
.venv/bin/pip install -r apps/api/requirements.txt
cd apps/web
npm install
cd ../..
make api
```

In another terminal run `make web`, then open http://localhost:3000. The optional Groq configuration applies to the legacy prototype. Keep the key out of chat, source control and `NEXT_PUBLIC_*` variables. `GROQ_MODEL` is configurable; the default is `llama-3.3-70b-versatile`. Browser API requests use `http://localhost:8000/api/v1` by default; set `NEXT_PUBLIC_API_URL` in `apps/web/.env.local` to change it.

For Docker, see the Delhi development stack below.

## Legacy prototype at /prototype

Generate the demo network, inspect its routes and stops, request provisional Groq demand estimates, create three disruption types, compare static and reactive allocations using seeded Python queue simulation, inspect saved results, and record accept/reject decisions. SQLite stores local records between restarts. FastAPI API documentation: http://localhost:8000/docs.

Without a Groq key, the network and scenario calculations still work. Forecast requests return an explicit configuration error; scenario explanations fall back to a summary derived from computed metrics. No provider failure silently becomes a successful forecast.

### Prototype scope

All network data is synthetic. Groq estimates are unvalidated language-model outputs; their ranges are speculative, not calibrated confidence intervals. Scenario results are simulated and use a simplified queue model. Nothing controls real vehicles. The schematic map is not a geographic basemap.

The Delhi application has its own archive and preliminary model registry. See `docs/DECISIONS.md` for the temporary architecture.

### Prototype provider integration

The provider boundary is `get_provider()` / `GroqProvider.generate()` in `apps/api/app/main.py`. Replace demand inference with your team's model through this boundary, validating every result against `Estimate`. Preserve output provenance and explicitly disclose fallback use. Keep all inference in Python. Do not import ML into the Next.js layer.

## Checks

```sh
make test
```

Backend tests cover missing configuration, provider validation, deterministic scenarios, fleet feasibility and saved review decisions. The web production build checks TypeScript and route compilation.

### Delhi development stack

Compose defines the web, API, PostGIS and a collector. Set a private
`MOSAIC_POSTGRES_PASSWORD` in the root .env for database initialization.
The collector uses the server-side OTD configuration. Run a single collector
against an archive directory. Stop any standalone collector before starting
the Compose collector, or use `docker compose up --build db api web` to
continue using a standalone worker. The API reads local data/ and artifacts/
mounts. Its health check verifies PostGIS when PGHOST is configured.
The Delhi analytics handlers still read Parquet. The legacy prototype uses
its separate SQLite volume.
