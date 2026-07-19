# DOCKER_IMPLEMENTATION — Local Containerization Guide

This document provides step-by-step guidance to install Docker, understand the containerized topology, and run the complete WSN simulation stack inside Docker Compose.

---

## 1. Prerequisites: Installing Docker

To run the containerized stack locally, you need to install Docker Desktop on your machine.

### 1.1 For Windows (Recommended Setup)
1.  **Enable WSL 2**:
    Ensure Windows Subsystem for Linux (WSL 2) is active on your machine.
    *   Open PowerShell as Administrator and run:
        ```powershell
        wsl --install
        ```
    *   Restart your computer if prompted.
2.  **Download Docker Desktop**:
    *   Go to the official [Docker Desktop for Windows download page](https://docs.docker.com/desktop/install/windows-install/).
    *   Download the installer and run it.
3.  **Run the Installer**:
    *   Make sure the **"Use WSL 2 instead of Hyper-V (recommended)"** checkbox is selected during the installation.
    *   Follow the prompts and let it complete.
4.  **Launch Docker Desktop**:
    *   Open Docker Desktop from the Start Menu.
    *   Accept the terms of service.
    *   In settings, verify under **General** that **"Use the WSL 2 based engine"** is enabled.

### 1.2 For macOS
1.  Go to the [Docker Desktop for Mac download page](https://docs.docker.com/desktop/install/mac-install/).
2.  Select the installer matching your processor chip (**Apple Silicon** or **Intel Chip**).
3.  Run the downloaded `.dmg` file and drag Docker to the Applications folder.
4.  Open the Applications folder and launch Docker.

---

## 2. Docker Files Overview

The following configuration files have been pre-created and configured in your repository:

### 2.1 Backend base image: [Dockerfile](file:///d:/Projects/College/Wireless-Sensor-Network/Dockerfile)
Uses `python:3.11-slim` as the parent image. It installs PostgreSQL requirements, sets up the workspace, installs libraries, and serves as a DRY (Don't Repeat Yourself) image for all three backend containers (REST API, Ingestion daemon, and Retrainer scheduler).

### 2.2 Frontend image: [dashboard/Dockerfile](file:///d:/Projects/College/Wireless-Sensor-Network/dashboard/Dockerfile)
A multi-stage build:
1.  **Stage 1 (builder)**: Uses `node:20-alpine` to compile React code into static assets.
2.  **Stage 2 (server)**: Uses `nginx:alpine` to serve compiled static assets on port 80 and reverse-proxy API requests.

### 2.3 Frontend proxy configuration: [dashboard/nginx.conf](file:///d:/Projects/College/Wireless-Sensor-Network/dashboard/nginx.conf)
Directs requests starting with `/api/` down to `http://api-fastapi:8000/` and handles normal web requests locally via Nginx's HTML index.

### 2.4 Local Broker configuration: [mosquitto/mosquitto.conf](file:///d:/Projects/College/Wireless-Sensor-Network/mosquitto/mosquitto.conf)
Allows anonymous telemetry inputs on standard port `1883` for local development.

### 2.5 Multi-Container orchestrator: [docker-compose.yml](file:///d:/Projects/College/Wireless-Sensor-Network/docker-compose.yml)
Coordinates the 6 services into a bridge network, defining variables, dependency ordering, and volume bindings:
*   `db-pg` (PostgreSQL 17 database)
*   `mqtt-broker` (local Mosquitto MQTT broker)
*   `api-fastapi` (REST API backend)
*   `backend-ing` (Telemetry subscriber daemon)
*   `ml-retrain` (ML Retraining scheduler daemon)
*   `web-nginx` (Nginx static React server)

---

## 3. Step-by-Step Execution Guide

Once Docker Desktop is active on your machine, run the entire stack using these steps:

### Step 3.1: Start the Docker Container Stack
Open a terminal in the root folder of the project (`Wireless-Sensor-Network`) and run:
```bash
# Build the images and launch the containers
docker compose up --build
```
*Wait for Node to compile the frontend, Python to install dependencies, and the services to register. Keep this terminal open.*

---

### Step 3.2: Run Migrations & Seeding inside the Containers
The PostgreSQL container launches blank. You need to apply Alembic migrations and seed database telemetry records inside the container.
Open a **second terminal** in the root directory and execute these container commands:

1.  **Run Alembic migrations**:
    ```bash
    docker compose exec api-fastapi python -m alembic upgrade head
    ```
    *This creates the necessary schemas and tables inside the `db-pg` container.*

2.  **Run the Database Seeder**:
    ```bash
    docker compose exec api-fastapi python src/db/seed.py
    ```
    *This wipes, backfills 2,439 historical records, scaffolds digital twins, and trains the initial models inside the containerized postgres database.*

---

### Step 3.3: Verify the Running Services

Open your web browser and test the following locations:
*   **React Dashboard UI**: Navigate to `http://localhost` (or `http://localhost:80`). You should see the fully working NOC dashboard showing active telemetry and charts!
*   **FastAPI API Gateway**: Navigate to `http://localhost:8000/docs` to access the interactive Swagger documentation.
*   **PostgreSQL Database**: You can connect pgAdmin 4 or DBeaver to `localhost:5432` (Username: `postgres`, Password: `password`, Database: `wsn`).

---

### Step 3.4: Stopping the Containers
To stop the services and release port mappings:
*   Press `Ctrl + C` in the first terminal.
*   Or, run the following command in the second terminal:
    ```bash
    docker compose down
    ```
*If you want to wipe the local database volume and restart from a clean state, run:*
```bash
docker compose down -v
```
