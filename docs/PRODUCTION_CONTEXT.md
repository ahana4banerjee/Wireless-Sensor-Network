# PRODUCTION_CONTEXT — Cloud Deployment Reference Manual

This document records the configurations, hosting specifications, operational limits, and continuous productionization roadmap of the Intelligent WSN Platform.

---

## 1. Cloud Architecture Topology

The production infrastructure uses a decoupled, serverless-first layout:
1.  **Frontend Dashboard**: Deployed on **Vercel** as a static Single Page Application (SPA).
2.  **REST API Service**: Deployed on **Render** as a Python FastAPI Web Service.
3.  **Database Instance**: Deployed on **Render PostgreSQL 17** (co-located in the same region).
4.  **Ingestion/Watchdog Daemon**: Disabled in cloud production due to Render free-tier limitations (which charge for persistent background workers). Instead, the system uses the stateless **Demo Mode** fallback to simulate live telemetry.

```mermaid
graph TD
    %% Main Client View
    Client["Dashboard UI (Vercel)"] -->|"REST Queries (HTTPS)"| API["FastAPI REST Service (Render)"]
    API -->|Read/Write (Private SSL Connection)| DB["Render PostgreSQL 17"]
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

To complete the productionization of Phase 2.5, the containerization and integration milestones are organized as follows:

### Milestone 1: Containerization (Docker) [Completed]
*(For step-by-step container execution commands, refer to the [DOCKER_IMPLEMENTATION.md](file:///d:/Projects/College/Wireless-Sensor-Network/docs/DOCKER_IMPLEMENTATION.md) guide).*
*   **Objective**: Ensure developer reproducibility and deployment portability.
*   **Implementation**: Packaged the application into five container services using Docker Compose:
    *   `web-nginx` (React static host), `api-fastapi` (FastAPI app), `backend-ing` (MQTT subscriber), `ml-retrain` (ML retraining manager), and `db-pg` (PostgreSQL 17).
*   **Storage and Volumes**: Set up `pgdata` for database persistence and `model_share` for instant model pickle sharing.
*   **Local vs. Production Broker**: Local development runs a Mosquitto container (`mqtt-broker`) for offline MQTT testing, while production cloud environments route through managed, secure **HiveMQ Cloud** service.
*   **Free Tier Boundary**: The background MQTT subscriber (`backend.py`) and ML retraining scheduler (`training_manager.py`) are fully supported and executed within the local Docker containers. In the cloud, they are omitted to remain 100% free-tier compliant.

### Milestone 2: Continuous Integration (CI) [Active]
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
✔ PostgreSQL Migration ➔ ✔ Cloud Deployment & Seeding ➔ ✔ Docker Containerization ➔ CI Pipeline (Active) ➔ Project Freeze
```
*(All milestones are organized sequentially within the boundaries of Phase 2.5 — Productionization & Persistence Layer).*

