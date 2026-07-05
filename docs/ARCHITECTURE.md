# System Architecture & Technical Specifications

This document defines the architectural blueprint, data flow designs, sequence interactions, database schemas, and communication protocols of the Intelligent Wireless Sensor Network (WSN) Platform.

---

## 1. System Layers Architecture

The platform enforces a decoupled, service-oriented architecture. Only the telemetry generation source changes across development phases; all downstream components remain identical.

```text
┌────────────────────────────────────────────────────────────────────────┐
│                        1. TELEMETRY SOURCE LAYER                       │
│  - Phase 1: Python Virtual Processes (OpenWeather API seed)             │
│  - Phase 2: Virtual ESP32 microcontrollers inside Wokwi Browser Sandbox│
│  - Phase 3: Physical ESP32 DevKitC v4 (C++ compilation target)          │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼ MQTT / TCP (Port 1883)
┌────────────────────────────────────────────────────────────────────────┐
│                        2. COMMUNICATION LAYER                          │
│  - Message transport over TCP via MQTT brokers                         │
│  - wsn_ahana_2026/<node_id>/data ➔ Telemetry JSON payload               │
│  - wsn_ahana_2026/<node_id>/status ➔ Heartbeat check-in packet         │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼ Socket Ingestion (paho-mqtt)
┌────────────────────────────────────────────────────────────────────────┐
│                      3. INGESTION & DATA LAYER                         │
│  - backend.py daemon subscribing to broker queues                      │
│  - Watchdog timers tracking check-in delays                            │
│  - PostgreSQL 17 relational database persistence (SQLModel / Alembic)  │
│  - Persistent Digital Twin layer synced to the digital_twins DB table  │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼ SQL / SQLAlchemy Engine
┌────────────────────────────────────────────────────────────────────────┐
│                 4. REST GATEWAY & MLOPS RETRAINING                     │
│  - FastAPI REST Gateway (Uvicorn web host)                             │
│  - Continuous Learning retraining manager (training_manager.py)       │
│  - Serialized scikit-learn model files (models/*.pkl)                  │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼ HTTP / REST endpoints
┌────────────────────────────────────────────────────────────────────────┐
│                          5. PRESENTATION LAYER                         │
│  - React Single Page Application (Vite project)                        │
│  - NOC style dashboard (Mission Control, SVG Topology, MLOps, ODSS)    │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Component Responsibilities

### 2.1 Node Registry
*   **Location**: `configs/nodes_registry.json`
*   **Role**: Serves as the fleet directory. Maps hardware MAC addresses to geographical locations (cities), coordinates, and sensor configurations.
*   **Decoupling Rationale**: Firmware does not know its city or coordinates; it simply reads its eFuse MAC and publishes it. The backend maps the MAC to the location on packet arrival.

### 2.2 Generic Firmware
*   **Location**: `firmware/`
*   **Role**: Written in embedded C++. Instantiates DHT22 and BMP180 sensor components, connects to Wi-Fi, synchronizes time via NTP, parses configurations via MQTT, and publishes JSON telemetry packages.

### 2.3 Ingestor Backend & Watchdog
*   **Location**: `src/backend.py`
*   **Role**: Subscribes to the MQTT broker, parses telemetry JSON structures, inserts records into the `telemetry` table in PostgreSQL, monitors node heartbeats, and flags timeout states via watchdog thresholds.

### 2.4 Digital Twin Manager
*   **Location**: `src/utils/digital_twin_manager.py` (Persisted to the `digital_twins` PostgreSQL table)
*   **Role**: Thread-safe database-backed twin engine. Translates asynchronous MQTT packets into twin models, storing coordinates, statuses, merged sensor configurations, and communication parameters as JSONB attributes.

### 2.5 ML Retraining Manager
*   **Location**: `src/ml/training_manager.py`
*   **Role**: MLOps continuous learning coordinator. Runs as a background daemon, monitors database sample sizes, and triggers validation-gated retraining runs, logging metrics and predictions history straight to PostgreSQL.

---

## 3. Database Schema Blueprint

The persistence layer is managed using **SQLModel** (built on SQLAlchemy and Pydantic) and schema evolutions are tracked using **Alembic**.

```mermaid
erDiagram
    digital_twins {
        string node_id PK
        string location
        string status
        datetime last_seen
        float latitude
        float longitude
        jsonb sensor_values
        jsonb network_metrics
        float health_score
        datetime updated_at
    }
    telemetry {
        int id PK
        datetime timestamp
        float unix_ts
        string node_id
        float temperature
        float humidity
        float pressure
        float wind_speed
        float battery_level
        float signal_strength
        float latency_ms
        float packet_loss_rate
        int anomaly_flag
    }
    alerts {
        int id PK
        datetime timestamp
        float unix_ts
        string node_id
        string alert_type
        string severity
        string message
        float value
        datetime resolved_at
    }
    model_registry {
        string model_key PK
        string active_version
        string description
        datetime updated_at
    }
    training_runs {
        int run_id PK
        string model_key FK
        string version
        datetime created_at
        int dataset_size
        string algorithm
        string status
        string file_path
    }
    model_metrics {
        int id PK
        int run_id FK
        string metric_name
        float metric_value
    }
    predictions_history {
        int id PK
        datetime timestamp
        float unix_ts
        string node_id
        string model_key FK
        float actual
        float predicted
    }

    model_registry ||--o{ training_runs : "has"
    training_runs ||--o{ model_metrics : "logs"
    model_registry ||--o{ predictions_history : "records"
```

---

## 4. Communication Flows & Schema

### 4.1 MQTT Telemetry Schema (`wsn_ahana_2026/<node_id>/data`)
Nodes publish telemetry packages containing ambient weather and network diagnostics:
```json
{
  "node_id": "24:0a:c4:08:32:01",
  "seq": 42,
  "uptime": 1284,
  "battery_level": 98.40,
  "signal_strength": -64.0,
  "temp": 27.50,
  "humidity": 55.0,
  "pressure": 1012.00,
  "wind_speed": 4.50
}
```

### 4.2 MQTT Status Heartbeat Schema (`wsn_ahana_2026/<node_id>/status`)
Nodes publish status notifications every 20 seconds:
```json
{
  "node_id": "24:0a:c4:08:32:01",
  "status": "ONLINE",
  "firmware": "2.1.0"
}
```

---

## 5. Digital Twin Lifecycle

The twin transitions between state flags based on packet intervals:

```mermaid
stateDiagram-v2
    [*] --> OFFLINE : Registry Scaffold
    OFFLINE --> ONLINE : Receive Data/Status (Heartbeat Active)
    ONLINE --> ONLINE : Data Received (Recalculate Health & Diagnostics)
    ONLINE --> OFFLINE : Watchdog Timeout (No packets > 45s)
    OFFLINE --> ONLINE : Receive Data/Status
```

---

## 6. Machine Learning & Forecasting Pipelines

### 6.1 Continuous Retraining Pipeline
Retraining is validation-gated. A candidate model is promoted to active champion only if it proves superior accuracy.

```mermaid
graph TD
    A[training_manager.py Daemon] --> B{retraining conditions met?}
    B -- No --> C[Wait 15s / Skip]
    B -- Yes (DB count >= min_samples) --> D[Train Candidate Model on 80% Fold]
    D --> E[Evaluate Champion vs Candidate on 20% validation fold]
    E --> F{R² Candidate > R² Champion?}
    F -- No --> G[Reject Candidate / Status: REJECTED]
    F -- Yes --> H[Promote Candidate / Status: ACTIVE]
    H --> I[Overwrite canonical model.pkl file]
    I --> J[Insert TrainingRun, ModelMetrics, and PredictionsHistory to DB]
```

### 6.2 Prediction & Operational Decision Support Flow
The system processes forecasts autoregressively, feeding environmental and network projections into a deterministic decision engine.

```mermaid
sequenceDiagram
    autonumber
    participant Client as React Dashboard
    participant API as FastAPI REST Server
    participant Engine as Forecast Engine (forecast_engine.py)
    participant Model as Saved Models (models/*.pkl)
    
    Client->>API: GET /api/predictions/forecast/{node_id}
    API->>Engine: Resolve latest node telemetry & RSSI slope
    loop For h = 0 to 72 (in 3-hour steps)
        Engine->>Model: Predict Temperature (temp_model.pkl)
        Model-->>Engine: Temperature Forecast
        Engine->>Model: Predict Humidity (humidity_model.pkl)
        Model-->>Engine: Humidity Forecast
        Engine->>Engine: Apply linear battery decay (B_h = B - rate * h)
        Engine->>Engine: Extrapolate RSSI (S_h = S + slope * h)
        Engine->>Model: Predict Latency & Packet Loss
        Model-->>Engine: Latency & Packet Loss Forecasts
        Engine->>Engine: Calculate Network Health Score (NHI)
        Engine->>Engine: Assess Risk Levels & Rule-Based Directives
    end
    Engine->>API: Compile Timeline & Operational Insights JSON
    API-->>Client: Return NodeForecastDetail Response
```

---

## 7. Sequence Diagram: Live Data Ingestion

```mermaid
sequenceDiagram
    autonumber
    participant Node as Simulated ESP32 (Wokwi)
    participant Broker as MQTT Broker (broker.hivemq.com)
    participant Ingest as Subscriber (backend.py)
    participant Database as PostgreSQL Database
    
    Node->>Broker: Publish status check-in (ONLINE)
    Broker->>Ingest: Trigger on_message (status topic)
    Ingest->>Database: Upsert digital_twins state.status = "ONLINE"
    
    Node->>Broker: Publish telemetry JSON (data topic)
    Broker->>Ingest: Trigger on_message (data topic)
    Ingest->>Ingest: Calculate latency_ms (arrival_time - unix_ts)
    Ingest->>Ingest: Check sequence gaps (packet loss rate)
    Ingest->>Database: Insert row to telemetry table
    Ingest->>Database: Update digital_twins metrics & health score
```
