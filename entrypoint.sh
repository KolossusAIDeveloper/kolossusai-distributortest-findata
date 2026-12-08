#!/bin/sh
# entrypoint.sh — start nse-bse-api sidecar then Streamlit
# NOTE: no "set -e" — Streamlit must start even if Node fails

# Start the nse-bse-api Node.js sidecar in the background (best-effort)
NSE_BSE_PORT="${NSE_BSE_SERVICE_PORT:-3100}"
echo "[entrypoint] Starting nse-bse-api service on port ${NSE_BSE_PORT}..."
cd /app/nse_bse_service && node index.js &
NODE_PID=$!
echo "[entrypoint] nse-bse-api PID: $NODE_PID"

# Give Node a moment to start (non-blocking — Python stub mode handles unavailability)
sleep 2

# Non-fatal health check
if curl -sf "http://localhost:${NSE_BSE_PORT}/health" > /dev/null 2>&1; then
    echo "[entrypoint] nse-bse-api is healthy"
else
    echo "[entrypoint] WARNING: nse-bse-api not responding yet — Python will use stub mode"
fi

# Always start Streamlit (must come last — exec replaces this shell)
cd /app
echo "[entrypoint] Starting Streamlit on port 8501..."
exec streamlit run app.py \
    --server.port=8501 \
    --server.address=0.0.0.0 \
    --server.headless=true \
    --browser.gatherUsageStats=false
