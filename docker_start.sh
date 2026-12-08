#!/bin/sh
# docker_start.sh — start nginx, FastAPI, nse-bse-api sidecar, then Streamlit

set -m  # enable job control so background processes are tracked

# 1. Start nginx
echo "[start] Starting nginx..."
nginx
echo "[start] nginx started"

# 2. Start the nse-bse-api Node.js sidecar (best-effort)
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

# 3. Start FastAPI on port 8000
echo "[start] Starting FastAPI on port 8000..."
uvicorn findata.api.app:app \
    --host 127.0.0.1 \
    --port 8000 \
    --workers 1 \
    --log-level info &
FASTAPI_PID=$!

# Wait up to 15s for FastAPI to be ready
for i in $(seq 1 15); do
    if curl -sf "http://127.0.0.1:8000/api/health" > /dev/null 2>&1; then
        echo "[start] FastAPI healthy after ${i}s"
        break
    fi
    sleep 1
done

# 4. Start Streamlit on port 8501 (foreground — keeps the container alive)
echo "[start] Starting Streamlit on port 8501..."
exec streamlit run /app/app.py \
    --server.port=8501 \
    --server.address=127.0.0.1 \
    --server.headless=true \
    --browser.gatherUsageStats=false
