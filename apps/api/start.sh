#!/bin/sh
set -e

mkdir -p "${MOSAIC_DATA_DIR:-/srv/mosaic/data}" "${ARTIFACTS_DIR:-/srv/mosaic/artifacts}"

if [ "${MOSAIC_ENABLE_COLLECTOR:-false}" = "true" ] && [ -n "${OTD_API_KEY:-}" ]; then
  echo "Starting background Delhi OTD collector (30s interval)..."
  python -m mosaic_collector --interval 30 &
fi

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
