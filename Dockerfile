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

EXPOSE 8501

# Health check — Streamlit's built-in health endpoint
HEALTHCHECK --interval=30s --timeout=15s --start-period=120s --retries=10 \
    CMD curl -sf http://localhost:8501/_stcore/health || exit 1

CMD ["/bin/sh", "docker_start.sh"]
