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
