# Phase 2.5 Deployment Architecture Design Document
**Intelligent Wireless Sensor Network (WSN) Platform**  
**Role:** Principal IoT Solutions Architect & Database Architect  
**Status:** Architecture Blueprint (Frozen Phase 2 Integration)

---

## 1. Overview

### 1.1 Purpose
The Intelligent WSN Platform is evolving from a file-based prototype into an enterprise-grade database-backed platform. Phase 2.5 establishes the deployment structures needed to support this transition. This document outlines the physical and containerized layouts for local development and cloud hosting.

### 1.2 Deployment Philosophy
Our approach to hosting is guided by three principles:
1.  **Isolation**: System components run in isolated containers, communicating over private network interfaces with minimal exposure to the public internet.
2.  **Parity**: The local Docker Compose setup mimics the cloud infrastructure, minimizing deployment differences and configuration issues.
3.  **Portability**: We avoid vendor lock-in by using standard runtime images, container configurations, and database engines. This makes it simple to migrate from free cloud tiers to dedicated platforms (like AWS or Azure).

---

## 2. Development Environment Setup

For local testing, developers run containerized instances of the database and MQTT broker alongside the local application processes.

```
 [Developer Host Environment]
       │
       ├── Local Processes:
       │    ├── FastAPI Server (localhost:8000)
       │    ├── Retraining Daemon (training_manager.py)
       │    └── Wokwi ESP32 Browser Simulator
       │
       └── Docker-Compose Container Services:
            ├── Database: PostgreSQL 17 Container (localhost:5432)
            └── Broker: Eclipse Mosquitto MQTT Container (localhost:1883)
```

### 2.1 Developer Workflow
*   **Database Container**: A local container runs PostgreSQL 17. The database port (`5432`) is mapped to localhost, allowing developers to query tables using desktop tools (such as DBeaver or pgAdmin).
*   **MQTT Broker**: A local Eclipse Mosquitto container listens on port `1883`, handling traffic from simulated nodes and application components.
*   **Application Services**: FastAPI, the background ingestion daemon, and the training manager run as local processes, pointing to database and broker ports. This speeds up code changes and debugging.
*   **Migration Verification**: Developers test schema updates locally using Alembic before deploying changes to production servers.

---

## 3. Local Deployment Architecture

This diagram illustrates the container configuration and network connections for local environments.

```mermaid
graph TD
    %% Local External Ingestion
    Wokwi_Client["ESP32 Simulated Client (Wokwi HTML5)"] -- "MQTT JSON (Port 1883)" --> Container_Mosquitto

    subgraph Docker_Compose_Stack["Docker Compose Local Topology"]
        %% Network Isolation Blocks
        direction TB
        
        %% Service Containers
        Container_Mosquitto["mqtt-broker (Mosquitto Engine)"]
        Container_FastAPI["api-fastapi (FastAPI REST Service)"]
        Container_Ingest["backend-ing (Ingestor Daemon)"]
        Container_DB["db-pg (PostgreSQL 17)"]
        Container_ML["ml-retrain (MLOps Scheduler)"]
        Container_Nginx["web-nginx (React Static Server)"]

        %% Persistent Volumes
        Volume_PG["pgdata (Database Volume)"]
        Volume_ML["model_share (ML Pickles Volume)"]

        %% Connections
        Container_DB --- Volume_PG
        Container_FastAPI --- Volume_ML
        Container_ML --- Volume_ML

        %% Inter-container networks
        Container_Ingest -- "Subcribes to MQTT" --> Container_Mosquitto
        Container_Ingest -- "Writes Telemetry & Twins" --> Container_DB
        Container_FastAPI -- "Queries Twins & Analytics" --> Container_DB
        Container_ML -- "Queries Telemetry Records" --> Container_DB
    end

    %% Client Frontend Access
    User_Browser["Developer Web Browser"] -- "HTTP GET (Port 80)" --> Container_Nginx
    Container_Nginx -- "Proxy Requests" --> Container_FastAPI
```

### 3.1 Network Separation
The container stack is split into two virtual networks:
1.  `frontend_nw`: Contains the React Nginx host and the FastAPI REST container.
2.  `backend_nw`: Contains the FastAPI REST container, the ingestion daemon, the ML retraining manager, and the PostgreSQL database. The database container is kept isolated on this network and cannot be accessed directly from the host system or the internet.

---

## 4. Docker Architecture

### 4.1 System Components and Interactions
The local topology contains five container services:

```mermaid
sequenceDiagram
    autonumber
    participant Node as Wokwi ESP32
    participant MQTT as mqtt-broker (Mosquitto)
    participant Ingest as backend-ing (Ingestor)
    participant DB as db-pg (PostgreSQL 17)
    participant API as api-fastapi (REST Host)
    participant UI as web-nginx (React App)

    Node->>MQTT: Publish telemetry JSON (topic: wsn_ahana_2026/node_01/data)
    MQTT->>Ingest: Ingestor parses topic message payload
    Ingest->>DB: Write telemetry row and update digital twin state
    UI->>API: HTTP request for analytics dashboard charts
    API->>DB: Query telemetry records using indexes
    DB-->>API: Return query result
    API-->>UI: Return formatted JSON response
```

### 4.2 Environmental Variable Configurations
Environment configurations are managed using a `.env` file, isolating application code from secrets:
*   `DATABASE_URL`: In async formats (`postgresql+asyncpg://<user>:<password>@db-pg:5432/wsn`) for FastAPI, and sync formats (`postgresql://<user>:<password>@db-pg:5432/wsn`) for backend daemons.
*   `MQTT_BROKER`: Set to `mqtt-broker` for local container networking, or a public address for cloud environments.
*   `MQTT_PORT`: Ingestion port (`1883` for unencrypted local connections, `8883` for TLS encrypted cloud connections).
*   `MODEL_DIRECTORY`: Shared directory path pointing to the mounted Docker volume (`/app/models`).

### 4.3 Persistent Storage and Volumes
Two persistent volumes manage files:
1.  `pgdata`: Map to `/var/lib/postgresql/data` to ensure database records persist when containers restart.
2.  `model_share`: Shares ML model pickle files between the `ml-retrain` container and the `api-fastapi` container, enabling the API to load models instantly when promoted.

---

## 5. Cloud Deployment Architecture

This diagram illustrates the cloud network connections and component layout.

```mermaid
graph TD
    %% Public User Boundary
    User["Dashboard User (Browser)"] -- "HTTPS" --> Vercel_Host["Vercel Frontend Cloud CDN"]

    %% Edge Sensor Boundary
    ESP32_Edge["Simulated / Physical ESP32 Node"] -- "MQTTS (TLS 8883)" --> HiveMQ_Cloud["HiveMQ Cloud Managed Broker"]

    %% Private / Serverless Cloud Ingestion
    subgraph Managed_Cloud_API["Managed API Service Layer (Render / Koyeb)"]
        direction LR
        REST_Service["FastAPI API Instance"]
        Ingest_Daemon["Ingestor Daemon (Worker Process)"]
    end

    %% Database Service Boundary
    subgraph Serverless_Database_Layer["Serverless Cloud Database (Neon / Supabase)"]
        Cloud_DB["PostgreSQL 17 Instance"]
    end

    %% Storage Cloud Bucket
    subgraph Object_Storage["Cloud Object Storage (Supabase S3)"]
        Cloud_Bucket["ml-models (Pickle Files Bucket)"]
    end

    %% Network Connections
    HiveMQ_Cloud -- "MQTTS Connection" --> Ingest_Daemon
    Ingest_Daemon -- "SSL Database Connection" --> Cloud_DB
    REST_Service -- "SSL Database Connection" --> Cloud_DB
    REST_Service -- "Read/Write Pickles" --> Cloud_Bucket
    Vercel_Host -- "REST Queries" --> REST_Service
```

### 5.1 Recommended Free Cloud Stack and Quotas

This cloud setup uses free-tier hosting services to run the complete platform without vendor lock-in.

| Component | Target Hosting Service | Free Tier Allowances | Technical Constraints & Mitigations |
| :--- | :--- | :--- | :--- |
| **Database** | **Neon.tech** | 0.5 GiB storage, 1 project branch. | *Constraint*: Compute resources pause after 5 minutes of inactivity.  <br>*Mitigation*: Set up a monitoring cron job (like UptimeRobot) to ping the API `/api/health` endpoint every 4 minutes to keep the instance active. |
| **FastAPI REST API** | **Render.com** | 512 MB RAM, shared CPU, 500 free run-time hours per month. | *Constraint*: Render free web services pause after 15 minutes of inactivity, causing response delays on the first query. <br>*Mitigation*: Set up an external ping service to keep the application active. |
| **Ingestion Worker** | **Koyeb.com** | 512 MB RAM, 1 Nano Instance. | *Constraint*: Koyeb limits resources on free tiers, but does not pause background services, keeping MQTT connections stable. |
| **Frontend UI** | **Vercel** | Unlimited static site deployments, global CDN. | *Constraint*: Personal use only, which fits portfolio requirements. |
| **MQTT Broker** | **HiveMQ Cloud** | 100 concurrent connections, TLS security. | *Constraint*: 10 GB of data transmission per month, which is more than enough for our WSN simulation. |
| **Model Registry Storage** | **Supabase Storage** | 1 GB S3-compatible storage. | *Constraint*: Capped at 2 GB of monthly download bandwidth, which easily handles model file imports. |
| **CI/CD Build System** | **GitHub Actions** | 2,000 build minutes per month. | *Constraint*: Meets all testing and deployment requirements. |

---

## 6. Disaster Recovery & Backup Strategy

### 6.1 Database Backup Strategy
*   **Local Backups**: A cron container runs `pg_dump` daily, saving database backups locally:
    `pg_dump -U postgres -h db-pg -F c -b -v -f /backups/wsn_backup_$(date +%F).dump wsn`
*   **Cloud Backups**: Neon and Supabase provide automated daily database backups with 1-day retention policies on their free tiers.
*   **Backup Verification**: We verify backups quarterly by restoring database files to a local testing container.

### 6.2 Service Recovery Workflow
*   **Ingestion Daemon Failures**: The daemon runs with container restart flags (`restart: always`), automatically reconnecting to the MQTT broker if the service crashes.
*   **Database Inaccessibility**: If the database goes offline, the ingestion service queues incoming telemetry messages in local memory buffer queues for up to 30 minutes, preventing data loss.
*   **Model Pickle Corruption**: If a saved pickle file is corrupted, the API fallback configuration imports the previous active version from the model history registry.

---

## 7. Platform Monitoring and Observability

### 7.1 Prometheus and Grafana Monitoring
*   **Application Metrics**: FastAPI exposes performance metrics (such as request rates, response times, and error codes) on the `/metrics` endpoint using standard libraries.
*   **System Metrics**: Prometheus queries the `/metrics` endpoint on a regular schedule, and Grafana displays performance dashboards tracking API health.
*   **Database Metrics**: The database container exposes runtime metrics (such as connection count, index cache hits, and write latency) using postgres exporters.

### 7.2 Structured Application Logging
*   **Console Logging (Stdout)**: Application logs are written to stdout in structured JSON formats, making them easy for container daemons to collect and parse.
*   **Centralized Log Management**: Local container logs are managed using standard log aggregators (e.g. Loki, CloudWatch), while cloud service providers handle application logging through their respective administrative panels.

---

## 8. Scaling and Production Migration Roadmap

This roadmap outlines the steps to scale the platform from free-tier development environments to managed enterprise infrastructure.

```mermaid
graph TD
    %% Local Dev
    Dev_Stage["Local Dev Stack: Docker Compose, local Mosquitto, local Postgres 17"]
    
    %% Free Cloud Phase
    Free_Cloud_Stage["Free Cloud Stack: Neon DB, Render API, Koyeb Ingestor, HiveMQ Cloud"]
    
    %% Enterprise Scaling Phase
    AWS_Production["AWS Production: Amazon RDS, Amazon ECS, AWS S3, Enterprise HiveMQ Cloud"]

    %% Transitions
    Dev_Stage -- "Milestone 6 Integration" --> Free_Cloud_Stage
    Free_Cloud_Stage -- "Scale Requirements" --> AWS_Production
```

### 8.1 Scaling to Enterprise Infrastructure (AWS/Azure)
*   **Database Scaling**: Migrate the Neon database to Amazon RDS for PostgreSQL, enabling Multi-AZ deployment configurations and automated backups.
*   **Inference Predictions Optimization**: As data scale expands, use database clustering or add the TimescaleDB extension to support higher time-series write and query volumes.
*   **Managed Container Services**: Package the FastAPI API and the background ingestion services into Amazon ECS containers behind Application Load Balancers.
*   **Enterprise Message Brokers**: Upgrade the free HiveMQ instance to a dedicated cluster, managing device credentials and topic access configurations.

### 8.2 Phase 3 Physical Hardware Compatibility
*   The deployment architecture supports physical ESP32 integrations.
*   Physical ESP32 devices connect securely to HiveMQ Cloud over ports `8883` using TLS certificates.
*   The ingestion daemon processes physical node data using the same database structure, identifying devices by their hardware MAC addresses.

---

## 9. Deployment Summary

Phase 2.5 establishes a structured, containerized deployment topology for the WSN platform. Using isolated networks, persistent Docker volumes, and clear environment variables ensures the system operates reliably across both local development environments and cloud hosting services.
