#!/bin/sh
# docker_start.sh — start FastAPI background + Streamlit foreground on 8501
# NO nginx — Streamlit is exposed directly on port 8501

set -m

# Ensure the app root is always on PYTHONPATH so every page can import findata.*
export PYTHONPATH="/app:${PYTHONPATH}"

# 1. Start the nse-bse-api Node.js sidecar (best-effort)
NSE_BSE_PORT="${NSE_BSE_SERVICE_PORT:-3100}"
if [ -f /app/nse_bse_service/index.js ]; then
    echo "[start] Starting nse-bse-api on port ${NSE_BSE_PORT}..."
    cd /app/nse_bse_service && node index.js &
    sleep 2
    if curl -sf "http://localhost:${NSE_BSE_PORT}/health" > /dev/null 2>&1; then
        echo "[start] nse-bse-api healthy"
    else
        echo "[start] WARNING: nse-bse-api not ready — Python will use stub mode"
    fi
    cd /app
fi

# 2. Start FastAPI on port 8000 (background, best-effort, internal only)
echo "[start] Starting FastAPI on port 8000..."
uvicorn findata.api.app:app \
    --host 127.0.0.1 \
    --port 8000 \
    --workers 1 \
    --log-level info &

# Wait up to 15s for FastAPI
for i in $(seq 1 15); do
    if curl -sf "http://127.0.0.1:8000/api/health" > /dev/null 2>&1; then
        echo "[start] FastAPI healthy after ${i}s"
        break
    fi
    sleep 1
done

# 3. Start Streamlit FOREGROUND on port 8501 — this is PID 1 / the main process
echo "[start] Starting Streamlit on port 8501 (foreground)..."
exec streamlit run /app/app.py \
    --server.port=8501 \
    --server.address=0.0.0.0 \
    --server.headless=true \
    --server.enableCORS=false \
    --server.enableXsrfProtection=false \
    --browser.gatherUsageStats=false \
    --server.maxUploadSize=10
