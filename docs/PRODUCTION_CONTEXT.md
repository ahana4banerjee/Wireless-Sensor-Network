# PRODUCTION_CONTEXT — Cloud Deployment Reference Manual

This document records the exact configurations, architecture, and learnings derived from deploying the Intelligent WSN Platform into production cloud environments.

---

## 1. Cloud Architecture Blueprint

The platform is split into a modern decoupled deployment topology:
1.  **Frontend Dashboard**: Hosted on **Vercel** as a stateless static-site Single Page Application (SPA).
2.  **API Gateway Backend**: Hosted on **Render** as a Python FastAPI Web Service.
3.  **Database Layer**: Hosted on **Render PostgreSQL**.
4.  **Ingestion/Watchdog Daemon**: Runs either as a background service on Render or is mocked via a stateless `DEMO_MODE` playback controller.

```mermaid
graph TD
    V[Vercel Frontend] -->|HTTPS REST Request| R[Render FastAPI Service]
    R -->|Private Internal Connection| RP[Render PostgreSQL]
    D[Local Machine / CI] -->|Public External Connection| RP
    N[Generic ESP32/Wokwi Sim] -->|MQTT| MQ[HiveMQ Message Broker]
    B[backend.py Daemon] -->|MQTT Subscribe| MQ
    B -->|Ingest Telemetry| RP
```

---

## 2. Render Deployment Details (FastAPI & PostgreSQL)

### 2.1 Render PostgreSQL Settings
Render provides two distinct connection URLs for its databases:
1.  **Internal Connection String** (e.g., `postgres://user:pass@dpg-xxx-a/wsn`): 
    *   **Usage**: Must be used inside the **Render FastAPI** configuration panel. 
    *   **Reason**: Internal network traffic is 100% free and avoids public internet routing lag.
2.  **External Connection String** (e.g., `postgres://user:pass@dpg-xxx.oregon-postgres.render.com/wsn`):
    *   **Usage**: Used in your local environment **`.env.production`** file.
    *   **Reason**: Allows you to connect to the database from your local machine to run migrations and seed scripts.

### 2.2 Connection Exhaustion Bottleneck (Render Free Tier)
> [!IMPORTANT]
> The **Render Free Tier PostgreSQL** limits databases to a maximum of **9 concurrent connections**.
> If this limit is exceeded, Render will instantly terminate any new connection attempts, causing `psycopg2.OperationalError: SSL connection has been closed unexpectedly`.

#### Mitigations Implemented:
- **Optimized Pool Sizes**: In `src/api/database.py`, pool limits have been minimized for production hosts:
  *   FastAPI Async pool: `pool_size=3`, `max_overflow=2` (maximum 5 connections)
  *   Synchronous pool: `pool_size=2`, `max_overflow=1` (maximum 3 connections)
  *   Total max backend connections = 8, leaving 1 slot open for external seeding/migrations.
- **Worker Scaling Warning**: Running multiple Uvicorn worker processes (e.g., `--workers 4`) multiplies connection pools per worker, exceeding the 9-connection limit immediately. Keep backend configurations restricted to a single worker in the Render start command:
  ```bash
  uvicorn src.api.main:app --host 0.0.0.0 --port $PORT --workers 1
  ```
- **Temporary Suspension Fix**: To run migrations (`alembic upgrade head`) or seed the database (`seed.py`) from your local terminal against Render, **suspend** the Render FastAPI Web Service temporarily. This releases all connections to `0`, allowing your local scripts to connect. Resume the service once done.

### 2.3 Windows IPv6 & SNI Bypass
When connecting to Render databases from a local Windows environment, DNS sometimes prioritizes IPv6. Render databases do not support raw IPv6 ingress, resulting in dropped connections. However, resolving to the IPv4 address directly causes Render's load balancer to throw `FATAL: No SNI information found`.

#### The Solution:
Specify both the hostname (for SNI/SSL verification) and the `hostaddr` query parameter (forcing the client to connect via IPv4) in `.env.production`:
```env
DATABASE_URL="postgresql://user:password@dpg-xxxx.oregon-postgres.render.com/wsn?sslmode=require&hostaddr=35.227.164.209"
```
*(Where `35.227.164.209` is the resolved IPv4 address of your Render database host).*

### 2.4 Recommended Upgrade: Neon.tech PostgreSQL
To bypass the connection limits and IPv6 bugs entirely, host the database on **Neon** (`https://neon.tech`):
- Neon's Free Tier supports up to **100 concurrent connections**.
- Serverless scaling handles concurrent queries and migrations seamlessly.
- Simply paste the Neon connection string in the Render environment variables.

---

## 3. Vercel Deployment Details (Frontend)

The frontend is hosted on Vercel as a stateless single-page application.

### 3.1 Vercel Environment Variables
Add a single environment override file in Vercel to redirect all queries to the Render Web Service:
*   `VITE_API_URL`: Set this to your Render web service URL (e.g. `https://wsn-api.onrender.com`).

### 3.2 Vercel Demo Mode (`DEMO_MODE=True`)
Since the public MQTT broker is only active during active simulation runs, we enabled **Demo Mode** on Vercel. 
*   When Render's backend settings detect `DEMO_MODE=True` or `demo_mode: true` in `configs/settings.json`, it dynamically streams historical telemetry records modulo-clock indexed to system time.
*   This keeps the dashboard maps, trends, forecasts, and watchdog components fully alive, animated, and operational for portfolios and evaluations without active MQTT simulators.

---

## 4. Render FastAPI Gateway Environment Configuration

Set these Environment Variables in your Render Web Service dashboard:

| Variable | Value | Purpose |
| :--- | :--- | :--- |
| `DEMO_MODE` | `True` | Forces stateless mock playback loops to keep frontend charts active. |
| `DATABASE_URL` | `postgres://user:pass@dpg-xxx-a/wsn` | Render internal database connection string (FastAPI CRUD). |
| `ASYNC_DATABASE_URL` | `postgresql+asyncpg://user:pass@dpg-xxx-a/wsn` | Render async connection string (REST route handlers). |
| `PYTHON_VERSION` | `3.10.x` | Forces Render to compile using the target Python version. |
