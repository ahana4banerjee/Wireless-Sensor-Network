# PRODUCTION_CONTEXT — Cloud Deployment Reference Manual

This document records the configurations, hosting specifications, operational limits, and continuous productionization roadmap of the Intelligent WSN Platform.

---

## 1. Cloud Architecture Topology

The production infrastructure uses a decoupled, serverless-first layout:
1.  **Frontend Dashboard**: Deployed on **Vercel** as a static Single Page Application (SPA).
2.  **REST API Service**: Deployed on **Render** as a Python FastAPI Web Service.
3.  **Database Instance**: Deployed on **Render PostgreSQL 17** (co-located in the same region).
4.  **Persistent Background Ingestors** (Roadmap): Deployed as non-sleeping **Render Background Workers**.

```mermaid
graph TD
    %% Main Client View
    Client["Dashboard UI (Vercel)"] -->|"REST Queries (HTTPS)"| API["FastAPI REST Service (Render)"]
    
    %% MQTT Pipeline
    ESP32["ESP32 Simulated Client"] -->|"MQTT (Port 1883)"| HiveMQ["HiveMQ Managed Broker"]
    HiveMQ -->|Subscribe (TLS)| Ingest_Worker["MQTT Ingestor Worker (Render Background Worker)"]
    
    %% DB Writes
    Ingest_Worker -->|Write Telemetry & Twins| DB["Render PostgreSQL 17"]
    API -->|Read/Write (Private SSL Connection)| DB
    
    %% MLOps Loop
    Retrain_Worker["ML Retrainer Worker (Render Background Worker)"] -->|Read/Write Run History & Metrics| DB
```

---

## 2. Active Deployments & Implementation Milestones

### 2.1 React Frontend (Vercel)
*   **Hosting**: Served via Vercel’s global Edge Network CDN.
*   **Environment Variable**: `VITE_API_URL` is set to the Render FastAPI domain.
*   **Demo Mode Fallback**: When the background MQTT subscriber is offline (telemetry is not being actively updated in the database), the React app falls back to **Demo Mode** (`DEMO_MODE=True`). This runs a modulo-clock playback to keep forecast charts, maps, and watchdogs fully functional for portfolios.

### 2.2 REST API Backend (Render Web Service)
*   **Hosting**: Running as a managed web service on Render.
*   **Model Serving**: Serialized model files (`models/*.pkl`) are loaded into memory by the FastAPI application on startup. Prediction and forecast requests are processed in-memory during API calls, eliminating the need for a standalone model hosting microservice.

### 2.3 Database Store (Render PostgreSQL)
*   **Hosting**: Managed PostgreSQL 17 instance on Render.
*   **Free-Tier Limit (9-Connection Bottleneck)**: Render’s free tier limits database access to **9 concurrent connections**. Exceeding this limit drops connections with `SSL connection has been closed unexpectedly`.
*   **Mitigation Settings**:
    *   `src/api/database.py` enforces tight pool limits: async engine (`pool_size=3`, `max_overflow=2`), sync engine (`pool_size=2`, `max_overflow=1`).
    *   **Worker Constraints**: Web services are locked to `--workers 1` to prevent multiple workers from duplicating pool boundaries.
    *   **Manual Upgrades / Seeding**: To run Alembic migrations (`alembic upgrade head`) or database seed scripts (`seed.py`) locally, developers must temporarily **Suspend** the Render FastAPI web service to clear connection counts.
- **Windows IPv6 SNI Bypass**: Windows DNS routes database requests via IPv6, which is dropped by Render. To bypass this, `.env.production` maps the direct IPv4 IP address `35.227.164.209` using the `hostaddr` parameter while sending standard SNI headers.
  ```env
  DATABASE_URL="postgresql://wsn_user:pass@dpg-xxx.oregon-postgres.render.com/wsn?sslmode=require&hostaddr=35.227.164.209"
  ```

---

## 3. Remaining Phase 2.5 Productionization Milestones

To complete the productionization of Phase 2.5, three successive milestones will be implemented:

### Milestone 1: Live Telemetry Ingestion (Render Background Workers)
*   **Objective**: Eliminate the "Demo Mode" fallback and make the dashboard fully live.
*   **Implementation**: Deploy two persistent Render Background Workers:
    1.  **MQTT Subscriber Worker (`src/backend.py`)**: Continuously subscribes to HiveMQ broker streams, parses incoming telemetry JSONs, processes watchdog states, and writes records directly to the `telemetry` database table.
    2.  **ML retraining Worker (`src/ml/training_manager.py`)**: Runs background training cycles when database sample sizes grow, validating and deploying model pickles.
*   **Result**: The frontend automatically displays live WSN feeds as database tables update in real time.

### Milestone 2: Containerization (Docker)
*   **Objective**: Ensure developer reproducibility and deployment portability.
*   **Implementation**: Package the application into five container services using Docker Compose:
    *   `web-nginx` (React static host), `api-fastapi` (FastAPI app), `backend-ing` (MQTT subscriber), `ml-retrain` (ML retraining manager), and `db-pg` (PostgreSQL 17).
*   **Storage and Volumes**: Set up `pgdata` for database persistence and `model_share` for instant model pickle sharing.
*   **Local vs. Production Broker**: Local development will run a Mosquitto container (`mqtt-broker`) for offline MQTT testing, while production cloud environments will continue to use the managed, secure **HiveMQ Cloud** service.

### Milestone 3: Continuous Integration (CI)
*   **Objective**: Automate code quality checks and deployment readiness.
*   **Implementation**: Configure **GitHub Actions** workflows to run:
    *   Python linting (Flake8) and React ESLint verification.
    *   Automated unit tests.
    *   Temporary PostgreSQL container boots to run and verify Alembic migrations (`alembic upgrade head`).
    *   Docker image compilation checks.
*   **Note**: CD (automated deployment) is outside the scope of Phase 2.5 and remains a future target.

---

## 4. Phase 2.5 Milestone Roadmap

The sequential execution milestones for Phase 2.5 are planned as follows:

```text
✔ PostgreSQL Migration ➔ ✔ Cloud Deployment & Seeding ➔ Render Background Workers ➔ Docker Containerization ➔ CI Pipeline ➔ Project Freeze
```
*(All milestones are organized sequentially within the boundaries of Phase 2.5 — Productionization & Persistence Layer).*
