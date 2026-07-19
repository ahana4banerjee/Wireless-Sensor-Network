# Intelligent WSN Platform — Local Setup Guide

This document provides step-by-step instructions to configure, initialize, and run the Intelligent Wireless Sensor Network (WSN) Platform on your local development machine.

---

## 1. Prerequisites

Before setting up the project, make sure the following applications and runtimes are installed and running:

### 1.1 Python Runtime
*   **Version**: Python 3.10 or higher.
*   Verify your installation by running:
    ```bash
    python --version
    ```

### 1.2 Node.js & npm (Frontend Dashboard)
*   **Version**: Node.js v18 or higher (LTS recommended).
*   Verify your installation by running:
    ```bash
    node -v
    npm -v
    ```

### 1.3 PostgreSQL Database Server
*   **Version**: PostgreSQL 16 or 17.
*   **Administration GUI**: [pgAdmin 4](https://www.pgadmin.org/) (highly recommended for local database management).
*   **Setup**: Ensure the PostgreSQL service is active locally on the default port `5432`.

### 1.4 MQTT Message Broker
*   The generic firmware and subscribers route messages via a public HiveMQ broker instance: `broker.hivemq.com` on Port `1883`.
*   **Optional Local Broker**: For offline testing, you can install an **Eclipse Mosquitto** broker locally and modify the credentials and host inside `configs/settings.json`.

---

## 2. Local Installation Steps

### Step 2.1: Clone the Repository
Clone the repository and navigate into the project workspace:
```bash
git clone https://github.com/your-username/Wireless-Sensor-Network.git
cd Wireless-Sensor-Network
```

### Step 2.2: Setup Python Virtual Environment
Initialize a clean virtual environment and install all required Python libraries:
```bash
# Create venv
python -m venv .venv

# Activate venv (Windows PowerShell)
.venv\Scripts\Activate.ps1

# Activate venv (Linux / macOS)
source .venv/bin/activate

# Install dependencies (includes sqlmodel, alembic, psycopg2-binary, and ml libraries)
pip install -r requirements.txt
```

### Step 2.3: Configure environment variables (`.env`)
1. Create a file named `.env` in the root folder of the project.
2. Add your local configuration settings:
   ```env
   WEATHER_API_KEY=56f43db560c75cb0f3bee062e6746f26
   
   # Synchronous connection URL (used by migration/ingestion scripts)
   DATABASE_URL="postgresql://postgres:yourpassword@localhost:5432/wsn"
   
   # Asynchronous connection URL (required by FastAPI REST router)
   ASYNC_DATABASE_URL="postgresql+asyncpg://postgres:yourpassword@localhost:5432/wsn"
   ```
   *Replace `yourpassword` with the actual password of your local `postgres` user.*

### Step 2.4: Run Database Migrations & Seeding
Apply the schema migrations to create the tables in your local database, then populate it with historical data:
```bash
# 1. Apply Alembic schema migrations
python -m alembic upgrade head

# 2. Run the seeding engine (backfills 2,439 telemetry records, twins, and pre-trains models)
python src/db/seed.py
```

### Step 2.5: Configure Frontend Environment
Create a local override file in the `dashboard` directory to direct React queries to your local FastAPI server:
```bash
echo "VITE_API_URL=http://localhost:8000" > dashboard/.env.local
```

### Step 2.6: Install Frontend Dependencies
Navigate into the dashboard directory and install package requirements:
```bash
cd dashboard
npm install
cd ..
```

---

## 3. Running System Services

To run the complete simulation system locally, open four separate terminal windows (make sure your Python virtual environment is active in the first three) and execute the following commands:

### Terminal 1: Ingestion Subscriber & Watchdog Daemon
Subscribes to MQTT telemetry and heartbeats, calculates transmission latency, performs anomaly detection, and updates digital twin states in PostgreSQL:
```bash
python src/backend.py
```

### Terminal 2: ML Continuous Retraining Daemon
Monitors the database for sample size changes and schedules background retrains for environmental forecasting models:
```bash
python src/ml/training_manager.py
```

### Terminal 3: FastAPI REST Server Gateway
Serves REST API routes for the frontend dashboard:
```bash
python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000 --reload
```

### Terminal 4: React Dashboard Development Server
Serves the React dashboard interface:
```bash
cd dashboard
npm run dev
```

Open your browser and navigate to `http://localhost:5173` to explore the dashboard.

---

## 4. Containerized Setup (Docker Compose - Recommended)

For an isolated, zero-install deployment, the entire WSN simulation stack is fully containerized using Docker Compose. This starts all necessary components (PostgreSQL, MQTT broker, API gateway, ML retrainer scheduler, ingestion daemon, and React dashboard proxy) inside a bridged virtual network.

### 4.1 Prerequisites
1. **Docker Desktop**: Download and install [Docker Desktop](https://www.docker.com/products/docker-desktop/).
2. **WSL 2 (Windows only)**: Ensure Windows Subsystem for Linux 2 is enabled in Docker settings (**General > Use the WSL 2 based engine**).

### 4.2 Step-by-Step Container Setup

1. **Build and Start the Stack**:
   From the root folder of the project, build the docker images and start the services in detached (background) mode:
   ```bash
   docker compose up -d --build
   ```
   *This starts the following services:*
   - `db-pg` (PostgreSQL 17 database)
   - `mqtt-broker` (local Mosquitto MQTT broker)
   - `api-fastapi` (REST API backend)
   - `backend-ing` (Telemetry subscriber daemon)
   - `ml-retrain` (ML Retraining scheduler daemon)
   - `web-nginx` (Nginx static React server & reverse proxy)

2. **Apply Database Migrations**:
   The database container starts blank. Run Alembic migrations inside the running API container to create the database schemas and tables:
   ```bash
   docker compose exec api-fastapi python -m alembic upgrade head
   ```

3. **Seed Database and Bootstrap Models**:
   Run the database seeder to backfill historical telemetry, scaffold the digital twins, and train/deploy the initial ML champion models:
   ```bash
   docker compose exec api-fastapi python src/db/seed.py
   ```

### 4.3 Verifying the Container Services

Open your web browser and navigate to the following endpoints:
* **React Dashboard UI**: [http://localhost](http://localhost) (runs on standard port `80`, reverse-proxying API calls automatically to the backend).
* **FastAPI Swagger API Docs**: [http://localhost:8000/docs](http://localhost:8000/docs) (interactive OpenAPI documentation for the backend endpoints).
* **PostgreSQL Database**: You can connect tools like pgAdmin 4 or DBeaver to `localhost:5432` (Username: `postgres`, Password: `password`, Database: `wsn`).

### 4.4 Stopping and Resetting the Containers

* **To Stop the Stack**:
  ```bash
  docker compose down
  ```
* **To Wipe Volumes and Restart Fresh**:
  To delete local databases and restart from a completely fresh database state, run:
  ```bash
  docker compose down -v
  ```

---

## 5. Production Broker Configuration: HiveMQ Cloud

While developers use the local Mosquitto container (`mqtt-broker`) to test telemetry generation offline, production deployments route traffic through **HiveMQ Cloud**, a secure, highly scalable cloud MQTT service.

### 5.1 Setting up a Free HiveMQ Cloud Instance
1. Go to [HiveMQ Cloud Signup](https://www.hivemq.com/mqtt-cloud-broker/) and create a free account.
2. Under your dashboard, create a new free-tier **Serverless Cluster**.
3. Once the cluster is provisioned, locate the secure host address (e.g. `xxxxxxxx.s1.eu.hivemq.cloud`).
4. Click on the **Credentials** tab and create a new client username and password (e.g., username: `wsn_node_user`, password: `securepassword`).

### 5.2 Configuring the Backend Ingestor (`backend-ing`)
To connect the persistent Python subscriber to your HiveMQ Cloud cluster, add the following variables to your production environment or `.env.production` file:
```env
MQTT_BROKER_HOST="xxxxxxxx.s1.eu.hivemq.cloud"
MQTT_BROKER_PORT=8883
MQTT_BROKER_USER="wsn_node_user"
MQTT_BROKER_PASSWORD="securepassword"
MQTT_USE_TLS=true
```
*Note: When `MQTT_BROKER_PORT` is set to `8883`, the ingestion daemon (`src/backend.py`) automatically enables a standard SSL/TLS context (`ssl.PROTOCOL_TLS_CLIENT`) to secure the connection.*

### 5.3 Configuring ESP32 Node Firmware (Phase 3 Deployment)
To configure the C++ board firmware to publish data directly to HiveMQ Cloud:
1. Update `mqtt_broker` and `mqtt_port` in your firmware source (e.g., [esp32_wsn_node/src/main.cpp](file:///d:/Projects/College/Wireless-Sensor-Network/firmware/esp32_wsn_node/src/main.cpp)):
   ```cpp
   const char* mqtt_broker = "xxxxxxxx.s1.eu.hivemq.cloud";
   const int mqtt_port = 8883;
   ```
2. Enable secure client contexts in your firmware code by replacing `WiFiClient` with `WiFiClientSecure` and setting the CA root certificate (HiveMQ Cloud uses standard certificates signed by **Let's Encrypt**):
   ```cpp
   #include <WiFiClientSecure.h>
   WiFiClientSecure espClient;
   PubSubClient client(espClient);

   void setup() {
       // ...
       espClient.setCACert(LETS_ENCRYPT_ROOT_CA); // Set Let's Encrypt ISRG Root X1 CA cert
       client.setServer(mqtt_broker, mqtt_port);
   }
   ```
3. Update the reconnect authentication logic to supply credentials:
   ```cpp
   if (client.connect(clientId.c_str(), "wsn_node_user", "securepassword")) { ... }
   ```

---

## 6. Continuous Integration (CI) with GitHub Actions

The platform uses **GitHub Actions** to automate quality checks and build validations on every code push or Pull Request to the `main` branch.

### 6.1 Automated Pipeline Stages
The CI pipeline configuration file is located at **[.github/workflows/ci.yml](file:///d:/Projects/College/Wireless-Sensor-Network/.github/workflows/ci.yml)** and contains three jobs:

1. **Backend Validation (Python)**:
   - Sets up a Python 3.11 virtual environment.
   - Spins up an ephemeral, isolated **PostgreSQL 17** service container.
   - Runs Alembic migrations (`python -m alembic upgrade head`) to verify schema changes apply cleanly.
   - Executes Python unit tests using the test suite under the `tests/` directory (`python -m unittest discover -s tests`).
2. **Frontend Validation (React & Vite)**:
   - Sets up a Node.js 20 environment.
   - Installs dashboard package requirements.
   - Compiles static assets (`npm run build`) to ensure React/Vite code builds successfully without bundling errors.
3. **Docker Stack Compilation Check**:
   - Sets up Docker Buildx.
   - Runs `docker compose build` to verify all local service container images (API, ingestion, retraining, web dashboard) compile without failures.

### 6.2 Monitoring Workflow Runs
1. Push your changes to GitHub.
2. In your repository dashboard, navigate to the **Actions** tab.
3. Select your latest commit run to inspect step execution logs, test outputs, or compilation summaries.

