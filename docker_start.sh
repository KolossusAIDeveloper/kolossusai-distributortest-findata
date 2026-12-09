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

# 2. Start FastAPI on port 8000 (best-effort — API is optional)
echo "[start] Starting FastAPI on port 8000..."
uvicorn findata.api.app:app \
    --host 127.0.0.1 \
    --port 8000 \
    --workers 1 \
    --log-level info &
FASTAPI_PID=$!

# Wait up to 30s for FastAPI (non-blocking — Streamlit starts regardless)
for i in $(seq 1 30); do
    if curl -sf "http://127.0.0.1:8000/api/health" > /dev/null 2>&1; then
        echo "[start] FastAPI healthy after ${i}s"
        break
    fi
    sleep 1
done

# 3. Start nginx immediately on port 80 — returns 502 until Streamlit is up,
#    but this lets the platform health checker see the port is open.
echo "[start] Starting nginx on port 80..."
nginx -g "daemon off;" &
NGINX_PID=$!

# 4. Start Streamlit on port 8501
echo "[start] Starting Streamlit on port 8501..."
streamlit run /app/app.py \
    --server.port=8501 \
    --server.address=0.0.0.0 \
    --server.headless=true \
    --server.enableCORS=false \
    --server.enableXsrfProtection=false \
    --browser.gatherUsageStats=false \
    --server.maxUploadSize=10 &
STREAMLIT_PID=$!

# Wait up to 120s for Streamlit to be ready, then log result
echo "[start] Waiting for Streamlit to be ready (up to 120s)..."
STREAMLIT_READY=0
for i in $(seq 1 120); do
    if curl -sf "http://127.0.0.1:8501/_stcore/health" > /dev/null 2>&1; then
        echo "[start] Streamlit healthy after ${i}s"
        STREAMLIT_READY=1
        break
    fi
    sleep 1
done

if [ "$STREAMLIT_READY" = "0" ]; then
    echo "[start] WARNING: Streamlit did not become ready in 120s — nginx may show 502 briefly"
fi

echo "[start] All services started. nginx(80) → Streamlit(8501) + FastAPI(8000)"

# Keep container alive — wait for nginx (foreground)
wait $NGINX_PID
