"""
Digital Twin Manager
====================
Maintains an in-memory + file-persisted software representation (Digital Twin)
for every physical or simulated WSN node.

Each twin stores real-time sensor values, network health metrics, firmware
metadata, and an online/offline status derived from heartbeat timestamps.

Inter-process sharing strategy:
    backend.py  ──writes──▶  data/twins/twins_state.json  ◀──reads──  uvicorn
This mirrors the role Redis would play in a production deployment.
"""

import os
import json
import time
import threading
import logging
from datetime import datetime
from sqlalchemy import text
from sqlmodel import select
from src.api.database import get_sync_db
from src.api.models import DigitalTwin

logger = logging.getLogger("DigitalTwinManager")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(BASE_DIR, "..", ".."))
REGISTRY_PATH = os.path.join(PROJECT_ROOT, "configs", "nodes_registry.json")

# A node is considered OFFLINE if no packet received in this many seconds
OFFLINE_THRESHOLD_SECONDS = 45

# ─── Health score weights ──────────────────────────────────────────────────────
# Weighted contribution of each metric to the composite health score (0–100)
HEALTH_WEIGHTS = {
    "battery":      0.30,
    "signal":       0.25,
    "latency":      0.25,
    "packet_loss":  0.20,
}


def _compute_health_score(battery: float, signal_dbm: float,
                           latency_ms: float, packet_loss: float) -> float:
    """
    Returns a composite health score 0–100 from the four key network metrics.

    Scoring rules (each component scored 0–100 before weighting):
      battery      — linearly maps [0, 100] % → [0, 100]
      signal_dbm   — maps [-100, -30] dBm → [0, 100]  (stronger = better)
      latency_ms   — maps [0, 2000] ms   → [100, 0]   (lower = better)
      packet_loss  — maps [0, 100] %     → [100, 0]   (lower = better)
    """
    bat_score  = max(0.0, min(100.0, battery))
    sig_score  = max(0.0, min(100.0, (signal_dbm + 100) / 70 * 100))
    lat_score  = max(0.0, min(100.0, (1 - latency_ms / 2000) * 100))
    loss_score = max(0.0, min(100.0, (1 - packet_loss / 100) * 100))

    score = (
        bat_score  * HEALTH_WEIGHTS["battery"] +
        sig_score  * HEALTH_WEIGHTS["signal"]  +
        lat_score  * HEALTH_WEIGHTS["latency"] +
        loss_score * HEALTH_WEIGHTS["packet_loss"]
    )
    return round(score, 2)


class DigitalTwinManager:
    """
    Thread-safe manager for the Digital Twin state store backed by PostgreSQL.

    Responsibilities:
    - Scaffold twins from nodes_registry.json on startup into PostgreSQL.
    - Accept MQTT-derived updates from backend.py and update PostgreSQL.
    - Expose read methods querying PostgreSQL.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._scaffold_from_registry()

    # ── Scaffold ────────────────────────────────────────────────────────────

    def _scaffold_from_registry(self):
        """Pre-populate twins in database for all registered nodes if not already present."""
        if not os.path.exists(REGISTRY_PATH):
            return
        try:
            with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
                registry = json.load(f)
            
            with get_sync_db() as session:
                for node_id, entry in registry.items():
                    location = entry.get("location", node_id)
                    existing = session.get(DigitalTwin, location)
                    if not existing:
                        twin = DigitalTwin(
                            node_id=location,
                            status="OFFLINE",
                            last_heartbeat=None,
                            last_data=None,
                            sensor_values={},
                            network_metrics={},
                            health_score=None,
                            updated_at=datetime.utcnow()
                        )
                        session.add(twin)
                        logger.info(f"[DigitalTwin] Scaffolded database twin for {location} (node_id: {node_id})")
                session.commit()
        except Exception as e:
            logger.error(f"[DigitalTwin] Failed to scaffold from registry: {e}")

    # ── Write API (called by backend.py) ───────────────────────────────────────

    def update_twin(self, node_id: str, location: str, data: dict, msg_type: str = "data"):
        """
        Update or create a twin from an incoming MQTT packet in PostgreSQL.

        Args:
            node_id:  Raw MQTT topic segment (e.g. "node_01" or a MAC address).
            location: Resolved city/location string (e.g. "Bangalore").
            data:     Flattened telemetry dict from backend flatten_payload().
            msg_type: "data" or "status".
        """
        now = datetime.utcnow()
        sensor_values = {}
        network_metrics = {}
        health_score = None

        if msg_type == "status":
            if "battery_level" in data:
                network_metrics["battery_level"] = data.get("battery_level")
            if "signal_strength" in data:
                network_metrics["signal_strength"] = data.get("signal_strength")
        elif msg_type == "data":
            # Sensor values
            sensor_values = {
                "temperature": data.get("temp"),
                "humidity": data.get("humidity"),
                "pressure": data.get("pressure"),
                "condition": data.get("condition")
            }
            # Network metrics
            network_metrics = {
                "battery_level": data.get("battery_level"),
                "signal_strength": data.get("signal_strength"),
                "latency_ms": data.get("latency_ms"),
                "packet_loss_rate": data.get("packet_loss_rate"),
                "seq_num": data.get("seq_num")
            }
            # Compute health score
            health_score = _compute_health_score(
                battery=float(data.get("battery_level") or 0),
                signal_dbm=float(data.get("signal_strength") or -80),
                latency_ms=float(data.get("latency_ms") or 0),
                packet_loss=float(data.get("packet_loss_rate") or 0),
            )

        params = {
            "node_id": location,
            "status": "ONLINE",
            "last_heartbeat": now,
            "last_data": now if msg_type == "data" else None,
            "sensor_values": json.dumps(sensor_values),
            "network_metrics": json.dumps(network_metrics),
            "health_score": health_score,
            "updated_at": now
        }

        # SQL query using JSONB merge (||) to merge new values into existing jsonb maps
        query = text("""
            INSERT INTO digital_twins (node_id, status, last_heartbeat, last_data, sensor_values, network_metrics, health_score, updated_at)
            VALUES (:node_id, :status, :last_heartbeat, :last_data, CAST(:sensor_values AS JSONB), CAST(:network_metrics AS JSONB), :health_score, :updated_at)
            ON CONFLICT (node_id) DO UPDATE SET
                status = EXCLUDED.status,
                last_heartbeat = COALESCE(EXCLUDED.last_heartbeat, digital_twins.last_heartbeat),
                last_data = COALESCE(EXCLUDED.last_data, digital_twins.last_data),
                sensor_values = COALESCE(digital_twins.sensor_values, CAST('{}' AS JSONB)) || COALESCE(CAST(:sensor_values AS JSONB), CAST('{}' AS JSONB)),
                network_metrics = COALESCE(digital_twins.network_metrics, CAST('{}' AS JSONB)) || COALESCE(CAST(:network_metrics AS JSONB), CAST('{}' AS JSONB)),
                health_score = COALESCE(EXCLUDED.health_score, digital_twins.health_score),
                updated_at = EXCLUDED.updated_at;
        """)

        with self._lock:
            try:
                with get_sync_db() as session:
                    session.execute(query, params)
                    session.commit()
            except Exception as e:
                logger.error(f"[DigitalTwin] Failed to update twin for {location}: {e}")

    def mark_offline(self, location: str):
        """Mark a twin as OFFLINE in the database."""
        with self._lock:
            try:
                with get_sync_db() as session:
                    twin = session.get(DigitalTwin, location)
                    if twin:
                        twin.status = "OFFLINE"
                        twin.updated_at = datetime.utcnow()
                        session.add(twin)
                        session.commit()
                        logger.info(f"[DigitalTwin] Marked node {location} as OFFLINE in database.")
                    else:
                        logger.warning(f"[DigitalTwin] Node {location} not found to mark offline.")
            except Exception as e:
                logger.error(f"[DigitalTwin] Failed to mark offline for {location}: {e}")

    # ── Read API (called by FastAPI twins router / others) ──────────────────────

    def get_all(self) -> dict:
        """Returns snapshot of all twins from the database."""
        from src.utils.node_registry import load_node_registry
        
        registry = load_node_registry()
        reg_map = {entry.get("location", nid): entry for nid, entry in registry.items()}
        
        twins_dict = {}
        try:
            with get_sync_db() as session:
                db_twins = session.execute(select(DigitalTwin)).scalars().all()
                for t in db_twins:
                    loc = t.node_id
                    reg = reg_map.get(loc, {})
                    
                    last_hb = t.last_heartbeat.timestamp() if t.last_heartbeat else None
                    last_dt = t.last_data.timestamp() if t.last_data else None
                    up_at = t.updated_at.timestamp() if t.updated_at else None
                    
                    sensor = t.sensor_values or {}
                    net = t.network_metrics or {}
                    
                    twins_dict[loc] = {
                        "node_id":          reg.get("node_id", loc),
                        "location":         loc,
                        "coordinates":      reg.get("coordinates", {}),
                        "sensor_type":      reg.get("sensor_type", "Unknown"),
                        "firmware_version": reg.get("firmware_version", "Unknown"),
                        "mac_address":      reg.get("mac_address", None),
                        "status":           t.status,
                        "last_heartbeat":   last_hb,
                        "last_data":        last_dt,
                        "temperature":      sensor.get("temperature"),
                        "humidity":         sensor.get("humidity"),
                        "pressure":         sensor.get("pressure"),
                        "condition":        sensor.get("condition"),
                        "battery_level":    net.get("battery_level"),
                        "signal_strength":  net.get("signal_strength"),
                        "latency_ms":       net.get("latency_ms"),
                        "packet_loss_rate": net.get("packet_loss_rate"),
                        "seq_num":          net.get("seq_num"),
                        "health_score":     t.health_score,
                        "updated_at":       up_at,
                    }
        except Exception as e:
            logger.error(f"[DigitalTwin] get_all failed: {e}")
        return twins_dict

    def get_by_id(self, query: str):
        """
        Returns a single twin by node_id key, location name, or raw MQTT node_id.
        Returns None if not found.
        """
        twins = self.get_all()
        if query in twins:
            return twins[query]
        clean_query = query.strip().lower().replace(":", "")
        for twin in twins.values():
            if twin.get("node_id") == query:
                return twin
            mac = twin.get("mac_address", "") or ""
            if mac.strip().lower().replace(":", "") == clean_query:
                return twin
        return None

    def get_summary(self) -> dict:
        """Returns lightweight aggregate stats across all twins."""
        twins = self.get_all()
        if not twins:
            return {
                "total_nodes":     0,
                "online_nodes":    0,
                "offline_nodes":   0,
                "avg_health_score": None,
            }
        total   = len(twins)
        online  = sum(1 for t in twins.values() if t.get("status") == "ONLINE")
        offline = total - online
        scores  = [t["health_score"] for t in twins.values()
                   if t.get("health_score") is not None]
        avg_health = round(sum(scores) / len(scores), 2) if scores else None
        return {
            "total_nodes":     total,
            "online_nodes":    online,
            "offline_nodes":   offline,
            "avg_health_score": avg_health,
        }


# ── Module-level singleton ─────────────────────────────────────────────────────
twin_manager = DigitalTwinManager()
