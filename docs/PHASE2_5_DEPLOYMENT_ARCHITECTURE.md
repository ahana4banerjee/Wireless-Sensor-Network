# Phase 2.5 Deployment Architecture Design Document
**Intelligent Wireless Sensor Network (WSN) Platform**  
**Role:** Principal IoT Solutions Architect & Database Architect  
**Status:** Deployed Deployment Blueprint

---

## 1. Overview

### 1.1 Purpose
The Intelligent WSN Platform has evolved from a file-based prototype into an enterprise-grade database-backed platform. Phase 2.5 establishes the deployment structures needed to support this transition. This document outlines the physical, containerized, and cloud-deployed layouts for local development and cloud hosting.

### 1.2 Deployment Philosophy
Our approach to hosting is guided by three principles:
1.  **Isolation**: System components run in isolated containers/networks, communicating over private network interfaces with minimal exposure to the public internet.
2.  **Parity**: The local setup mimics the cloud infrastructure, minimizing deployment differences and configuration issues.
3.  **Portability**: We avoid vendor lock-in by using standard runtime images, container configurations, and database engines. This makes it simple to scale from free cloud tiers to dedicated platforms (like AWS or Azure).

---

## 2. Development Environment Setup

For local testing, developers run database and MQTT broker services alongside the local application processes.

```
 [Developer Host Environment]
       │
       ├── Local Application Services:
       │    ├── FastAPI REST Server (localhost:8000)
       │    ├── Retraining Daemon (training_manager.py)
       │    └── Wokwi ESP32 Browser Simulator
       │
       └── Database & Broker Services:
            ├── Database: PostgreSQL 17 (localhost:5432)
            └── Broker: HiveMQ Public Broker / Mosquitto (localhost:1883)
```

### 2.1 Developer Workflow
*   **Database**: A local PostgreSQL 17 server runs on port `5432`. Developers use desktop tools (such as pgAdmin 4) to inspect tables.
*   **MQTT Broker**: Telemetry packets and check-ins are routed via the HiveMQ public broker (`broker.hivemq.com`), allowing the simulated ESP32 boards to publish data globally.
*   **Application Services**: FastAPI, the background ingestion daemon, and the training manager run as local processes pointing to the database. This speeds up code changes and debugging.
*   **Migration Verification**: Developers test schema updates locally using Alembic before deploying changes to production databases.

---

## 3. Local Deployment Topology

This diagram illustrates the configuration and network connections for local development environments.

```mermaid
graph TD
    %% Local External Ingestion
    Wokwi_Client["ESP32 Simulated Client (Wokwi HTML5)"] -- "MQTT JSON (Port 1883)" --> Container_Mosquitto["mqtt-broker (Mosquitto/HiveMQ)"]

    subgraph Development_Local_Stack["Local Application Context"]
        direction TB
        
        %% Service Containers
        Container_FastAPI["api-fastapi (FastAPI REST Service)"]
        Container_Ingest["backend-ing (Ingestor Daemon)"]
        Container_DB["db-pg (PostgreSQL 17)"]
        Container_ML["ml-retrain (MLOps Scheduler)"]

        %% Persistent Volumes
        Volume_PG["pgdata (PostgreSQL Tables)"]
        Volume_ML["models/ (ML Pickle Files)"]

        %% Connections
        Container_DB --- Volume_PG
        Container_FastAPI --- Volume_ML
        Container_ML --- Volume_ML

        %% Inter-container networks
        Container_Ingest -- "Subscribes to MQTT" --> Container_Mosquitto
        Container_Ingest -- "Writes Telemetry & Twins" --> Container_DB
        Container_FastAPI -- "Queries Twins & Analytics" --> Container_DB
        Container_ML -- "Queries Telemetry Records" --> Container_DB
    end

    %% Client Frontend Access
    User_Browser["Developer Web Browser"] -- "HTTP GET (Port 5173)" --> React_Vite["React Frontend (Vite)"]
    React_Vite -- "Proxy/Fetch (Port 8000)" --> Container_FastAPI
```

---

## 4. Cloud Deployment Architecture (Vercel & Render)

This diagram illustrates the active cloud network connections, hosting boundaries, and active component layout deployed in production.

```mermaid
graph TD
    %% Public User Boundary
    User["Dashboard User (Browser)"] -- "HTTPS" --> Vercel_Host["Vercel Frontend Cloud CDN"]

    %% Edge Sensor Boundary
    ESP32_Edge["Simulated Wokwi ESP32 Node"] -- "MQTT (Port 1883)" --> HiveMQ_Broker["HiveMQ Public Broker"]

    %% Render Cloud Context
    subgraph Render_Cloud_Services["Render Cloud Hosting (Co-Located Region)"]
        direction TB
        REST_Service["FastAPI REST Web Service"]
        Render_DB["Render PostgreSQL 17 Database"]
    end

    %% Network Connections
    HiveMQ_Broker -- "MQTT Sub" --> Ingest_Daemon["Ingestor Daemon (Local/Background)"]
    Ingest_Daemon -- "Write DB Records" --> Render_DB
    REST_Service -- "Private Internal Connection (SSL)" --> Render_DB
    Vercel_Host -- "REST Queries (HTTPS)" --> REST_Service
```

### 4.1 Deployed Cloud Stack and Quotas

The deployed cloud setup uses free-tier hosting services to run the complete platform:

| Component | Deployed Hosting Service | Active Free Tier Quotas | Technical Constraints & Mitigations |
| :--- | :--- | :--- | :--- |
| **Database** | **Render PostgreSQL** | 1 GB storage, PostgreSQL 17 instance. | *Constraint*: Strictly limited to **9 concurrent connections**; expires after 90 days. <br>*Mitigation*: Pool sizes optimized in `database.py` (FastAPI: `pool_size=3`, Retrainer: `pool_size=2`). Run local migrations and seed scripts by temporarily **suspending** the Render web service to release connections. |
| **FastAPI REST API** | **Render.com** | 512 MB RAM, shared CPU, 500 free run-time hours per month. | *Constraint*: Render free web services pause after 15 minutes of inactivity, causing response delays on the first query. <br>*Mitigation*: React client includes fallback loading indicators. Set up a free monitoring cron job (like UptimeRobot) to ping `/api/nodes/active` every 10 minutes. |
| **Frontend UI** | **Vercel** | Unlimited static site deployments, global CDN. | *Constraint*: Personal use only. <br>*Mitigation*: Configured with `DEMO_MODE=True` environment flag to serve historical database telemetry timelines when background MQTT ingestors are offline. |
| **MQTT Broker** | **HiveMQ Broker** | Public test broker (`broker.hivemq.com`). | *Constraint*: Public and unencrypted telemetry data. <br>*Mitigation*: Decoupled geographical city mapping inside database Node Registries. Nodes are referenced strictly by anonymized eFuse MAC hardware identifiers. |

### 4.2 Windows IPv6 and SNI Bypass Setup
When running migrations and database seeders from local Windows development environments, DNS routes external connections to Render Postgres via IPv6, which is dropped.
- **Bypass Rule**: Local `.env.production` files bypass this DNS routing issue by defining the direct IPv4 IP address `35.227.164.209` using the `hostaddr` parameter, while preserving the domain name to satisfy Render's Server Name Indication (SNI) routing rules.
```env
DATABASE_URL="postgresql://user:password@dpg-xxxx.oregon-postgres.render.com/wsn?sslmode=require&hostaddr=35.227.164.209"
```

---

## 5. Scaling and Production Migration Roadmap

This roadmap outlines the steps to scale the platform from free-tier development environments to managed enterprise infrastructure.

```mermaid
graph TD
    %% Local Dev
    Dev_Stage["Local Dev Stack: Local PostgreSQL 17, local Mosquitto, local React"]
    
    %% Free Cloud Phase
    Free_Cloud_Stage["Deployed Cloud Stack: Render PostgreSQL, Render FastAPI, Vercel UI, HiveMQ"]
    
    %% Enterprise Scaling Phase
    AWS_Production["AWS Production: Amazon RDS, Amazon ECS, AWS S3, Enterprise HiveMQ Cloud"]

    %% Transitions
    Dev_Stage -- "Phase 2.5 Migration" --> Free_Cloud_Stage
    Free_Cloud_Stage -- "Scale Requirements" --> AWS_Production
```

### 5.1 Scaling to Enterprise Infrastructure (AWS/Azure)
*   **Database Scaling**: Migrate the Render PostgreSQL database to Amazon RDS for PostgreSQL, enabling Multi-AZ deployment configurations and automated backups.
*   **Managed Container Services**: Package the FastAPI REST gateway and background ingestion subscriber services into Amazon ECS containers behind Application Load Balancers.
*   **Enterprise Message Brokers**: Upgrade the public HiveMQ broker to HiveMQ Cloud Cluster, managing device credentials and topic access configurations via TLS.
*   **Permanent Database Hosting Alternative**: As an intermediate step, migrate database storage to **Neon.tech** (Free Tier), which supports **100 concurrent connections** and eliminates connection exhaustion constraints without requiring manual web service suspensions.
