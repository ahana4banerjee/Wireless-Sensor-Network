import os
import pandas as pd
from fastapi import APIRouter, HTTPException
from typing import List
from ..schemas import PredictionRecord, AllNodesForecastSummary, NodeForecastDetail
from .nodes import get_latest_telemetry_for_all
from src.utils.forecast_engine import forecast_engine

router = APIRouter()

from src.api.database import get_sync_db
from src.api.models import PredictionsHistory
from sqlmodel import select, desc

def load_predictions(model_key: str, limit: int = 100):
    """Loads target predictions from PostgreSQL database and returns the latest records."""
    try:
        with get_sync_db() as session:
            # Query the database predictions history for the specific model
            stmt = select(PredictionsHistory).where(PredictionsHistory.model_key == model_key).order_by(desc(PredictionsHistory.timestamp)).limit(limit)
            results = session.execute(stmt).scalars().all()
            
            records = []
            for r in results:
                records.append(PredictionRecord(
                    unix_ts=r.unix_ts,
                    timestamp=r.timestamp.strftime("%a %b %d %H:%M:%S %Y"),
                    actual=r.actual,
                    predicted=r.predicted
                ))
            return records
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to load predictions from database: {e}")

@router.get("/predictions/temperature", response_model=List[PredictionRecord])
def get_temperature_predictions(limit: int = 100):
    """Returns the latest temperature predictions containing actuals vs predicted values."""
    return load_predictions("temp_model", limit)

@router.get("/predictions/humidity", response_model=List[PredictionRecord])
def get_humidity_predictions(limit: int = 100):
    """Returns the latest humidity predictions containing actuals vs predicted values."""
    return load_predictions("humidity_model", limit)

@router.get("/predictions/forecast", response_model=AllNodesForecastSummary)
def get_all_nodes_forecast(horizon: int = 72, step: int = 3):
    """
    Generates rolling forecasts, risk levels, confidence scores,
    and operational insights for all registered active WSN nodes.
    """
    telemetry_list = get_latest_telemetry_for_all()
    nodes_forecasts = {}
    critical_risks = 0
    high_risks = 0
    medium_risks = 0
    normal_nodes = 0
    
    for t in telemetry_list:
        node_id = str(t.get("node_id", t.get("city", "")))
        try:
            fc = forecast_engine.generate_forecast(node_id, t, hours_horizon=horizon, step_hours=step)
            nodes_forecasts[node_id] = fc
            
            risk = fc["overall_risk_level"]
            if risk == "CRITICAL":
                critical_risks += 1
            elif risk == "HIGH":
                high_risks += 1
            elif risk == "MEDIUM":
                medium_risks += 1
            else:
                normal_nodes += 1
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to generate forecast for {node_id}: {e}")
            
    return AllNodesForecastSummary(
        total_nodes=len(telemetry_list),
        critical_risks=critical_risks,
        high_risks=high_risks,
        medium_risks=medium_risks,
        normal_nodes=normal_nodes,
        nodes=nodes_forecasts
    )

@router.get("/predictions/forecast/{node_id}", response_model=NodeForecastDetail)
def get_node_forecast(node_id: str, horizon: int = 72, step: int = 3):
    """
    Returns the detailed forecast timeline, confidence intervals,
    and operational insights for a specific node ID.
    """
    telemetry_list = get_latest_telemetry_for_all()
    target_data = None
    for t in telemetry_list:
        if str(t.get("node_id", t.get("city", ""))) == node_id:
            target_data = t
            break
            
    if not target_data:
        raise HTTPException(
            status_code=404, 
            detail=f"Node telemetry history for '{node_id}' not found. Please ensure the node is registered and active."
        )
        
    try:
        fc = forecast_engine.generate_forecast(node_id, target_data, hours_horizon=horizon, step_hours=step)
        return fc
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate forecast for {node_id}: {e}")

