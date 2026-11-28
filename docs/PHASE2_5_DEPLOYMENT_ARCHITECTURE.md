# Phase 2.5 — Productionization & Persistence Layer: Deployment Architecture

This document defines the production deployment topology, service interactions, containerization designs, and verification pipelines for the Intelligent Wireless Sensor Network (WSN) Platform. It outlines the current cloud deployment status, local/staging ingestion architectures, containerization boundaries, and the continuous integration workflow.

---

## 1. Current Cloud Deployment Status

The core services of the platform are fully migrated to a relational model and deployed to cloud hosting providers. The current architecture utilizes managed platform-as-a-service (PaaS) and database-as-a-service (DBaaS) nodes to achieve high availability with zero server management overhead.

```mermaid
graph TD
    %% User and Edge clients
    User["Dashboard Client (Web Browser)"]
    
    subgraph Vercel_CDN["Vercel Global CDN"]
        Frontend["React SPA Dashboard (Demo Mode Active)"]
    end
    
    subgraph Render_Cloud["Render Cloud Environment"]
        Backend["FastAPI REST Service (Uvicorn Web Server)"]
    end

    subgraph Neon_Cloud["Neon Serverless PostgreSQL"]
        Database[(Neon PostgreSQL)]
    end
    
    %% Connections
    User -->|HTTPS Requests| Frontend
    Frontend -->|REST API Requests| Backend
    Backend -->|TLS Pooled & Direct| Database
```

### 1.1 Service Layout and Hosting Providers
*   **Frontend Dashboard (React SPA)**: Hosted on **Vercel** with global CDN caching. The client-side dashboard queries REST endpoints dynamically. To maintain compatibility with free-tier hosting limits, the public cloud dashboard is configured with **`DEMO_MODE=True`** to query and replay historical sensor timelines, keeping maps and charts fully functional.
*   **REST API Backend (FastAPI)**: Hosted on **Render** as a Python Web Service. It runs on a managed container instance utilizing a single Uvicorn worker process to maintain tight control over memory usage and connection pools.
*   **Database Store (PostgreSQL)**: Hosted on **Neon Serverless PostgreSQL**. The database schema is managed via SQLModel representations and Alembic migrations, using direct connections for migrations/sync tasks and PgBouncer pooled connections for async web traffic.

### 1.2 Model Serving and Forecast Processing
Machine learning models (comprising Linear Regression and Gradient Boosting estimators) are packaged and stored directly within the backend directory (`models/`).
*   **Zero-Overhead Inference**: The FastAPI application loads the serialized model pickle files directly into RAM on startup. The API backend performs prediction and forecasting requests dynamically on-the-fly inside the REST routers, eliminating the need for a separate model serving microservice.
*   **Prediction Routing Flow**:
    1.  The client requests a rolling 72-hour forecast for a specific node (`GET /api/predictions/forecast/{node_id}`).
    2.  FastAPI queries PostgreSQL to fetch the latest telemetry state for that node to construct lag metrics.
    3.  The backend passes the lag variables to the in-memory models (`temp_model.pkl`, `humidity_model.pkl`, `gb_battery_model.pkl`, etc.) to predict weather and network metrics.
    4.  FastAPI aggregates these forecasts, calculates the explainable Network Health Index (NHI), and returns the complete timeseries payload to the React frontend.

---

## 2. Local & Staging Telemetry Ingestion Architecture

Because persistent cloud background workers on Render require a paid subscription, the persistent MQTT ingestion and MLOps retraining processes are omitted from the cloud deployment to keep the hosted stack 100% free. 

However, for local development, testing, and staging environments, the complete background processing loop remains active, running as local processes or containerized daemons.

```mermaid
graph TD
    %% Telemetry Stream Flow
    Node["ESP32 Simulated Client"] -->|"MQTT JSON (Port 1883)"| Broker["HiveMQ Public Broker"]
    
    subgraph Local_Staging_Environment["Local Development / Staging Environment"]
        Worker1["MQTT Ingestor Process (backend.py)"]
        Worker2["ML Retrainer Process (training_manager.py)"]
        Database[(Local/Containerized PostgreSQL)]
    end

    REST_API["FastAPI REST Service"]
    React["React SPA Dashboard"]

    %% Flow Paths
    Broker -->|Subscribe| Worker1
    Worker1 -->|Insert Telemetry & Update Twins| Database
    Database -->|Query Telemetry| Worker2
    Worker2 -->|Log Runs, Metrics & Save Models| Database
    Database -->|Query REST Metrics| REST_API
    REST_API -->|Stream Live JSON| React
```

### 2.1 Local Ingestion Service Roles
To process data asynchronously without blocking REST API requests, the background processing is split into two processes:

#### MQTT Ingestor (`src/backend.py`)
*   **Type**: Persistent local daemon / containerized process.
*   **Responsibilities**:
    *   Subscribes to telemetry (`wsn_ahana_2026/+/data`) and status (`wsn_ahana_2026/+/status`) topics on the HiveMQ broker.
    *   Parses incoming JSON payloads, calculates real-time transmission latency, and performs format validations.
    *   Writes telemetry rows directly into the PostgreSQL database.
    *   Updates the in-memory Digital Twin configurations in the database.
    *   Monitors heartbeat timing gaps and generates alerts if a node exceeds the 45-second communication threshold.

#### MLOps Retrainer (`src/ml/training_manager.py`)
*   **Type**: Continuous local daemon / containerized process.
*   **Responsibilities**:
    *   Checks the PostgreSQL database at regular intervals to evaluate retraining triggers (500 new samples and 24-hour cooldown).
    *   Pulls historical data directly from PostgreSQL to execute the feature engineering pipeline.
    *   Trains candidate model estimators and evaluates them against the active champion models using validation $R^2$ metrics.
    *   Promotes the new model by saving the pickled file to the shared directory and logs execution results, validation scores, and actual-versus-predicted verification timelines directly into the database.

---

## 3. Containerization Strategy
*(For step-by-step setups and container execution commands, refer to the [DOCKER_IMPLEMENTATION.md](file:///d:/Projects/College/Wireless-Sensor-Network/docs/DOCKER_IMPLEMENTATION.md) guide).*

To ensure environment consistency between local development and production, the complete application stack was containerized. Containerization creates isolated boundaries for each service, removing dependency conflicts and ensuring reproducibility.

```mermaid
graph TD
    subgraph Container_Stack["Local Docker Compose Environment"]
        React_Host["web-nginx (React App Host)"]
        FastAPI_Host["api-fastapi (FastAPI REST Service)"]
        Ingest_Daemon["backend-ing (MQTT Ingestor)"]
        ML_Scheduler["ml-retrain (MLOps Scheduler)"]
        Postgres_Container["db-pg (PostgreSQL 17 Database)"]
        Mosquitto_Broker["mqtt-broker (Local Mosquitto Broker)"]
    end

    %% Storage Volumes
    Volume_DB[(pgdata Volume)] --- Postgres_Container
    Volume_Models[(model_share Volume)] --- FastAPI_Host
    Volume_Models --- ML_Scheduler

    %% Communication
    React_Host -->|REST Requests| FastAPI_Host
    FastAPI_Host -->|Read Tables| Postgres_Container
    Ingest_Daemon -->|Write Telemetry| Postgres_Container
    Ingest_Daemon -->|Read/Write Broker| Mosquitto_Broker
```

### 3.1 Container Service Boundaries
The application is structured into five isolated container boundaries:
1.  **`web-nginx`**: Serves the compiled static React assets using a lightweight Nginx web server, proxying API queries to the REST gateway.
2.  **`api-fastapi`**: Hosts the FastAPI REST backend application.
3.  **`backend-ing`**: Runs the persistent MQTT ingestion daemon.
4.  **`ml-retrain`**: Runs the ML training manager as a background scheduler.
5.  **`db-pg`**: Hosts the local PostgreSQL 17 database instance.
6.  **`mqtt-broker`** (Development Only): Runs a Mosquitto engine locally, allowing developer nodes to test MQTT transmissions offline.

### 3.2 Volume Mapping and Networking
*   **Database Persistence (`pgdata`)**: Maps the internal database folder to a named host volume to ensure database states persist when containers restart or rebuild.
*   **Shared Models Mount (`model_share`)**: A shared volume is mounted between the `ml-retrain` and `api-fastapi` containers. This allows the retraining worker to write newly promoted model pickles directly to a directory that the FastAPI service can read immediately, maintaining hot-reloading configurations.
*   **Network Isolation**:
    *   `frontend-network`: Bridges `web-nginx` and `api-fastapi`.
    *   `backend-network`: Bridges `api-fastapi`, `backend-ing`, `ml-retrain`, and `db-pg`. The database container is kept isolated on this network, preventing direct access from the public host system.

### 3.3 Production Broker Decoupling
While developers use a local Mosquitto container (`mqtt-broker`) to test telemetry generation offline, production deployments route traffic through **HiveMQ Cloud**.
*   **Reason**: HiveMQ Cloud is a fully managed, enterprise-grade MQTT broker that provides built-in TLS encryption, connection scaling, and high availability. This removes the operational overhead of securing and scaling a custom broker on cloud hosting containers.

---

## 4. Continuous Integration Pipeline (CI)

The reliability and stability of code updates are validated automatically through a Continuous Integration (CI) pipeline using **GitHub Actions**.

```mermaid
graph TD
    %% CI flow
    Git["GitHub Push / PR"] --> dep["Dependency Installation & Environment Setup"]
    dep --> alembic["Alembic Migration Verification"]
    alembic --> test["Automated Testing Suite (unittest)"]
    test --> build["Vite Frontend Build Verification"]
    build --> docker["Docker Compose Stack Compilation Check"]
    docker --> ready["Deployment Readiness Target"]
```

### 4.1 Automated Validation Stages
The workflow is divided into three parallel jobs:
1.  **Backend Validation (Python)**:
    *   Boots up a temporary PostgreSQL 17 service container in the GitHub Actions runner.
    *   Installs project dependencies from `requirements.txt`.
    *   Runs the Alembic schema migrations (`alembic upgrade head`) to verify migration integrity.
    *   Executes python unit tests (`python -m unittest discover -s tests`) to check core backend and watchdog logic.
2.  **Frontend Validation (React & Vite)**:
    *   Sets up a Node.js 20 environment.
    *   Installs dashboard dependencies using `npm ci`.
    *   Runs the production asset builder (`npm run build`) to ensure the React dashboard bundles successfully.
3.  **Docker Stack Compilation Check**:
    *   Sets up Docker Buildx.
    *   Runs a verification build of the container services (`docker compose build`) to guarantee image compilation health.

### 4.2 Deployment Readiness
This CI pipeline verifies that any commit pushed to the repository compiles, passes validation checks, and is ready for production. Automated deployment (Continuous Delivery) is intentionally outside the scope of Phase 2.5 and can be configured as a subsequent release target.

---

## 5. Final Deployment Roadmap

The productionization roadmap for the persistence layer is structured into five sequential milestones within the scope of Phase 2.5:

```mermaid
graph LR
    m1["✔ PostgreSQL Migration<br>(Completed)"] --> m2["✔ Cloud Deployment & Seeding<br>(Completed)"]
    m2 --> m3["✔ Docker Containerization<br>(Completed)"]
    m3 --> m4["✔ CI Pipeline Setup<br>(Completed)"]
    m4 --> m5["✔ Project Freeze<br>(Completed)"]
    
    style m1 fill:#4caf50,stroke:#2e7d32,color:#fff
    style m2 fill:#4caf50,stroke:#2e7d32,color:#fff
    style m3 fill:#4caf50,stroke:#2e7d32,color:#fff
    style m4 fill:#4caf50,stroke:#2e7d32,color:#fff
    style m5 fill:#4caf50,stroke:#2e7d32,color:#fff
```

1.  **PostgreSQL Migration (Completed)**: Relational schema creation using SQLModel, Alembic setup, and database router migrations.
2.  **Cloud Deployment & Seeding (Completed)**: Provisioning Render databases, Vercel frontend setups, and running data-seeding scripts (`seed.py`).
3.  **Docker Containerization (Completed)**: Defining local container configurations to package the database, API, retrainer, and UI into unified Docker Compose templates, ensuring background subscribers (`backend.py`) and retrainers (`training_manager.py`) execute in isolated Docker runtimes.
4.  **CI Pipeline Setup (Completed)**: Configuring the GitHub Actions runner workflows to automate tests, migrations, and docker build verifications.
5.  **Project Freeze (Completed)**: Compiling the final documentation changes, verifying performance metrics, and freezing the codebase.
