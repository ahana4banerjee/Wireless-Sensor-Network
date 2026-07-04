# Implementation Plan: Database Persistence Layer Upgrade (Phase 2.5)

This document maps out the structured execution path to replace the legacy CSV/JSON file persistence layer with a centralized **PostgreSQL 17** database using **SQLModel** and **Alembic**.

---

## User Setup & Prerequisite Installation

Before executing the implementation chunks, you must set up the database server and configure your local python environment. Follow these step-by-step instructions.

### 1. Install PostgreSQL 17
You can choose either of the following two options to run PostgreSQL locally:

#### Option A: Direct Installer (Recommended for Windows)
1. Download the PostgreSQL 17 Installer for Windows from [EnterpriseDB (EDB)](https://www.enterprisedb.com/downloads/postgres-postgresql-downloads).
2. Run the installer and proceed with the default setup settings:
   - **Installation Directory**: `C:\Program Files\PostgreSQL\17`
   - **Password**: Enter a secure password (e.g., `postgres` or custom). **Remember this password; you will need it for the connection string.**
   - **Port**: Default is `5432`. Keep this.
   - **Locale**: Default locale.
3. Uncheck "Stack Builder" at the end of the installation (it is not needed for this project).

#### Option B: Docker (Recommended if you already run Docker Desktop)
If you prefer containerized local development, run this command in your terminal:
```powershell
docker run --name wsn-postgres -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=wsn -p 5432:5432 -d postgres:17-alpine
```

---

### 2. Install Database Management GUI Client (Choose One)
To view, write, and verify your database tables visually, install a database management tool:
*   **pgAdmin 4**: Included by default in the EnterpriseDB Windows installation, or downloadable from [pgAdmin.org](https://www.pgadmin.org/).
*   **DBeaver (Community Edition)**: A lightweight database viewer downloadable from [DBeaver.io](https://dbeaver.io/download/).

Once installed, connect to your local server with:
- **Host**: `localhost`
- **Port**: `5432`
- **Database**: `postgres` (or `wsn` if created)
- **Username**: `postgres`
- **Password**: *The password you set during installation.*

Create a new database named `wsn` inside pgAdmin/DBeaver by running the SQL query:
```sql
CREATE DATABASE wsn;
```

---

### 3. Install Python Dependencies
Open your command prompt or powershell within your Python virtual environment and run the following command to install the required persistence libraries:
```powershell
pip install sqlmodel alembic asyncpg psycopg2-binary
```

*   **`sqlmodel`**: Shares model configurations between FastAPI schemas and database ORM mappings.
*   **`alembic`**: Manages schema revisions and migrations.
*   **`asyncpg`**: Supports asynchronous operations for FastAPI.
*   **`psycopg2-binary`**: Synchronous driver utilized by the background ingestion daemon (`backend.py`) and the ML retraining engine (`training_manager.py`).

---

### 4. Configure Environment Variables (`.env`)
Create or edit the `.env` file in the root directory of your project (`d:\Projects\College\Wireless-Sensor-Network\.env`) and append the following variables:

```ini
# Database Connection Configurations
# Syntax: postgresql://[user]:[password]@[host]:[port]/[database_name]
DATABASE_URL="postgresql://postgres:postgres@localhost:5432/wsn"

# Async Connection String (Required for FastAPI endpoints)
# Syntax: postgresql+asyncpg://[user]:[password]@[host]:[port]/[database_name]
ASYNC_DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/wsn"
```
*(Update `postgres` passwords to match the credential details you set during PostgreSQL installation).*

---

## Proposed Changes

The migration is divided into three distinct execution chunks. Each phase can be tested independently to ensure zero impact on runtime simulated nodes.

### Chunk 1: Database Connections & SQLModel Definitions

We will define the database connection engines, schema classes, and migration configuration setup.

#### [NEW] [database.py](file:///d:/Projects/College/Wireless-Sensor-Network/src/api/database.py)
Establish connection pools for both asynchronous REST gateways and synchronous background runners.
*   Configure the async engine (`create_async_engine`) using `ASYNC_DATABASE_URL`.
*   Configure the sync engine (`create_engine`) using `DATABASE_URL`.
*   Define session decorators (`get_db` and `get_sync_db`).

#### [NEW] [models.py](file:///d:/Projects/College/Wireless-Sensor-Network/src/api/models.py)
Declare all database tables using SQLModel classes, reflecting columns, keys, and indexes outlined in the architecture document:
*   `Telemetry` table with B-tree indexes on `timestamp` and composite `(node_id, timestamp)`.
*   `DigitalTwin` table storing metadata alongside `sensor_values` and `network_metrics` JSONB fields.
*   `Alert`, `ModelRegistry`, `TrainingRun`, `ModelMetrics`, `PredictionsHistory`, and `MaintenanceLog` structures.

#### [NEW] [alembic.ini](file:///d:/Projects/College/Wireless-Sensor-Network/alembic.ini) & [env.py](file:///d:/Projects/College/Wireless-Sensor-Network/alembic/env.py)
Initialize Alembic within the project root:
*   Set up Alembic configuration to import model configurations from `src/api/models.py`.
*   Establish target metadata binding `SQLModel.metadata`.
*   Run the initial migration to create the tables in PostgreSQL:
    ```powershell
    alembic init alembic
    alembic revision --autogenerate -m "initial_schema"
    alembic upgrade head
    ```

---

### Chunk 2: Ingestor & Digital Twin Service Migration

Update the background ingestion daemon and state management to read and write directly to PostgreSQL.

#### [MODIFY] [backend.py](file:///d:/Projects/College/Wireless-Sensor-Network/src/backend.py)
*   Integrate the synchronous database connection configuration.
*   Replace file-based telemetry logging (`save_to_csv` and `save_to_processed_dataset`) with `Telemetry` database writes.
*   Replace file-based alert logging (`log_alert`) with `Alert` inserts into the database.
*   Remove direct file writes to `twins_state.json`.

#### [MODIFY] [digital_twin_manager.py](file:///d:/Projects/College/Wireless-Sensor-Network/src/utils/digital_twin_manager.py)
*   Replace the JSON-file read/write loop with SQL updates.
*   Update `update_twin` to write states directly to the database using SQL `ON CONFLICT (node_id) DO UPDATE` queries.
*   Implement `mark_offline` to update states in the `digital_twins` table.

---

### Chunk 3: REST API & ML Retraining Pipeline Migration

Rewrite API endpoints and ML training tasks to read and write database records.

#### [MODIFY] [FastAPI Routes](file:///d:/Projects/College/Wireless-Sensor-Network/src/api/routes/)
*   `nodes.py` & `twins.py`: Fetch data from the `digital_twins` table instead of reading JSON files.
*   `analytics.py`: Query aggregated historical weather and network metrics from the `telemetry` table.
*   `alerts.py`: Read historical issues from the `alerts` table instead of scanning log files.
*   `predictions.py`: Query prediction metrics from `predictions_history` instead of reading environmental CSVs.

#### [MODIFY] [training_manager.py](file:///d:/Projects/College/Wireless-Sensor-Network/src/ml/training_manager.py)
*   Replace CSV loads with PostgreSQL telemetry queries, using limits (e.g. `LIMIT 5000`) to manage memory usage.
*   Log retraining history and validation scores directly to the `training_runs` and `model_metrics` tables.

---

## Verification Plan

### Automated Tests
Run database validation scripts to verify schema integrity:
- Execute `alembic current` to verify migration version matches database head.
- Run Python schema tests to verify table structures:
  ```powershell
  python -c "from src.api.database import sync_engine; from src.api.models import Telemetry; print('Schema load check successful!')"
  ```

### Manual Verification
1.  **Ingestion Verification**: Launch `backend.py` with simulated nodes and verify telemetry records appear in the `telemetry` table in pgAdmin/DBeaver.
2.  **State Verification**: Verify that node status switches to `ONLINE` in the database `digital_twins` table when updates are received, and returns to `OFFLINE` after 45 seconds of inactivity.
3.  **API Verification**: Open the FastAPI docs interface (`http://localhost:8000/docs`) and verify that routes return the expected JSON payloads.
