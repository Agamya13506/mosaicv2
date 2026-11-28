"""MOSAIC prototype API. Run from apps/api with uvicorn app.main:app."""
import json
import math
import os
import random
import sqlite3
import statistics
import uuid
from datetime import datetime, timezone
from enum import IntEnum
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.v3_full_router import full_router
from app.v3_router import load_registry_summary, router as v3_router

app = FastAPI(title="MOSAIC", version="0.1.0")
app.include_router(v3_router)
app.include_router(full_router)
origins = {value.strip().rstrip("/") for value in
           os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if value.strip()}
# The local preview and dev scripts use different spellings of the loopback host.
for origin in tuple(origins):
    url = urlsplit(origin)
    if url.hostname in {"localhost", "127.0.0.1", "::1"}:
        port = f":{url.port}" if url.port else ""
        origins.update(f"{url.scheme}://{host}{port}" for host in ("localhost", "127.0.0.1", "[::1]"))

# Allow all Vercel preview deployments (mosaicv2-<hash>-agamya-singh-chauhans-projects.vercel.app)
# so friends who open a preview link don't hit CORS errors. The Vercel same-origin proxy means the
# browser never calls this API directly in production, but tunnels and local dev do — so we still
# need CORS to allow them. The regex is intentionally scoped to *.vercel.app to avoid being too broad.
origin_regex = os.getenv(
    "CORS_ORIGIN_REGEX",
    r"https://mosaicv2[\w-]*\.vercel\.app"
)

app.add_middleware(CORSMiddleware,
                   allow_origins=sorted(origins),
                   allow_origin_regex=origin_regex,
                   allow_methods=["GET", "POST"],
                   allow_headers=["Content-Type", "X-Admin-Token"])
DB = os.getenv("MOSAIC_DB", "./mosaic.db")

def connect():
    db = sqlite3.connect(DB)
    db.execute("CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, kind TEXT, payload TEXT)")
    return db

def save(key, kind, value):
    with connect() as db:
        db.execute("INSERT OR REPLACE INTO records VALUES (?, ?, ?)", (key, kind, json.dumps(value)))
    return value

def get(key):
    with connect() as db:
        row = db.execute("SELECT payload FROM records WHERE id=?", (key,)).fetchone()
    if not row:
        raise HTTPException(404, "Record not found")
    return json.loads(row[0])

def records(kind):
    with connect() as db:
        return [json.loads(r[0]) for r in db.execute("SELECT payload FROM records WHERE kind=? ORDER BY rowid DESC", (kind,))]

def provenance(kind, source):
    return {"source_type": kind, "source_id": source, "generated_at": datetime.now(timezone.utc).isoformat()}

def provider():
    return {"name": "groq", "configured": bool(os.getenv("GROQ_API_KEY")), "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")}

class GroqProvider:
    """Replace through get_provider(); preserve the validated output contract."""
    async def generate(self, task, context):
        if not provider()["configured"]:
            raise HTTPException(503, "Groq is not configured. Set GROQ_API_KEY on the API server and restart it.")
        try:
            async with httpx.AsyncClient(timeout=35) as client:
                response = await client.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]}, json={"model": provider()["model"], "temperature": 0.2, "response_format": {"type": "json_object"}, "messages": [{"role": "system", "content": "You assist a synthetic transit prototype. Return JSON only. Never claim observed data, validated ML, real-world efficacy or direct control. " + task}, {"role": "user", "content": json.dumps(context)}], "max_completion_tokens": 1800})
                response.raise_for_status()
                return json.loads(response.json()["choices"][0]["message"]["content"])
        except (httpx.HTTPError, ValueError, KeyError, IndexError):
            raise HTTPException(502, "Groq request failed or returned invalid data. Check the server's model setting, key and provider availability.") from None

def get_provider():
    return GroqProvider()

@app.get("/api/v1/health")
def health():
    if os.getenv("PGHOST"):
        import psycopg
        try:
            with psycopg.connect(connect_timeout=3) as transit:
                transit.execute("SELECT PostGIS_Version()").fetchone()
        except psycopg.Error:
            raise HTTPException(503, "Transit database unavailable") from None
    with connect() as db:
        db.execute("SELECT 1")
    return {"status": "ok", "provider": provider()}

@app.post("/api/v1/networks/demo")
def demo():
    stops = [{"id": f"s{i}", "name": ("Central interchange" if i == 24 else f"Demo stop {i+1:02d}"), "lat": 28.58 + (i // 10) * .012, "lon": 77.16 + (i % 10) * .012} for i in range(60)]
    routes = [{"id": f"r{i}", "name": name, "stops": stops[i*10:(i+1)*10], "buses": 4, "cycle_min": 60 + i * 6, "base_demand": 35 + i * 8} for i, name in enumerate(["North corridor", "Market loop", "Central interchange", "Stadium connector", "University link", "River corridor"])]
    for route in routes:
        if stops[24] not in route["stops"]:
            route["stops"].insert(5, stops[24])
    save("network", "network", {"id": "demo", "name": "Delhi demo network", "source_type": "synthetic", "source_id": "demo_network_v1", "routes": routes, "stops": stops, "vehicles": 24, "provenance": provenance("synthetic", "demo_network_v1")})
    return dashboard()

@app.get("/api/v1/dashboard")
def dashboard():
    networks = records("network")
    return {"network": networks[0] if networks else None, "scenarios": records("scenario"), "provider": provider()}

class Estimate(BaseModel):
    route_id: str
    value: float = Field(ge=0, le=5000, allow_inf_nan=False)
    lower: float = Field(ge=0, le=5000, allow_inf_nan=False)
    upper: float = Field(ge=0, le=5000, allow_inf_nan=False)

class ForecastHorizon(IntEnum):
    SHORT = 15
    STANDARD = 30
    LONG = 60

@app.get("/api/v1/forecasts")
async def forecasts(horizon: ForecastHorizon = ForecastHorizon.STANDARD):
    network = get("network")
    output = await get_provider().generate('Return {"items":[{"route_id":string,"value":number,"lower":number,"upper":number}]} with exactly one row per route. Estimate boardings in the requested horizon from base_demand per 15 minutes. Bounds are speculative ranges, not calibrated confidence intervals.', {"routes": network["routes"], "horizon_min": horizon})
    try:
        rows = [Estimate.model_validate(x) for x in output["items"]]
        assert len(rows) == 6 and {r.route_id for r in rows} == {r["id"] for r in network["routes"]}
        assert all(r.lower <= r.value <= r.upper for r in rows)
    except (ValueError, KeyError, TypeError, AssertionError):
        raise HTTPException(502, "Groq estimates failed validation. Please retry.") from None
    names = {r["id"]: r["name"] for r in network["routes"]}
    return {"items": [{**r.model_dump(), "route_name": names[r.route_id], "label": "Unvalidated LLM estimate", "provenance": provenance("synthetic", "groq:" + provider()["model"])} for r in rows], "provider": provider(), "warning": "Groq-generated estimates on synthetic inputs. Ranges are speculative; no trained ML model or accuracy evaluation exists."}

class Scenario(BaseModel):
    name: str = Field(default="Evening disruption", min_length=1, max_length=100)
    template: Literal["road_closure", "demand_surge", "fleet_shortage"]
    multiplier: float = Field(default=2.5, ge=1, le=5)
    duration: int = Field(default=90, ge=15, le=240)
    n_seeds: int = Field(default=20, ge=2, le=30)

@app.post("/api/v1/scenarios")
def create_scenario(spec: Scenario):
    get("network")
    sid = str(uuid.uuid4())
    return save(sid, "scenario", {**spec.model_dump(), "id": sid, "status": "created", "created_at": datetime.now(timezone.utc).isoformat(), "provenance": provenance("synthetic", sid)})

def simulate(network, spec, allocation, seed):
    rng = random.Random(seed)
    waits, violations, cost = [], 0, 0
    for i, route in enumerate(network["routes"]):
        queue = []
        buses = allocation[i]
        cycle = route["cycle_min"] * (1.4 if spec["template"] == "road_closure" and i == 3 else 1)
        headway = max(1, round(cycle / buses))
        cost += buses * 180 * 12
        for minute in range(180):
            surge = spec["multiplier"] if spec["template"] == "demand_surge" and i == 3 and minute < spec["duration"] else 1
            rate = route["base_demand"] / 15 * surge
            # Poisson arrivals via Knuth's exact sampler.
            limit, product, count = math.exp(-rate), 1.0, -1
            while product > limit:
                count += 1
                product *= rng.random()
            queue.extend([minute] * count)
            if minute % headway == 0:
                boarded = queue[:60]
                waits.extend(minute - arrival for arrival in boarded)
                queue = queue[60:]
                violations += int(bool(queue))
        waits.extend(180 - arrival for arrival in queue)
    return statistics.mean(waits) if waits else 0, sorted(waits)[int(.95*(len(waits)-1))] if waits else 0, cost, violations

@app.post("/api/v1/scenarios/{sid}/run")
async def run(sid: str):
    spec, network = get(sid), get("network")
    available = 20 if spec["template"] == "fleet_shortage" else 24
    base = [4] * 6 if available == 24 else [3, 3, 3, 4, 3, 4]
    candidate = base.copy()
    if spec["template"] != "fleet_shortage":
        candidate[0] -= 1
        candidate[4] -= 1
        candidate[3] += 2
    strategies = []
    for name, allocation in [("static", base), ("reactive", candidate)]:
        assert sum(allocation) <= available and min(allocation) >= 2
        runs = [simulate(network, spec, allocation, seed) for seed in range(spec["n_seeds"])]
        means = sorted(x[0] for x in runs)
        strategies.append({"strategy": name, "mean_wait": round(statistics.mean(means), 2), "p95_wait": round(statistics.mean(x[1] for x in runs), 2), "cost": runs[0][2], "capacity_violations": round(statistics.mean(x[3] for x in runs), 1), "lower": round(means[int(.05*(len(means)-1))], 2), "upper": round(means[math.ceil(.95*(len(means)-1))], 2), "allocation": allocation})
    chosen = min(strategies, key=lambda x: x["mean_wait"])
    summary = f"{chosen['strategy'].title()} has the lowest mean wait in this simplified simulation."
    warning = None
    if provider()["configured"]:
        try:
            explanation = await get_provider().generate('Return {"summary":string}. Explain only supplied comparison results. Do not invent numbers or causes.', {"scenario": spec, "strategies": strategies})
            if isinstance(explanation.get("summary"), str):
                summary = explanation["summary"][:2000]
        except HTTPException as error:
            warning = error.detail
    else:
        warning = "Groq explanation unavailable until GROQ_API_KEY is configured."
    result = {"id": sid, "strategies": strategies, "n_seeds": spec["n_seeds"], "warning": warning, "provenance": provenance("simulated", sid), "recommendation": {"strategy": chosen["strategy"], "summary": summary, "assumptions": ["Synthetic arrivals; 60 seats per departure; 180-minute horizon", "Simplified route queues, not a calibrated digital twin", "Only static and reactive candidates are implemented"], "tradeoffs": ["Reallocation can increase waits on donor routes", "Waiting passengers remaining at horizon are censored"], "equity": "Not evaluated — zone-level equity validation is pending.", "disclaimer": "Recommendation only. No actions are sent to real vehicles or signals."}, "review": {"status": "pending", "note": ""}}
    spec["status"] = "completed"
    save(sid, "scenario", spec)
    return save("result:" + sid, "result", result)

@app.get("/api/v1/scenarios/{sid}/results")
def results(sid: str):
    return get("result:" + sid)

class Review(BaseModel):
    status: Literal["accepted", "rejected"]
    note: str = Field(default="", max_length=2000)

@app.post("/api/v1/recommendations/{sid}/review")
def review(sid: str, body: Review):
    result = get("result:" + sid)
    result["review"] = {**body.model_dump(), "reviewed_at": datetime.now(timezone.utc).isoformat()}
    return save("result:" + sid, "result", result)

@app.get("/api/v1/models")
def models():
    summary = load_registry_summary()
    if summary is None:
        return {"items": [], "provider": provider()}
    return {
        "items": [
            {"name": name, "version": summary["version"], "preliminary": summary.get("preliminary", True), "metrics": metrics}
            for name, metrics in summary.get("models", {}).items()
        ],
        "summary": summary,
        "provider": provider(),
    }

@app.get("/api/v1/data-sources")
def sources():
    ns = records("network")
    return {"items": [{"name": "Generated demo network", "source_type": "synthetic", "source_id": "demo_network_v1", "count": len(ns[0]["stops"]), "freshness": "Generated locally", "license": "Project-generated synthetic data"}] if ns else []}
