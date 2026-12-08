FROM python:3.11-slim

# Install Node.js 20 for the nse-bse-api sidecar
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
        gnupg \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Python deps
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# nse-bse-api Node sidecar — install at build time
COPY nse_bse_service/package.json ./nse_bse_service/
RUN cd nse_bse_service && npm install --omit=dev
COPY nse_bse_service/index.js ./nse_bse_service/

# Copy the rest of the Python app
COPY . .

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 8501

ENTRYPOINT ["/entrypoint.sh"]
