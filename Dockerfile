FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        curl nginx nodejs npm \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Install nse-bse-api Node sidecar if present
RUN if [ -f /app/nse_bse_service/package.json ]; then \
        cd /app/nse_bse_service && npm install --omit=dev; \
    fi

# nginx config — port 80 front door:
#   /api/  → FastAPI on 8000
#   /      → Streamlit on 8501 (with WebSocket upgrade for _stcore/stream)
RUN cat > /etc/nginx/sites-available/default << 'NGINX'
server {
    listen 80;

    # FastAPI REST API
    location /api/ {
        proxy_pass http://127.0.0.1:8000/api/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_read_timeout 60s;
    }

    # Streamlit (WebSocket + HTTP)
    location /_stcore/ {
        proxy_pass http://127.0.0.1:8501/_stcore/;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_read_timeout 86400s;
    }

    location / {
        proxy_pass http://127.0.0.1:8501/;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_read_timeout 86400s;
    }
}
NGINX

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=10s --start-period=120s --retries=5 \
    CMD curl -f http://localhost:80/_stcore/health || exit 1

CMD ["/bin/sh", "docker_start.sh"]
