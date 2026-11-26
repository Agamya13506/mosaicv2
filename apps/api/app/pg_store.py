"""PostgreSQL + PostGIS schema initialization and dual-mode persistence helper (M0/M2)."""

from __future__ import annotations

import json
import os
import sqlite3
from typing import Any

POSTGIS_SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS postgis;
DO $$ BEGIN
  CREATE TYPE source_type AS ENUM ('scheduled','observed','predicted','estimated','simulated');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

CREATE TABLE IF NOT EXISTS v3_state (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  payload JSONB NOT NULL,
  updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS stop_geo (
  stop_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  mode TEXT NOT NULL,
  location geography(Point, 4326),
  source_type source_type NOT NULL DEFAULT 'scheduled'
);
CREATE INDEX IF NOT EXISTS idx_stop_geo_loc ON stop_geo USING GIST(location);
"""


def postgres_configured() -> bool:
    return bool(os.getenv("PGHOST") and os.getenv("PGDATABASE") and os.getenv("PGUSER"))


def ensure_postgis_schema() -> bool:
    """Initialize PostGIS v3 tables if PostgreSQL environment variables are configured."""
    if not postgres_configured():
        return False
    import psycopg

    conn_str = (
        f"host={os.environ['PGHOST']} dbname={os.environ['PGDATABASE']} "
        f"user={os.environ['PGUSER']} password={os.getenv('PGPASSWORD', '')}"
    )
    with psycopg.connect(conn_str, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(POSTGIS_SCHEMA_SQL)
    return True


def state_save(key: str, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Save JSON state to PostGIS `v3_state` when configured, else SQLite `v3_state`."""
    if postgres_configured():
        try:
            import psycopg

            ensure_postgis_schema()
            conn_str = (
                f"host={os.environ['PGHOST']} dbname={os.environ['PGDATABASE']} "
                f"user={os.environ['PGUSER']} password={os.getenv('PGPASSWORD', '')}"
            )
            with psycopg.connect(conn_str, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO v3_state (id, kind, payload) VALUES (%s, %s, %s::jsonb) "
                        "ON CONFLICT (id) DO UPDATE SET kind = EXCLUDED.kind, payload = EXCLUDED.payload, updated_at = now()",
                        (key, kind, json.dumps(payload)),
                    )
            return payload
        except Exception:
            pass

    db_path = os.getenv("MOSAIC_DB", "./mosaic.db")
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS v3_state (id TEXT PRIMARY KEY, kind TEXT, payload TEXT)")
        conn.execute("INSERT OR REPLACE INTO v3_state VALUES (?, ?, ?)", (key, kind, json.dumps(payload)))
    return payload

