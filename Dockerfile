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
#   502 fallback → friendly "Starting up" page instead of raw Bad Gateway
RUN mkdir -p /usr/share/nginx/html && \
    cat > /usr/share/nginx/html/502.html << 'HTML'
<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta http-equiv="refresh" content="10">
<title>FinData — Starting up</title>
<style>body{font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;background:#0e1117;color:#fafafa;}
.box{text-align:center;}.spinner{width:40px;height:40px;border:4px solid #333;border-top:4px solid #4CAF50;border-radius:50%;animation:spin 1s linear infinite;margin:0 auto 20px;}
@keyframes spin{to{transform:rotate(360deg);}}</style></head>
<body><div class="box"><div class="spinner"></div>
<h2>FinData is starting up…</h2>
<p style="color:#aaa">This page will refresh automatically in 10 seconds.</p></div></body></html>
HTML

RUN cat > /etc/nginx/sites-available/default << 'NGINX'
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}

server {
    listen 80;

    # Serve friendly 502 page while Streamlit is warming up
    error_page 502 503 504 /502.html;
    location = /502.html {
        root /usr/share/nginx/html;
        internal;
    }

    # FastAPI REST API
    location /api/ {
        proxy_pass http://127.0.0.1:8000/api/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_read_timeout 60s;
        proxy_connect_timeout 10s;
    }

    # Streamlit WebSocket endpoint (component streaming)
    location /_stcore/stream {
        proxy_pass http://127.0.0.1:8501/_stcore/stream;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 86400s;
        proxy_send_timeout 86400s;
        proxy_connect_timeout 10s;
        proxy_buffering off;
    }

    # Streamlit static + all page routes (including /NseBseApi, /YahooFinance etc.)
    location / {
        proxy_pass http://127.0.0.1:8501/;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 86400s;
        proxy_send_timeout 86400s;
        proxy_connect_timeout 10s;
        proxy_buffering off;
    }
}
NGINX

EXPOSE 80

# Health check — long start-period so Streamlit has time to load all 16 pages
HEALTHCHECK --interval=30s --timeout=15s --start-period=300s --retries=10 \
    CMD curl -sf http://localhost:80/_stcore/health -o /dev/null || \
        curl -sf http://localhost:80/ -o /dev/null || exit 1

CMD ["/bin/sh", "docker_start.sh"]
