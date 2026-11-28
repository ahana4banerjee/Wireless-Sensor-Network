import os
import json
import threading
import logging
from datetime import datetime, timezone
import pandas as pd
from fastapi import APIRouter, HTTPException, Response
from typing import Any, Dict, List, Optional
from ..schemas import AnomaliesResponse, AnalyticsSummary, AnomalyRecord, NetworkHealthHistoryRecord

router = APIRouter()
logger = logging.getLogger("WSN_Analytics")

# Define dataset & fallback cache paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(BASE_DIR, "..", "..", ".."))
DATASET_PATH = os.path.join(PROJECT_ROOT, "data", "processed", "wsn_dataset.csv")
CACHE_DIR = os.path.join(PROJECT_ROOT, "data", "cache")
CACHE_FILE = os.path.join(CACHE_DIR, "analytics_cache.json")

_cache_lock = threading.Lock()
_memory_cache: Dict[str, Dict[str, Any]] = {}

from src.api.database import get_sync_db
from src.api.models import Telemetry
from sqlmodel import select, func, desc


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _save_cache_entry(key: str, payload: Any) -> str:
    """Store latest successful analytics payload in memory and on disk."""
    ts = _utc_now_iso()
    entry = {"timestamp": ts, "data": payload}
    with _cache_lock:
        _memory_cache[key] = entry
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            disk_cache = {}
            if os.path.exists(CACHE_FILE):
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    disk_cache = json.load(f)
            disk_cache[key] = entry
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(disk_cache, f)
        except Exception as exc:
            logger.debug(f"Could not persist analytics cache to disk: {exc}")
    return ts


def _load_cache_entry(key: str) -> Optional[Dict[str, Any]]:
    """Retrieve last successful analytics payload from memory or disk."""
    with _cache_lock:
        if key in _memory_cache:
            return _memory_cache[key]
        if os.path.exists(CACHE_FILE):
            try:
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    disk_cache = json.load(f)
                if key in disk_cache:
                    _memory_cache[key] = disk_cache[key]
                    return disk_cache[key]
            except Exception as exc:
                logger.debug(f"Could not read analytics cache from disk: {exc}")
    return None


def _set_source_headers(response: Optional[Response], source: str, timestamp: str) -> None:
    if response is not None:
        response.headers["X-Data-Source"] = source
        response.headers["X-Cache-Timestamp"] = timestamp

def calculate_scores(battery, signal, latency, loss):
    """Utility to calculate scores matching ML_PIPELINE.md formula."""
    bat_score = max(0.0, min(100.0, float(battery or 0)))
    sig_score = max(0.0, min(100.0, ((float(signal or -60) + 100.0) / 70.0) * 100.0))
    lat_score = max(0.0, min(100.0, (1.0 - (float(latency or 0) / 2000.0)) * 100.0))
    loss_score = max(0.0, min(100.0, (1.0 - (float(loss or 0) / 100.0)) * 100.0))
    
    nhi = 0.35 * bat_score + 0.25 * sig_score + 0.20 * lat_score + 0.20 * loss_score
    return nhi, bat_score, sig_score, lat_score, loss_score

@router.get("/anomalies", response_model=AnomaliesResponse)
def get_anomalies(limit: int = 50, response: Response = None):
    """Returns total anomalies count, anomaly percentage, and a list of recent anomalies."""
    cache_key = f"anomalies_{limit}"
    try:
        with get_sync_db() as session:
            # Query counts
            total_records = session.execute(select(func.count(Telemetry.id))).scalar() or 0
            total_anomalies = session.execute(select(func.count(Telemetry.id)).where(Telemetry.anomaly_flag == 1)).scalar() or 0
            
            anomaly_percentage = 0.0
            if total_records > 0:
                anomaly_percentage = round((total_anomalies / total_records) * 100.0, 2)
                
            # Query recent anomalies
            stmt = select(Telemetry).where(Telemetry.anomaly_flag == 1).order_by(desc(Telemetry.timestamp)).limit(limit)
            anomalies_results = session.execute(stmt).scalars().all()
            
            recent_anomalies = []
            for t in anomalies_results:
                recent_anomalies.append(AnomalyRecord(
                    timestamp=t.timestamp.strftime("%a %b %d %H:%M:%S %Y"),
                    unix_ts=t.unix_ts,
                    node_id=t.node_id,
                    condition=t.condition,
                    temp=t.temp or 0.0,
                    humidity=t.humidity or 0.0,
                    pressure=t.pressure or 0.0,
                    wind_speed=t.wind_speed or 0.0,
                    battery_level=t.battery_level or 0.0,
                    signal_strength=t.signal_strength or 0.0,
                    latency_ms=t.latency_ms or 0.0,
                    packet_loss_rate=t.packet_loss_rate or 0.0,
                    anomaly_flag=t.anomaly_flag
                ))
                
            result = AnomaliesResponse(
                total_anomalies=total_anomalies,
                anomaly_percentage=anomaly_percentage,
                recent_anomalies=recent_anomalies
            )
            ts = _save_cache_entry(cache_key, result.model_dump())
            _set_source_headers(response, "live", ts)
            return result
    except Exception as e:
        cached = _load_cache_entry(cache_key)
        if cached:
            logger.warning(f"Database unavailable for /anomalies ({e}); serving cached snapshot from {cached['timestamp']}")
            _set_source_headers(response, "cache", cached["timestamp"])
            return AnomaliesResponse(**cached["data"])
        raise HTTPException(status_code=503, detail=f"Database aggregation failed: {e}")

@router.get("/analytics/summary", response_model=AnalyticsSummary)
def get_analytics_summary(response: Response = None):
    """Returns general summary statistics calculated over the entire dataset."""
    cache_key = "analytics_summary"
    try:
        with get_sync_db() as session:
            # Query aggregate statistics in a single database round-trip
            stmt = select(
                func.count(Telemetry.id),
                func.sum(Telemetry.anomaly_flag),
                func.avg(Telemetry.temp),
                func.avg(Telemetry.humidity),
                func.avg(Telemetry.battery_level),
                func.avg(Telemetry.latency_ms),
                func.avg(Telemetry.packet_loss_rate)
            )
            result = session.execute(stmt).first()
            
            if not result or result[0] == 0:
                summary = AnalyticsSummary(
                    total_records=0,
                    anomaly_count=0,
                    average_temperature=0.0,
                    average_humidity=0.0,
                    average_battery_level=0.0,
                    average_latency=0.0,
                    average_packet_loss=0.0,
                    average_network_health=0.0
                )
                ts = _save_cache_entry(cache_key, summary.model_dump())
                _set_source_headers(response, "live", ts)
                return summary
                
            count, anomaly_sum, avg_temp, avg_hum, avg_bat, avg_lat, avg_loss = result
            
            # Query all elements to calculate average network health score dynamically
            health_stmt = select(Telemetry.battery_level, Telemetry.signal_strength, Telemetry.latency_ms, Telemetry.packet_loss_rate)
            health_records = session.execute(health_stmt).all()
            
            avg_health = 100.0
            if health_records:
                nhi_sums = 0.0
                for bat, sig, lat, loss in health_records:
                    nhi, _, _, _, _ = calculate_scores(bat, sig, lat, loss)
                    nhi_sums += nhi
                avg_health = nhi_sums / len(health_records)
                
            summary = AnalyticsSummary(
                total_records=count,
                anomaly_count=int(anomaly_sum or 0),
                average_temperature=round(avg_temp or 0.0, 2),
                average_humidity=round(avg_hum or 0.0, 2),
                average_battery_level=round(avg_bat or 0.0, 2),
                average_latency=round(avg_lat or 0.0, 2),
                average_packet_loss=round(avg_loss or 0.0, 2),
                average_network_health=round(avg_health, 2)
            )
            ts = _save_cache_entry(cache_key, summary.model_dump())
            _set_source_headers(response, "live", ts)
            return summary
    except Exception as e:
        cached = _load_cache_entry(cache_key)
        if cached:
            logger.warning(f"Database unavailable for /analytics/summary ({e}); serving cached snapshot from {cached['timestamp']}")
            _set_source_headers(response, "cache", cached["timestamp"])
            return AnalyticsSummary(**cached["data"])
        raise HTTPException(status_code=503, detail=f"Database aggregation failed: {e}")

@router.get("/analytics/network-health-history", response_model=List[NetworkHealthHistoryRecord])
def get_network_health_history(limit: int = 150, response: Response = None):
    """Returns historical network health index records for WSN network intelligence trend charts."""
    cache_key = f"network_health_history_{limit}"
    try:
        with get_sync_db() as session:
            # Query recent telemetry records
            stmt = select(Telemetry).order_by(desc(Telemetry.timestamp)).limit(limit)
            results = session.execute(stmt).scalars().all()
            
            records = []
            for t in results:
                nhi, bat_score, sig_score, lat_score, loss_score = calculate_scores(
                    t.battery_level, t.signal_strength, t.latency_ms, t.packet_loss_rate
                )
                records.append(NetworkHealthHistoryRecord(
                    timestamp=t.timestamp.strftime("%a %b %d %H:%M:%S %Y"),
                    unix_ts=t.unix_ts,
                    node_id=t.node_id,
                    network_health_score=round(nhi, 2),
                    battery_score=round(bat_score, 2),
                    signal_score=round(sig_score, 2),
                    latency_score=round(lat_score, 2),
                    packet_loss_score=round(loss_score, 2)
                ))
            
            # Sort back chronologically for Recharts rendering
            records.sort(key=lambda x: x.unix_ts)
            ts = _save_cache_entry(cache_key, [r.model_dump() for r in records])
            _set_source_headers(response, "live", ts)
            return records
    except Exception as e:
        cached = _load_cache_entry(cache_key)
        if cached:
            logger.warning(f"Database unavailable for /analytics/network-health-history ({e}); serving cached snapshot from {cached['timestamp']}")
            _set_source_headers(response, "cache", cached["timestamp"])
            return [NetworkHealthHistoryRecord(**item) for item in cached["data"]]
        raise HTTPException(status_code=503, detail=f"Database query failed: {e}")
