# Shadow Morning Setup Guide

**Purpose:** Run the FinData pipeline on live NSE data for 2–4 weeks before paper trading begins.
Record the final NSE pre-open IEP vs the 9:15 AM official open for every stock, every day.

---

## Prerequisites

```bash
pip install -r requirements.txt
# Ensure yfinance is installed (included in requirements.txt)
```

No broker API key is needed. The pipeline uses the 9:15 AM open price as the IEP proxy.

---

## Daily schedule (IST)

| Time    | Command | What it does |
|---------|---------|--------------|
| 8:10 AM | `python -m findata.shadow.morning_pipeline --stage circuit_breaker --date YYYY-MM-DD` | Connectivity + write checks |
| 8:45 AM | `python -m findata.shadow.morning_pipeline --stage publish_watchlist --date YYYY-MM-DD` | Publish watchlist (auto-approves all in shadow mode) |
| 9:10 AM | `python -m findata.shadow.morning_pipeline --stage lock_levels --date YYYY-MM-DD` | Fetch 9:15 open, compute and lock levels |

Or run all three in sequence:

```bash
python -m findata.shadow.morning_pipeline --stage full --date 2026-12-08
```

For offline testing (no network, deterministic mock prices):

```bash
python -m findata.shadow.morning_pipeline --stage full --date 2026-12-08 --mock
```

---

## Output files

| File | Contents |
|------|----------|
| `state/YYYY-MM-DD.json` | Daily pipeline state (atomic write, file-locked) |
| `shadow_morning/YYYY-MM-DD.csv` | Per-stock: iep_proxy, open_915, gap_pct, entry, sl, t1, t2, rr |
| `logs/audit.jsonl` | Hash-chained tamper-evident audit log |
| `logs/flows.log` | Pipeline run log |

---

## Prefect scheduling (optional)

```bash
# Deploy flows (UTC equivalents of IST times)
prefect deploy findata/shadow/prefect_flows.py:shadow_circuit_breaker  --cron "40 2 * * 1-5"
prefect deploy findata/shadow/prefect_flows.py:shadow_watchlist         --cron "15 3 * * 1-5"
prefect deploy findata/shadow/prefect_flows.py:shadow_lock_levels       --cron "40 3 * * 1-5"

# Start agent
prefect agent start --pool default-agent-pool
```

---

## Admin approval (8:30–8:45 AM)

In shadow mode the watchlist is auto-approved. Once you wire analyst approval:

```bash
ADMIN_USER=analyst ADMIN_PASS=yourpassword uvicorn findata.admin.app:app --port 8001
# Open http://localhost:8001/admin/ on your phone browser
```

---

## Key metric to track

After each morning, open `shadow_morning/YYYY-MM-DD.csv` and check `gap_pct`.

> **How often does the IEP differ from the 9:15 open by more than 0.5%?**

This gap is zero by definition in proxy mode (IEP proxy = open_915).
Once a broker API is wired (Phase 1B broker adapter), `iep_price` and `open_915`
will be independent columns and the gap will be non-zero and meaningful.

---

## Verify audit log integrity

```bash
python -m findata.audit.verify
# Exit code 0 = chain intact. Exit code 1 = tampering detected.
```

---

## Dashboard

Open **https://findata-6f355f.kolossusai.cloud** → sidebar → **🌅 10 ShadowMorning**

- Manual trigger buttons for each stage
- IEP Proxy Recording table
- Historical log with download button
- Audit chain verifier
