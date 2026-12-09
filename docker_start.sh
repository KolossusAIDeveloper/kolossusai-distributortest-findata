#!/bin/sh
# docker_start.sh — start FastAPI + Streamlit, then nginx as the front door

set -m  # enable job control so background processes are tracked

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

# 2. Start FastAPI on port 8000
echo "[start] Starting FastAPI on port 8000..."
uvicorn findata.api.app:app \
    --host 127.0.0.1 \
    --port 8000 \
    --workers 1 \
    --log-level info &
FASTAPI_PID=$!

# Wait up to 20s for FastAPI to be ready
for i in $(seq 1 20); do
    if curl -sf "http://127.0.0.1:8000/api/health" > /dev/null 2>&1; then
        echo "[start] FastAPI healthy after ${i}s"
        break
    fi
    sleep 1
done

# 3. Start Streamlit on port 8501 in background
echo "[start] Starting Streamlit on port 8501..."
streamlit run /app/app.py \
    --server.port=8501 \
    --server.address=127.0.0.1 \
    --server.headless=true \
    --browser.gatherUsageStats=false &
STREAMLIT_PID=$!

# Wait up to 60s for Streamlit to be ready before nginx starts serving
echo "[start] Waiting for Streamlit to be ready..."
for i in $(seq 1 60); do
    if curl -sf "http://127.0.0.1:8501/_stcore/health" > /dev/null 2>&1; then
        echo "[start] Streamlit healthy after ${i}s"
        break
    fi
    sleep 1
done

# 4. Start nginx AFTER Streamlit is up — nginx is the front door on port 80
echo "[start] Starting nginx on port 80..."
nginx

echo "[start] All services running. nginx(80) → Streamlit(8501) + FastAPI(8000)"

# Keep container alive — wait for Streamlit (foreground process)
wait $STREAMLIT_PID
