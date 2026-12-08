#!/bin/sh
# entrypoint.sh — start nse-bse-api sidecar then Streamlit

set -e

# Start the nse-bse-api Node.js sidecar in the background
echo "[entrypoint] Starting nse-bse-api service on port ${NSE_BSE_SERVICE_PORT:-3100}..."
cd /app/nse_bse_service
NSE_BSE_SERVICE_PORT=${NSE_BSE_SERVICE_PORT:-3100} node index.js &
NSE_BSE_PID=$!
echo "[entrypoint] nse-bse-api service PID: $NSE_BSE_PID"

# Give Node a moment to start
sleep 3

# Health-check the sidecar (non-fatal — Python stub mode handles unavailability)
if curl -sf "http://localhost:${NSE_BSE_SERVICE_PORT:-3100}/health" > /dev/null 2>&1; then
    echo "[entrypoint] nse-bse-api service is healthy"
else
    echo "[entrypoint] WARNING: nse-bse-api service not responding yet — Python app will use stub mode"
fi

# Start Streamlit
cd /app
echo "[entrypoint] Starting Streamlit on port 8501..."
exec streamlit run app.py \
    --server.port=8501 \
    --server.address=0.0.0.0 \
    --server.headless=true \
    --browser.gatherUsageStats=false
