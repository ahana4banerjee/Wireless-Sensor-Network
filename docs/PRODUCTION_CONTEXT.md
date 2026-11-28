# PRODUCTION_CONTEXT — Cloud Deployment Reference Manual

This document records the configurations, hosting specifications, operational limits, and continuous productionization roadmap of the Intelligent WSN Platform.

---

## 1. Cloud Architecture Topology

The production infrastructure uses a decoupled, serverless-first layout:
1.  **Frontend Dashboard**: Deployed on **Vercel** as a static Single Page Application (SPA).
2.  **REST API Service**: Deployed on **Render** as a Python FastAPI Web Service.
3.  **Database Instance**: Deployed on **Neon Serverless PostgreSQL** (AWS US East `us-east-2`), with mandatory TLS and scale-to-zero compute.
4.  **Ingestion/Watchdog Daemon**: Disabled in cloud production due to Render free-tier limitations (which charge for persistent background workers). Instead, the system uses the stateless **Demo Mode** fallback to simulate live telemetry.

```mermaid
graph TD
    %% Main Client View
    Client["Dashboard UI (Vercel)"] -->|"REST Queries (HTTPS)"| API["FastAPI REST Service (Render)"]
    API -->|"Read/Write (TLS / Pooled & Direct)"| DB["Neon Serverless PostgreSQL"]
```

---

## 2. Active Deployments & Implementation Milestones

### 2.1 React Frontend (Vercel)
*   **Hosting**: Served via Vercel’s global Edge Network CDN.
*   **Environment Variable**: `VITE_API_URL` is set to the Render FastAPI domain.
*   **Demo Mode Fallback**: Because persistent MQTT subscribers are not running on the cloud (due to free tier constraints), the React app is configured with **`DEMO_MODE=True`**. This runs a modulo-clock playback to query historical database tables, keeping forecast charts, maps, and watchdogs fully functional.

### 2.2 REST API Backend (Render Web Service)
*   **Hosting**: Running as a managed web service on Render.
*   **Model Serving**: Serialized model files (`models/*.pkl`) are loaded into memory by the FastAPI application on startup. Prediction and forecast requests are processed in-memory during API calls, eliminating the need for a standalone model hosting microservice.

### 2.3 Database Store (Neon Serverless PostgreSQL)
*   **Hosting**: Managed serverless PostgreSQL on **Neon** (`aws-us-east-2`), replacing the previous Render PostgreSQL instance.
*   **Direct vs. Pooled Connections**:
    *   `DATABASE_URL` (**Direct** endpoint): Used by `sync_engine` (`psycopg2`), Alembic schema migrations (`alembic upgrade head`), CSV seeding (`src/db/seed.py`), and `pg_dump` backups.
    *   `DATABASE_URL_POOLED` / `ASYNC_DATABASE_URL` (**Pooled** `-pooler` PgBouncer endpoint): Used by `async_engine` (`asyncpg`). `src/api/database.py` automatically normalizes the scheme to `postgresql+asyncpg://`, enforces `ssl="require"`, and sets `statement_cache_size=0` for PgBouncer compatibility.
*   **Scale-to-Zero & Connection Resilience**:
    *   Neon suspends compute after inactivity. Both engines configure `pool_pre_ping=True`, `pool_recycle=300`, and a 15-second connection timeout (`connect_timeout=15` / `timeout=15`), while `get_sync_db()` retries transient wake-up connection errors with backoff.
    *   **Graceful Dashboard Fallback**: Analytics endpoints (`/api/analytics/summary`, `/api/anomalies`, `/api/analytics/network-health-history`) cache successful responses in memory/disk (`data/cache/`) with `X-Data-Source` and `X-Cache-Timestamp` headers, and the React dashboard caches responses in `localStorage` with a `CACHED` indicator if PostgreSQL is unreachable.
*   **Automated Backups**: Weekly compressed `pg_dump` backups run via `.github/workflows/db_backup.yml` (using the `NEON_DATABASE_URL` GitHub secret) and are stored as GitHub Actions Artifacts with 30-day retention.

---

## 3. Completed Phase 2.5 Productionization Milestones

To finalize the productionization of Phase 2.5, two successive milestones were successfully implemented:

### Milestone 1: Containerization (Docker) [Completed]
*(For step-by-step container execution commands, refer to the [DOCKER_IMPLEMENTATION.md](file:///d:/Projects/College/Wireless-Sensor-Network/docs/DOCKER_IMPLEMENTATION.md) guide).*
*   **Objective**: Ensure developer reproducibility and deployment portability.
*   **Implementation**: Packaged the application into five container services using Docker Compose:
    *   `web-nginx` (React static host), `api-fastapi` (FastAPI app), `backend-ing` (MQTT subscriber), `ml-retrain` (ML retraining manager), and `db-pg` (PostgreSQL 17).
*   **Storage and Volumes**: Set up `pgdata` for database persistence and `model_share` for instant model pickle sharing.
*   **Local vs. Production Broker**: Local development runs a Mosquitto container (`mqtt-broker`) for offline MQTT testing, while production cloud environments route through managed, secure **HiveMQ Cloud** service.
*   **Free Tier Boundary**: The background MQTT subscriber (`backend.py`) and ML retraining scheduler (`training_manager.py`) are fully supported and executed within the local Docker containers. In the cloud, they are omitted to remain 100% free-tier compliant.

### Milestone 2: Continuous Integration (CI) [Completed]
*   **Objective**: Automate code quality checks and deployment readiness.
*   **Implementation**: Configured **GitHub Actions** workflows to run:
    *   Python linting (Flake8) and React ESLint verification.
    *   Automated unit tests.
    *   Temporary PostgreSQL container boots to run and verify Alembic migrations (`alembic upgrade head`).
    *   Docker image compilation checks.
*   **Note**: CD (automated deployment) is outside the scope of Phase 2.5 and remains a future target.

---

## 4. Phase 2.5 Milestone Roadmap

The sequential execution milestones for Phase 2.5 are planned as follows:

```text
✔ PostgreSQL Migration ➔ ✔ Cloud Deployment & Seeding ➔ ✔ Docker Containerization ➔ ✔ CI Pipeline ➔ ✔ Project Freeze (Completed)
```
*(All milestones are organized sequentially within the boundaries of Phase 2.5 — Productionization & Persistence Layer).*

