# ── Stage 1: Build React Phase 7 app ─────────────────────────────────────────
FROM node:20-alpine AS react-build
WORKDIR /app/phase7_app
COPY phase7_app/package.json ./
RUN npm install
COPY phase7_app/ .
RUN npm run build

# ── Stage 2: Final image — Python + Node sidecar ─────────────────────────────
FROM python:3.11-slim

# Install Node.js (for nse-bse-api sidecar service)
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

# Copy Python app
COPY . .

# Remove phase7_app source (keep only built assets copied below)
RUN rm -rf phase7_app/node_modules phase7_app/src

# Copy built React assets
COPY --from=react-build /app/phase7_app/dist ./phase7_app/dist

# Install nse-bse-api Node sidecar
WORKDIR /app/nse_bse_service
COPY nse_bse_service/package.json ./
RUN npm install --production
COPY nse_bse_service/index.js ./

WORKDIR /app

# Entrypoint: start nse-bse-api sidecar then Streamlit
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 8501

ENTRYPOINT ["/entrypoint.sh"]
