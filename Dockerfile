FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        curl nodejs npm \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Install nse-bse-api Node sidecar if present
RUN if [ -f /app/nse_bse_service/package.json ]; then \
        cd /app/nse_bse_service && npm install --omit=dev; \
    fi

# Streamlit config — disable CORS/XSRF so the platform reverse proxy works
RUN mkdir -p /app/.streamlit && cat > /app/.streamlit/config.toml << 'TOML'
[server]
port = 8501
address = "0.0.0.0"
headless = true
enableCORS = false
enableXsrfProtection = false
maxUploadSize = 10

[browser]
gatherUsageStats = false
TOML

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=15s --start-period=120s --retries=5 \
    CMD curl -sf http://localhost:8501/_stcore/health || exit 1

CMD ["/bin/sh", "/app/docker_start.sh"]
