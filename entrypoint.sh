#!/bin/sh
# entrypoint.sh — start nse-bse-api sidecar, FastAPI, then Streamlit
# NOTE: no "set -e" — Streamlit must start even if Node or FastAPI fails

# Start the nse-bse-api Node.js sidecar in the background (best-effort)
NSE_BSE_PORT="${NSE_BSE_SERVICE_PORT:-3100}"
echo "[entrypoint] Starting nse-bse-api service on port ${NSE_BSE_PORT}..."
cd /app/nse_bse_service && node index.js &
NODE_PID=$!
echo "[entrypoint] nse-bse-api PID: $NODE_PID"

# Give Node a moment to start (non-blocking)
sleep 2

if curl -sf "http://localhost:${NSE_BSE_PORT}/health" > /dev/null 2>&1; then
    echo "[entrypoint] nse-bse-api is healthy"
else
    echo "[entrypoint] WARNING: nse-bse-api not responding yet — Python will use stub mode"
fi

# Start the FastAPI REST API in the background on port 8000
echo "[entrypoint] Starting FastAPI REST API on port 8000..."
cd /app
uvicorn findata.api.app:app \
    --host 0.0.0.0 \
    --port 8000 \
    --workers 1 \
    --log-level info &
FASTAPI_PID=$!
echo "[entrypoint] FastAPI PID: $FASTAPI_PID"

# Give FastAPI a moment to bind
sleep 2

if curl -sf "http://localhost:8000/api/health" > /dev/null 2>&1; then
    echo "[entrypoint] FastAPI REST API is healthy"
else
    echo "[entrypoint] WARNING: FastAPI not ready yet (may still be starting)"
fi

# Always start Streamlit last — exec replaces this shell
cd /app
echo "[entrypoint] Starting Streamlit on port 8501..."
exec streamlit run app.py \
    --server.port=8501 \
    --server.address=0.0.0.0 \
    --server.headless=true \
    --server.enableCORS=false \
    --server.enableXsrfProtection=false \
    --browser.gatherUsageStats=false
