# Phase 2.5 — Productionization & Persistence Layer: Deployment Architecture

This document defines the production deployment topology, service interactions, containerization designs, and verification pipelines for the Intelligent Wireless Sensor Network (WSN) Platform. It outlines the current cloud deployment status, the live telemetry ingestion architecture, local containerization boundaries, and the continuous integration workflow.

---

## 1. Current Cloud Deployment Status

The core services of the platform are fully migrated to a relational model and deployed to cloud hosting providers. The current architecture utilizes managed platform-as-a-service (PaaS) and database-as-a-service (DBaaS) nodes to achieve high availability with zero server management overhead.

```mermaid
graph TD
    %% User and Edge clients
    User["Dashboard Client (Web Browser)"]
    ESP32["Simulated WSN Nodes (Wokwi)"]
    
    %% Hosting Boundaries
    subgraph Vercel_CDN["Vercel Global CDN"]
        Frontend["React SPA Dashboard (Demo Mode Fallback)"]
    end
    
    subgraph Render_Cloud["Render Cloud Environment"]
        Backend["FastAPI REST Service (Uvicorn Web Server)"]
        Database[(Render PostgreSQL 17)]
    end
    
    %% Connections
    User -->|HTTPS Requests| Frontend
    Frontend -->|REST API Requests| Backend
    Backend -->|Internal Private TCP/SSL| Database
```

### 1.1 Service Layout and Hosting Providers
*   **Frontend Dashboard (React SPA)**: Hosted on **Vercel** with global CDN caching. The client-side dashboard queries REST endpoints dynamically. When live data streams are unavailable, the dashboard falls back to a stateless "Demo Mode" playback mechanism to simulate telemetry.
*   **REST API Backend (FastAPI)**: Hosted on **Render** as a Python Web Service. It runs on a managed container instance utilizing a single Uvicorn worker process to maintain tight control over memory usage and connection pools.
*   **Database Store (PostgreSQL 17)**: Hosted on **Render PostgreSQL**. The database schema is fully managed via SQLAlchemy-based SQLModel representations, and database schema migrations are executed using Alembic.

### 1.2 Model Serving and Forecast Processing
Machine learning models (comprising Linear Regression and Gradient Boosting estimators) are packaged and stored directly within the backend directory (`models/`).
*   **Zero-Overhead Inference**: The FastAPI application loads the serialized model pickle files directly into RAM on startup. The API backend performs prediction and forecasting requests dynamically on-the-fly inside the REST routers, eliminating the need for a separate model serving microservice (such as Triton or BentoML).
*   **Prediction Routing Flow**:
    1.  The client requests a rolling 72-hour forecast for a specific node (`GET /api/predictions/forecast/{node_id}`).
    2.  FastAPI queries PostgreSQL to fetch the latest telemetry state for that node to construct lag metrics.
    3.  The backend passes the lag variables to the in-memory models (`temp_model.pkl`, `humidity_model.pkl`, `gb_battery_model.pkl`, etc.) to predict weather and network metrics.
    4.  FastAPI aggregates these forecasts, calculates the explainable Network Health Index (NHI), and returns the complete timeseries payload to the React frontend.

---

## 2. Live Telemetry Architecture

To eliminate the need for the frontend "Demo Mode" fallback and make the dashboard fully live, the platform is moving toward a continuous, background-ingested telemetry architecture. This will be implemented by deploying persistent, non-sleeping **Render Background Workers** to run the MQTT subscriber and ML retraining loops.

```mermaid
graph TD
    %% Telemetry Stream Flow
    Node["ESP32 Simulated Client"] -->|"MQTT JSON (Port 1883)"| Broker["HiveMQ Managed MQTT Broker"]
    
    subgraph Render_Background_Workers["Render Background Workers (Continuous)"]
        Worker1["MQTT Ingestor Worker (backend.py)"]
        Worker2["ML Retrainer Worker (training_manager.py)"]
    end

    subgraph Render_Web_Database["Render Core Stack"]
        Database[(Render PostgreSQL 17)]
        REST_API["FastAPI REST Service"]
    end

    React["React SPA Dashboard (Vercel)"]

    %% Flow Paths
    Broker -->|Subscribe / TLS| Worker1
    Worker1 -->|Insert Telemetry & Update Twins| Database
    Database -->|Query Telemetry| Worker2
    Worker2 -->|Log Runs, Metrics & Save Models| Database
    Database -->|Query REST Metrics| REST_API
    REST_API -->|Stream Live JSON| React
```

### 2.1 Background Service Roles
To process data asynchronously without blocking REST API request-response loops, the background processes are divided into two dedicated workers:

#### Worker 1: Ingestion Subscriber (`src/backend.py`)
*   **Type**: Persistent Background Worker.
*   **Responsibilities**:
    *   Maintains an active, secure connection to the managed HiveMQ broker.
    *   Subscribes to telemetry (`wsn_ahana_2026/+/data`) and status (`wsn_ahana_2026/+/status`) topics.
    *   Parses incoming JSON payloads, calculates real-time transmission latency, and performs basic format validations.
    *   Writes telemetry rows directly into the PostgreSQL database.
    *   Updates the in-memory Digital Twin configurations in the database.
    *   Monitors heartbeat timing gaps and generates alerts (e.g., node offline warning) if a node exceeds the 45-second communication threshold.

#### Worker 2: MLOps Scheduler (`src/ml/training_manager.py`)
*   **Type**: Cron-based / Continuous Background Worker.
*   **Responsibilities**:
    *   Checks the PostgreSQL database at regular intervals to evaluate retraining conditions (e.g., since the last training run, at least 500 new samples have been collected, and the 24-hour cooldown timer has expired).
    *   Pulls historical data directly from PostgreSQL to execute the feature engineering pipeline.
    *   Trains candidate model estimators and evaluates them against the active champion models using validation $R^2$ metrics.
    *   Promotes the new model by saving the pickled file to the shared directory and logs the execution results, validation scores, and actual-versus-predicted verification timelines directly into the database.

### 2.2 Transitioning to Live Monitoring
Once deployed, the background ingestion worker will continuously insert real sensor data into the database. The React client queries these updated tables, removing the need for a stateless Demo Mode. The dashboard will automatically transition to displaying live sensor feeds.

---

## 3. Containerization Strategy

To ensure environment consistency between local development and production, the next milestone in Phase 2.5 is containerization. Containerization creates isolated boundaries for each service, removing dependency conflicts and ensuring reproducibility.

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
1.  **`web-nginx`**: Serves the compiled static React assets using a lightweight Nginx web server, proxying api queries to the REST gateway.
2.  **`api-fastapi`**: Hosts the FastAPI backend application.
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

## 4. Continuous Integration Pipeline (CI/CD)

The reliability and stability of code updates are validated automatically through a Continuous Integration (CI) pipeline using **GitHub Actions**.

```mermaid
graph TD
    %% CI flow
    Git["GitHub Push / PR"] --> lint["Code Linting & Formatting (Flake8 / ESLint)"]
    lint --> dep["Dependency Installation Verification"]
    dep --> test["Automated Testing Suite"]
    test --> alembic["Alembic Migration Verification"]
    alembic --> docker["Docker Build Validation"]
    docker --> ready["Deployment Readiness Target"]
```

### 4.1 Automated Validation Stages
1.  **Code Quality Verification (Linting)**: Analyzes Python scripts (using Flake8) and React components (using ESLint) to ensure code styling compliance.
2.  **Dependency Checks**: Validates that python packages and frontend node modules install cleanly, checking for conflicting requirements.
3.  **Automated Testing Suite**: Executes backend unit tests to ensure that forecast engines, math functions, and twin managers function as intended.
4.  **Alembic Migration Validation**: Boots a temporary PostgreSQL database container in the runner instance, applies the Alembic migration history (`alembic upgrade head`), and verifies that the database schema compiles without errors.
5.  **Docker Build Verification**: Runs test builds on the Dockerfiles for the API, Ingestion, and UI services to verify that the container images compile successfully.

### 4.2 Deployment Readiness
This CI pipeline verifies that any commit pushed to the repository compiles, passes quality gates, and is ready for production. Automated deployment (Continuous Delivery) is intentionally outside the scope of Phase 2.5 and can be configured as a subsequent release target.

---

## 5. Final Deployment Roadmap

The productionization roadmap for the persistence layer is structured into five sequential milestones within the scope of Phase 2.5:

```mermaid
graph LR
    m1["✔ PostgreSQL Migration<br>(Completed)"] --> m2["✔ Cloud Deployment & Seeding<br>(Completed)"]
    m2 --> m3["Render Background Workers<br>(Active Milestone)"]
    m3 --> m4["Docker Containerization<br>(Milestone 3)"]
    m4 --> m5["CI Pipeline Setup<br>(Milestone 4)"]
    m5 --> m6["Project Freeze<br>(Milestone 5)"]
    
    style m1 fill:#4caf50,stroke:#2e7d32,color:#fff
    style m2 fill:#4caf50,stroke:#2e7d32,color:#fff
    style m3 fill:#2196f3,stroke:#1565c0,color:#fff
    style m4 stroke:#757575,stroke-width:2px
    style m5 stroke:#757575,stroke-width:2px
    style m6 stroke:#757575,stroke-width:2px
```

1.  **PostgreSQL Migration (Completed)**: Relational schema creation using SQLModel, Alembic setup, and database router migrations.
2.  **Cloud Deployment & Seeding (Completed)**: Provisioning Render databases, Vercel frontend setups, and running data-seeding scripts (`seed.py`).
3.  **Render Background Workers (Next)**: Configuring and deploying persistent Render background worker services to run the MQTT ingestion daemon and retraining loops, transitioning the frontend from Demo Mode to live data feeds.
4.  **Docker Containerization**: Defining the local container configurations to package the database, API, retrainer, and UI into unified Docker Compose templates.
5.  **CI Pipeline Setup**: Configuring the GitHub Actions runner workflows to automate tests, migrations, and docker build verifications.
6.  **Project Freeze**: Compiling the final documentation changes, verifying performance metrics, and freezing the codebase.
