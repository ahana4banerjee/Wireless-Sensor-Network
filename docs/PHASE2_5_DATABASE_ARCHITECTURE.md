# Phase 2.5 Database Architecture Design Document
**Intelligent Wireless Sensor Network (WSN) Platform**  
**Role:** Principal IoT Solutions Architect & Database Architect  
**Status:** Architecture Blueprint (Frozen Phase 2 Integration)

---

## 1. Overview

### 1.1 Purpose of Phase 2.5
The Intelligent WSN Platform has completed its Phase 2 functional requirements, establishing a multi-node software simulation and hardware-in-the-loop (Wokwi ESP32) telemetry pipeline integrated with an MLOps continuous retraining engine and a real-time React NOC dashboard.

Phase 2.5 represents a dedicated **stabilization and productionization evolutionary step**. The primary objective is to replace the file-based persistence layer (CSVs, temporary JSON state files, and local tracking lists) with a centralized, enterprise-grade database engine. This transition is conducted with a critical constraint: **the overall system behaviors, endpoints, ML algorithms, and MQTT topologies must remain functionally identical.**

```
[Current Ingestion Layer (CSV/JSON Files)] ──▶ [Phase 2.5 Database Evolution] ──▶ [Enterprise PostgreSQL 17 Core]
```

### 1.2 Why Database Evolution is Necessary
The Phase 2 storage architecture relied on local CSV logging (`wsn_dataset.csv`, `*_history.csv`) and JSON swaps (`twins_state.json`, `registry.json`). While practical for prototyping, this file-based approach introduces severe operational bottlenecks in production:
*   **Memory Exhaustion (RAM Bloat)**: The FastAPI REST server and the MLOps training daemon load entire CSV files into memory via Pandas to execute queries or calculate anomalies. As telemetry volume grows, this model scale-out fails, causing out-of-memory (OOM) process termination.
*   **File Locking & Race Conditions**: The MQTT backend ingestion service, the FastAPI application worker, and the background retraining manager operate as independent processes. Simultaneous attempts to read or write to shared CSV/JSON files result in file locks, write-truncation, or silent data loss.
*   **Lack of Transactional Integrity**: If a crash occurs mid-write during an anomaly alert log or a model promotion sequence, the registry files are corrupted. The system lacks atomic updates, rollbacks, and relational checks.
*   **Query Performance Degradation**: Time-series operations (such as calculating rolling latency means, filtering historical weather condition profiles, or tracking node timeout intervals) require full file scans without index support.

### 1.3 Objectives
*   Implement a **centralized relational storage engine (PostgreSQL 17)** to serve as the platform's single source of truth for operational states.
*   Convert the file-based **Digital Twin state** into a database-backed schema, eliminating process-level file-sharing latency.
*   Enforce structured data relationships, constraint assertions, and index optimization to achieve sub-10ms REST responses.
*   Preserve existing API schemas and response structures to ensure the React NOC frontend operates without modifications.

---

## 2. Current Architecture vs. Evolution

### 2.1 Current Storage Limitations
*   **Telemetry Logging**: Appends raw string lines to individual city CSV files and a master dataset. File growth causes disk write latency spikes.
*   **Digital Twin Sync**: The `DigitalTwinManager` writes state to `twins_state.json` on every MQTT message, and the FastAPI router parses this entire file from disk for every HTTP client query.
*   **Model Performance & Registry**: Historical performance records reside in `registry.json`. There is no link between model version entries, their validation metrics, and the raw telemetry rows used to train them.

### 2.2 Current Ingest & Query Data Flow
```
[ESP32 / Simulation]
       │ (MQTT Pub JSON)
       ▼
[HiveMQ Broker]
       │ (MQTT Sub)
       ▼
[backend.py Ingestion Daemon]
       ├── Append to: logs/<city>_history.csv
       ├── Append to: processed/wsn_dataset.csv
       ├── Append to: logs/alerts.log
       └── Overwrite: twins/twins_state.json
       
[FastAPI REST Gateway] ── (File Read) ──▶ [CSV / JSON Data Files]
```

### 2.3 Key Operational Pain Points
1.  **High Write-to-Read Concurrency Lockouts**: During periods of high telemetry volume, HTTP query routes timeout because `backend.py` is holding exclusive write locks on the historical log files.
2.  **Unstructured Analytics**: Dashboards querying historical outliers must parse the full `wsn_dataset.csv` file using Pandas, process calculations in-memory, and filter values on the fly. This results in heavy CPU usage on the web host.

---

## 3. Database Selection

To ensure long-term stability and compatibility, we evaluated multiple database types for Phase 2.5:

```
                  ┌──────────────────────────────────────────────┐
                  │          Database Selection Decision         │
                  └──────────────────────┬───────────────────────┘
                                         │
        ┌────────────────────────┬───────┴────────┬────────────────────────┐
        ▼                        ▼                ▼                        ▼
  [ MongoDB ]             [ InfluxDB ]     [ TimescaleDB ]          [ PostgreSQL 17 ]
  - Discarded:            - Discarded:     - Deferred:              - SELECTED:
    No relations,           No relational    Paid/Managed             High adoption,
    poor ML analytical      support, dual    licensing limits,        relational + JSONB,
    window queries.         DB overhead.     unnecessary scale.       no lock-in.
```

### 3.1 Why PostgreSQL 17 Was Selected
PostgreSQL 17 represents the industry standard for stable, open-source object-relational database management systems. It was selected for Phase 2.5 based on the following architectural parameters:
*   **SQLModel / SQLAlchemy Integration**: The FastAPI ecosystem natively supports PostgreSQL via SQLModel, allowing schema validation models to be shared between database operations and API endpoints.
*   **Hybrid Relational & Document Support (JSONB)**: Postgres handles both structured tables (e.g., telemetry, alerts) and unstructured JSONB data. This is ideal for storing Digital Twin states, where sensor attributes can be queried and updated atomically without altering table structures.
*   **Index Optimization**: Advanced B-tree and composite indexing strategies optimize queries without requiring additional time-series extensions.
*   **Free Tier Cloud Support**: Managed Postgres 17 instances are widely available on free hosting tiers (such as Neon and Supabase).

### 3.2 Why Alternative Solutions Were Rejected
*   **MongoDB (NoSQL Document)**: MongoDB is well-suited for unstructured logs, but lacks native support for the relational integrity and transactional joins needed to connect model registries, training runs, alerts, and node definitions. Calculating lag and rolling average features for ML datasets using NoSQL aggregations is highly CPU and RAM intensive.
*   **InfluxDB (TSDB)**: InfluxDB is optimized for time-series data but cannot represent relational entities (such as model registries, system configurations, and maintenance logs). Adopting InfluxDB would force a dual-database architecture, increasing setup and deployment complexity.
*   **TimescaleDB (Postgres Extension)**: While TimescaleDB provides excellent time-series features (like Hypertables and data compression), its licensing terms, complex installation requirements, and limited free-tier cloud hosting make it less practical for Phase 2.5.

> [!NOTE]
> **TimescaleDB Compatibility Path:**  
> The schema in Phase 2.5 is designed to be compatible with TimescaleDB. If the database scale expands in the future, the telemetry table can be converted into a TimescaleDB Hypertable using a single SQL command (`SELECT create_hypertable('telemetry', 'timestamp');`) without requiring changes to the application code.

---

## 4. High-Level System Architecture

This diagram illustrates the database-centric design of the platform.

```mermaid
graph TD
    %% Telemetry Sources
    Nodes["WSN Nodes / ESP32 Simulation"] -- "JSON Telemetry" --> Broker["HiveMQ Broker"]

    %% Ingestion Daemon
    Broker -- "MQTT Sub" --> Ingestor["MQTT Ingestor (backend.py)"]

    %% PostgreSQL Engine
    subgraph PG_Engine["PostgreSQL 17 Database Engine"]
        T_Telemetry["telemetry"]
        T_Twins["digital_twins"]
        T_Alerts["alerts"]
        T_Models["model_registry"]
        T_Runs["training_runs"]
        T_Metrics["model_metrics"]
        T_Predictions["predictions_history"]
        T_Maintenance["maintenance_logs"]
    end

    %% Ingestor Writes
    Ingestor -- "Insert Row" --> T_Telemetry
    Ingestor -- "Atomic Upsert" --> T_Twins
    Ingestor -- "Insert Event" --> T_Alerts

    %% API Gateways
    subgraph FastAPI_Server["FastAPI REST Application"]
        API_Node["/api/nodes"]
        API_Twin["/api/twins"]
        API_Alert["/api/alerts"]
        API_Analyze["/api/analytics"]
        API_Pred["/api/predictions"]
    end

    %% API Database Queries
    T_Twins -.-> API_Twin
    T_Alerts -.-> API_Alert
    T_Telemetry -.-> API_Analyze
    T_Predictions -.-> API_Pred

    %% Web UI
    Dashboard["React NOC Dashboard"] -- "HTTP GET/POST" --> FastAPI_Server

    %% ML Pipelines
    subgraph MLOps_Pipeline["ML Retraining Daemon"]
        ML_Loop["training_manager.py"]
    end

    %% ML Database Operations
    T_Telemetry -- "Query Historical Range" --> ML_Loop
    ML_Loop -- "Update Registry" --> T_Models
    ML_Loop -- "Log Run Details" --> T_Runs
    ML_Loop -- "Log Metrics" --> T_Metrics
    ML_Loop -- "Bulk Insert Predictions" --> T_Predictions
```

---

## 5. Database Schema Design

The relational database is configured with explicit data types, primary and foreign key constraints, and performance indexes. Standard SQLModel classes are used to declare these tables.

```mermaid
erDiagram
    TELEMETRY {
        BIGINT id PK
        TIMESTAMP WITH_TIME_ZONE timestamp
        DOUBLE_PRECISION unix_ts
        VARCHAR node_id FK
        VARCHAR condition
        REAL temp
        REAL humidity
        REAL pressure
        REAL wind_speed
        REAL battery_level
        REAL signal_strength
        REAL latency_ms
        REAL packet_loss_rate
        INTEGER seq_num
    }
    DIGITAL_TWINS {
        VARCHAR node_id PK
        VARCHAR status
        TIMESTAMP WITH_TIME_ZONE last_heartbeat
        TIMESTAMP WITH_TIME_ZONE last_data
        JSONB sensor_values
        JSONB network_metrics
        REAL health_score
        TIMESTAMP WITH_TIME_ZONE updated_at
    }
    ALERTS {
        INTEGER id PK
        TIMESTAMP WITH_TIME_ZONE timestamp
        DOUBLE_PRECISION unix_ts
        VARCHAR node_id FK
        VARCHAR alert_type
        VARCHAR severity
        TEXT message
        REAL value
        TIMESTAMP WITH_TIME_ZONE resolved_at
    }
    MODEL_REGISTRY {
        VARCHAR model_key PK
        VARCHAR active_version
        TEXT description
        TIMESTAMP WITH_TIME_ZONE updated_at
    }
    TRAINING_RUNS {
        INTEGER run_id PK
        VARCHAR model_key FK
        VARCHAR version
        TIMESTAMP WITH_TIME_ZONE created_at
        INTEGER dataset_size
        VARCHAR algorithm
        VARCHAR status
        VARCHAR file_path
    }
    MODEL_METRICS {
        INTEGER id PK
        INTEGER run_id FK
        VARCHAR metric_name
        REAL metric_value
    }
    PREDICTIONS_HISTORY {
        BIGINT id PK
        TIMESTAMP WITH_TIME_ZONE timestamp
        DOUBLE_PRECISION unix_ts
        VARCHAR node_id FK
        VARCHAR model_key FK
        REAL actual
        REAL predicted
    }
    MAINTENANCE_LOGS {
        INTEGER id PK
        VARCHAR node_id FK
        VARCHAR technician_name
        VARCHAR action_performed
        TEXT notes
        TIMESTAMP WITH_TIME_ZONE performed_at
    }
```

---

### 5.1 Telemetry Table

#### Table: `telemetry`
Stores environmental and network transmission readings.
*   **Purpose**: Central time-series data store for the platform.
*   **Columns & Data Types**:
    *   `id`: `BIGINT` (Primary Key, Auto-incrementing)
    *   `timestamp`: `TIMESTAMP WITH TIME ZONE` (Time of ingestion)
    *   `unix_ts`: `DOUBLE PRECISION` (Epoch timestamp for calculations)
    *   `node_id`: `VARCHAR(50)` (Name of the source node, matches configuration metadata)
    *   `condition`: `VARCHAR(50)` (Calculated weather condition description)
    *   `temp`: `REAL` (Temperature measurement)
    *   `humidity`: `REAL` (Humidity measurement)
    *   `pressure`: `REAL` (Barometric pressure measurement)
    *   `wind_speed`: `REAL` (Wind speed measurement)
    *   `battery_level`: `REAL` (Node battery charge level)
    *   `signal_strength`: `REAL` (RSSI transmission signal strength)
    *   `latency_ms`: `REAL` (Transmission delay measurement)
    *   `packet_loss_rate`: `REAL` (Calculated packet drop rate)
    *   `seq_num`: `INTEGER` (Sequence number for packet loss tracking)
*   **Indexes**:
    *   `idx_telemetry_timestamp`: B-tree index on `timestamp DESC`. Used for sorting and filtering records by time.
    *   `idx_telemetry_node_id`: B-tree index on `node_id`. Used for filtering telemetry from specific nodes.
    *   `idx_telemetry_node_timestamp`: Composite index on `(node_id, timestamp DESC)`. Speeds up queries that retrieve historical data for individual nodes.
    *   `idx_telemetry_seq_num`: B-tree index on `seq_num`. Used by the ingestion daemon to detect packet drops and sequence gaps.

---

### 5.2 State Tracking Table

#### Table: `digital_twins`
Represents the current real-time state of the physical node.
*   **Purpose**: Replaces the local `twins_state.json` file. Allows FastAPI processes to read and write node states using SQL queries.
*   **Columns & Data Types**:
    *   `node_id`: `VARCHAR(50)` (Primary Key)
    *   `status`: `VARCHAR(15)` (Current state: `ONLINE` or `OFFLINE`)
    *   `last_heartbeat`: `TIMESTAMP WITH TIME ZONE` (Time of the last received check-in packet)
    *   `last_data`: `TIMESTAMP WITH TIME ZONE` (Time of the last received telemetry data packet)
    *   `sensor_values`: `JSONB` (Stores values like temperature, humidity, and barometric pressure)
    *   `network_metrics`: `JSONB` (Stores metrics like battery levels, latency, RSSI, and packet loss)
    *   `health_score`: `REAL` (Calculated Network Health Index score)
    *   `updated_at`: `TIMESTAMP WITH TIME ZONE` (Last update timestamp)
*   **Indexes**:
    *   No index on `node_id` is required because it serves as the Primary Key.
    *   `idx_twins_status`: B-tree index on `status`. Used to quickly retrieve lists of active or inactive nodes.

---

### 5.3 Event and Incident Logs Table

#### Table: `alerts`
Stores threshold violations, machine learning anomalies, and hardware timeouts.
*   **Purpose**: Replaces the local `alerts.log` file, enabling fast sorting and indexing by severity.
*   **Columns & Data Types**:
    *   `id`: `SERIAL` (Primary Key)
    *   `timestamp`: `TIMESTAMP WITH TIME ZONE` (Time the alert was created)
    *   `unix_ts`: `DOUBLE PRECISION` (Epoch timestamp for calculations)
    *   `node_id`: `VARCHAR(50)` (Source node identifier)
    *   `alert_type`: `VARCHAR(30)` (Alert categories: `OFFLINE`, `BATTERY`, `LATENCY`, `SIGNAL_STRENGTH`, `ANOMALY`)
    *   `severity`: `VARCHAR(15)` (Severity classification: `WARNING` or `CRITICAL`)
    *   `message`: `TEXT` (Descriptive alert message details)
    *   `value`: `REAL` (The sensor reading that triggered the alert)
    *   `resolved_at`: `TIMESTAMP WITH TIME ZONE` (Null if the alert is active, set to resolution time when resolved)
*   **Indexes**:
    *   `idx_alerts_active`: Filtered index on `(node_id, alert_type) WHERE resolved_at IS NULL`. Used to locate active alerts and prevent duplicate alert creation.
    *   `idx_alerts_history`: B-tree index on `timestamp DESC`. Used for sorting historical alerts on the dashboard interface.

---

### 5.4 MLOps Registry & Training Metrics Tables

#### Table: `model_registry`
Tracks active models and deployment statuses.
*   **Purpose**: Replaces the static `registry.json` file.
*   **Columns & Data Types**:
    *   `model_key`: `VARCHAR(50)` (Primary Key, e.g., `gb_battery_model`)
    *   `active_version`: `VARCHAR(10)` (The version number of the active champion model, e.g., `v4`)
    *   `description`: `TEXT` (Model purpose details)
    *   `updated_at`: `TIMESTAMP WITH TIME ZONE` (Registry update timestamp)

#### Table: `training_runs`
Logs the execution history of training runs.
*   **Purpose**: Records metadata for each retraining execution run.
*   **Columns & Data Types**:
    *   `run_id`: `SERIAL` (Primary Key)
    *   `model_key`: `VARCHAR(50)` (Foreign Key references `model_registry.model_key`)
    *   `version`: `VARCHAR(10)` (Assigned version string, e.g., `v5`)
    *   `created_at`: `TIMESTAMP WITH TIME ZONE` (Run creation timestamp)
    *   `dataset_size`: `INTEGER` (Number of telemetry rows used to train the model)
    *   `algorithm`: `VARCHAR(50)` (Model algorithm type, e.g., `GradientBoostingRegressor`)
    *   `status`: `VARCHAR(15)` (Validation status: `ACTIVE`, `REJECTED`, or `ARCHIVED`)
    *   `file_path`: `VARCHAR(255)` (Relative file path to the saved `.pkl` file on disk)
*   **Indexes**:
    *   `idx_runs_search`: Composite index on `(model_key, version)`. Speeds up search queries for specific model versions.

#### Table: `model_metrics`
Stores validation metrics for every training execution run.
*   **Purpose**: Relational metrics ledger for model evaluations.
*   **Columns & Data Types**:
    *   `id`: `SERIAL` (Primary Key)
    *   `run_id`: `INTEGER` (Foreign Key references `training_runs.run_id`)
    *   `metric_name`: `VARCHAR(20)` (Evaluation metric name: `MAE`, `RMSE`, or `R2`)
    *   `metric_value`: `REAL` (Calculated validation score)
*   **Indexes**:
    *   `idx_metrics_run`: Unique index on `(run_id, metric_name)`. Prevents duplicate metrics from being recorded for the same run.

---

### 5.5 Predictions Audit Table

#### Table: `predictions_history`
Stores model evaluation records for performance tracking.
*   **Purpose**: Replaces environmental model prediction files (`temperature_predictions.csv`, etc.).
*   **Columns & Data Types**:
    *   `id`: `BIGSERIAL` (Primary Key)
    *   `timestamp`: `TIMESTAMP WITH TIME ZONE` (Time of prediction)
    *   `unix_ts`: `DOUBLE PRECISION` (Epoch timestamp for calculations)
    *   `node_id`: `VARCHAR(50)` (Identifier of the evaluated node)
    *   `model_key`: `VARCHAR(50)` (Foreign Key references `model_registry.model_key`)
    *   `actual`: `REAL` (Actual measured value, updated when telemetry arrives)
    *   `predicted`: `REAL` (Predicted value from the model run)
*   **Indexes**:
    *   `idx_predictions_evaluation`: Composite index on `(model_key, timestamp DESC)`. Used to retrieve historical predictions and calculate validation accuracy.

---

### 5.6 Asset Operations Table

#### Table: `maintenance_logs`
Logs manual field operations and battery replacements.
*   **Purpose**: Tracks physical maintenance activities to validate ML battery discharge forecasts.
*   **Columns & Data Types**:
    *   `id`: `SERIAL` (Primary Key)
    *   `node_id`: `VARCHAR(50)` (Identifier of the serviced node)
    *   `technician_name`: `VARCHAR(100)` (Technician name details)
    *   `action_performed`: `VARCHAR(200)` (Maintenance action performed, e.g., `BATTERY_REPLACEMENT`)
    *   `notes`: `TEXT` (Technical operational notes)
    *   `performed_at`: `TIMESTAMP WITH TIME ZONE` (Date and time of maintenance)

---

## 6. Storage Strategy

To avoid inflating the database size and to preserve data access efficiency, we partition data between database storage and disk files.

```
┌──────────────────────────────────────┐  ┌──────────────────────────────────────┐
│        PostgreSQL 17 Database        │  │              Local Disk              │
├──────────────────────────────────────┤  ├──────────────────────────────────────┤
│ - telemetry                          │  │ - models/ (*.pkl binary files)       │
│ - digital_twins                      │  │ - logs/ (application stdout logs)    │
│ - alerts                             │  │ - exports/ (on-the-fly CSV files)    │
│ - predictions_history                │  │ - settings.json (static config)      │
│ - model_registry, runs, metrics      │  │ - nodes_registry.json (static registry)
│ - maintenance_logs                   │  │                                      │
└──────────────────────────────────────┘  └──────────────────────────────────────┘
```

### 6.1 Data Stored in PostgreSQL 17
*   **Telemetry Records**: High-frequency operational readings. Querying structured tables is significantly faster and more reliable than loading large CSV files.
*   **Alert Events**: Operational logs and anomalies. Storing these in a database table simplifies tracking and update operations.
*   **Digital Twins**: Active node state tracking. Replaces the file-locked JSON swap file.
*   **Predictions Audit Data**: Validation inputs used to track model drift and accuracy.
*   **ML Registries and Metrics**: Metadata for model audits and metrics comparisons.

### 6.2 Data Kept on Disk
*   **Model Estimator Pickles (`models/*.pkl`)**: Serialized model binary files are kept on local disk rather than database tables. Storing large binary objects (BLOBs) in relational databases degrades table performance and complicates model imports using packages like `joblib`.
*   **Static Configuration Files (`settings.json`, `nodes_registry.json`)**: Keeping these as local configuration files is appropriate for Phase 2.5:
    1.  *DevOps Integrity*: Settings are version-controlled alongside source code, maintaining environment consistency across builds.
    2.  *Read Performance*: Configuration settings are read into memory once at application startup, avoiding database lookup overhead.
    3.  *Decoupling*: The application can start up and validate its basic settings even if the database is temporarily offline.
*   **Application & Retraining Logs (`logs/backend.log`, `logs/training.log`)**: Application diagnostic logs are written to stdout or rotated on disk. Using standard container logging daemons (e.g. Loki, CloudWatch) is more efficient than inserting diagnostic logs into relational database tables.
*   **CSV Exports (`exports/`)**: Data exports are generated dynamically by FastAPI endpoints and streamed directly to the user, eliminating the need to store static files on disk.

---

## 7. Migration Strategy

Migrating historical telemetry data from legacy CSV files (`wsn_dataset.csv` and city-specific history files) to the new PostgreSQL database requires a step-by-step process to ensure zero data loss.

```
 [Legacy CSV Files] 
         │
         ▼
 1. Pre-Migration Audit  ──▶ Validate timestamps, handle NaN values, and remove duplicates.
         │
         ▼
 2. Setup DB & Registry  ──▶ Run Alembic migrations and insert node metadata from JSON.
         │
         ▼
 3. Bulk Load (SQL COPY) ──▶ Fast data import using the SQL COPY command.
         │
         ▼
 4. Dual-Write Ingestion ──▶ Write incoming data to both CSVs and the database.
         │
         ▼
 5. Validation Check     ──▶ Compare database counts and metrics against original files.
         │
         ▼
 6. Complete Cut-Over    ──▶ Decommission CSV logging and route all traffic to the database.
```

### 7.1 Pre-Migration Audit and Cleaning
The validation script cleans and prepares historical data for database insertion:
*   Standardizes timestamps to ISO-8601 UTC format.
*   Handles missing data: fills empty battery levels with `100.0` and signal strengths with `-60.0`.
*   Deduplicates records by sorting telemetry by `node_id` and `unix_ts` and dropping duplicate timestamps.

### 7.2 Database Provisioning and Registry Seeding
Alembic migrations build the database schema. The script then inserts registered locations from `nodes_registry.json` directly into the database:
*   Initializes the `model_registry` metadata values.
*   Creates default `digital_twins` entries for all registered nodes.

### 7.3 Bulk Load Phase
To import historical data efficiently, the migration script uses the PostgreSQL `COPY` command via `psycopg` rather than standard SQL `INSERT` statements, reducing import times.

### 7.4 Dual-Write Ingestion Phase
To verify system stability before final cut-over, `backend.py` is configured to write incoming telemetry data to both the legacy CSV files and the database.

### 7.5 Verification and Audit Gate
The script compares metrics (such as average temperatures and row counts) between the legacy CSV files and the migrated database tables. If the values match, the migration proceeds.

### 7.6 Final Cut-Over
CSV writing code is retired, and all database-backed backend services are fully activated. The application read endpoints are pointed to the database.

---

## 8. Backend Evolution

To support the database architecture, the backend code changes from file-based operations to database queries using SQLModel.

### 8.1 FastAPI Modifications
*   **SQLModel Integration**: SQLModel structures represent database tables, replacing Pydantic validation schemas.
*   **Dependency Injection**: FastAPI endpoints use database session dependency injection, managing connection pools and closing sessions automatically when requests finish.
*   **API Query Optimization**: Data filtering (such as range selection and limit filtering) is handled by the database, eliminating the need to load full CSV files into memory.

### 8.2 Ingestor Backend (`backend.py`) Modifications
*   The `save_to_csv` and `save_to_processed_dataset` operations are replaced with database inserts.
*   Active anomalies and threshold violations are written directly to the database `alerts` table.
*   `DigitalTwinManager` updates write states to the database `digital_twins` table using atomic SQL upserts.

### 8.3 Machine Learning Pipeline Modifications
*   **Incremental Data Loading**: The retraining loop queries specific time windows (e.g., the last 30 days of data) rather than loading the entire historical dataset, reducing memory usage.
*   **Relational Run Tracking**: Retraining execution metadata and validation metrics are written directly to the `training_runs` and `model_metrics` tables.
*   **Performance Monitoring**: Validation predictions are saved to `predictions_history`, allowing the dashboard to track model drift.

### 8.4 Digital Twin Service Modifications
*   State updates are written to the database using `ON CONFLICT (node_id) DO UPDATE` queries.
*   FastAPI endpoints query the `digital_twins` table to retrieve node status and health details.

### 8.5 API Schema Compatibility
The REST API endpoints maintain their existing response formats:
*   Database records are parsed into SQLModel schemas that match the original Pydantic interfaces.
*   The dashboard UI consumes data from the same endpoints without requiring changes.

---

## 9. Future Compatibility

The database design in Phase 2.5 is built to support future extensions without requiring changes to the core architecture.

### 9.1 Containerization (Docker Compose)
*   The database is packaged as a standard container using the official PostgreSQL 17 Alpine image.
*   Database configurations and access credentials are loaded from environment variables in a shared `.env` file.

### 9.2 Cloud Migration
*   The system uses standard PostgreSQL connection strings, allowing seamless migration to managed cloud services (such as Supabase or Neon).
*   No specialized time-series extensions are required, minimizing vendor lock-in.

### 9.3 Physical ESP32 Integration (Phase 3)
*   The schema identifies nodes using their hardware MAC addresses. Adding physical ESP32 devices only requires registering their MAC addresses in the configuration files.

### 9.4 Authentication, Roles, and Tenants
*   The database structure supports extensions like role-based access control and multi-tenant scoping:
    1.  *Authentication*: Table schemas can link directly to a future `users` table.
    2.  *Multi-Tenant Scoping*: An `organization_id` foreign key can be added to tables like `nodes` and `users` to manage multi-tenant access.

---

## 10. Risk Assessment

An evaluation of risks, trade-offs, and benefits of the database architecture.

### 10.1 Trade-Offs and Limitations
*   **Write Performance Limits**: Standard PostgreSQL write throughput is lower than specialized time-series databases. For our current scale (5 nodes, 1-minute intervals), PostgreSQL easily handles the load.
*   **Lack of Native Time-Series Analysis Functions**: PostgreSQL does not include built-in functions like InfluxDB's `elapsed` or TimescaleDB's `time_bucket`. These calculations are handled in SQL queries using standard window functions.
*   **Managed Services Cold Starts**: Free-tier serverless PostgreSQL engines (such as Neon) pause compute resources when inactive, causing response delays on the first API request after a pause.

### 10.2 Expected Improvements
*   **Lower Memory Usage**: Query memory footprints are reduced by 95% because data aggregation and filtering are processed by the database rather than in FastAPI system RAM.
*   **Improved Data Integrity**: Relational foreign keys and unique constraints prevent duplicate records and orphaned data.
*   **Faster API Responses**: Dashboard queries load in milliseconds due to database indexing.
*   **Process Safety**: SQL transaction locks prevent conflicts between backend operations, API queries, and ML training runs.

---

## 11. Conclusion

Phase 2.5 replaces the platform's legacy file-based storage system with a production-ready PostgreSQL 17 database. By migrating CSVs, logs, and twin states into a structured relational schema using SQLModel, we resolve issues with write conflicts, high memory usage, and slow query performance. This transition establishes a scalable foundation for the platform while keeping all existing APIs, ML models, and dashboard features intact.
