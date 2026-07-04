import os
import glob
import time
import pandas as pd
from fastapi import APIRouter, HTTPException
from typing import List
from ..schemas import NodesResponse, NodeHealth, TelemetryRecord
from src.api.demo import is_demo_mode, get_demo_telemetry_for_all

router = APIRouter()

# Define logs directory absolute path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "..", "..", "data", "logs"))

from src.api.database import get_sync_db
from src.api.models import Telemetry
from sqlmodel import select

def get_latest_telemetry_for_all():
    """Queries PostgreSQL to get the latest telemetry row for each node, or replays data in Demo Mode."""
    if is_demo_mode():
        return get_demo_telemetry_for_all()
        
    telemetry = []
    try:
        with get_sync_db() as session:
            # Query the latest telemetry row for each node using DISTINCT ON (PostgreSQL feature)
            stmt = select(Telemetry).distinct(Telemetry.node_id).order_by(Telemetry.node_id, Telemetry.timestamp.desc())
            results = session.execute(stmt).scalars().all()
            for t in results:
                row_dict = t.model_dump()
                # Format timestamp to string ctime format for Pydantic/response parsing
                row_dict["timestamp"] = row_dict["timestamp"].strftime("%a %b %d %H:%M:%S %Y")
                row_dict["city"] = row_dict["node_id"]
                
                # Clean up any None fields for safety
                for k, v in row_dict.items():
                    if v is None:
                        row_dict[k] = 0.0 if k in ["temp", "humidity", "pressure", "wind_speed", "battery_level", "signal_strength", "latency_ms", "packet_loss_rate"] else ""
                telemetry.append(row_dict)
    except Exception as e:
        print(f"Error querying telemetry database: {e}")
        
    # Sort by node_id alphabetically for consistent order
    telemetry.sort(key=lambda x: x.get("node_id", ""))
    return telemetry

@router.get("/nodes", response_model=NodesResponse)
def get_nodes():
    """Returns total active nodes list with names, status, and health metrics."""
    telemetry_list = get_latest_telemetry_for_all()
    nodes_health = []
    current_time = time.time()
    
    for t in telemetry_list:
        unix_ts = float(t.get("unix_ts", 0))
        # ONLINE if heartbeat was received within last 45 seconds (matching HEALTH_THRESHOLD)
        status = "ONLINE" if (current_time - unix_ts) <= 45.0 else "OFFLINE"
        
        nodes_health.append(NodeHealth(
            node_id=str(t.get("node_id", t.get("city", ""))),
            status=status,
            battery_level=float(t.get("battery_level", 0.0)),
            signal_strength=float(t.get("signal_strength", 0.0))
        ))
        
    return NodesResponse(total_nodes=len(nodes_health), nodes=nodes_health)

@router.get("/live-data", response_model=List[TelemetryRecord])
def get_live_telemetry():
    """Returns the absolute latest telemetry record for each WSN node."""
    telemetry_list = get_latest_telemetry_for_all()
    records = []
    
    for t in telemetry_list:
        records.append(TelemetryRecord(
            city=str(t.get("node_id", t.get("city", ""))),
            temp=float(t.get("temp", 0.0)),
            humidity=float(t.get("humidity", 0.0)),
            pressure=float(t.get("pressure", 0.0)),
            wind_speed=float(t.get("wind_speed", 0.0)),
            battery_level=float(t.get("battery_level", 0.0)),
            signal_strength=float(t.get("signal_strength", 0.0)),
            latency_ms=float(t.get("latency_ms", 0.0)),
            packet_loss_rate=float(t.get("packet_loss_rate", 0.0)),
            timestamp=str(t.get("timestamp", ""))
        ))
        
    return records

@router.get("/nodes/registry")
def get_node_registry():
    """Returns the dynamic Node Registry mapping node_ids to locations and metadata."""
    from src.utils.node_registry import load_node_registry
    return load_node_registry()
