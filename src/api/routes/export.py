import os
import csv
import json
import time
import pandas as pd
from io import StringIO
from datetime import datetime
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from .network_intelligence import get_network_health, get_system_score
from .alerts import get_alerts

router = APIRouter()

# Absolute paths setup
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(BASE_DIR, "..", "..", ".."))

DATASET_PATH = os.path.join(PROJECT_ROOT, "data", "processed", "wsn_dataset.csv")
ALERTS_LOG_PATH = os.path.join(PROJECT_ROOT, "data", "logs", "alerts.log")
REPORTS_DIR = os.path.join(PROJECT_ROOT, "reports")
PREDICTIONS_DIR = os.path.join(PROJECT_ROOT, "predictions")

def parse_pred_metrics():
    """Parses static validation reports to extract dynamic predictive ML metrics."""
    metrics = {
        "temp_mae": "0.9924 °C", "temp_rmse": "1.3336 °C", "temp_r2": "0.8095",
        "hum_mae": "8.0278 %", "hum_rmse": "9.5879 %", "hum_r2": "0.5709",
        "bat_mae": "2.4921 %", "bat_rmse": "4.9587 %", "bat_r2": "0.9721",
        "lat_mae": "252.9293 ms", "lat_rmse": "321.1023 ms", "lat_r2": "-0.1954",
        "loss_mae": "0.3732 %", "loss_rmse": "0.6983 %", "loss_r2": "0.7519"
    }
    
    # Try parsing environmental predictions report
    env_path = os.path.join(REPORTS_DIR, "environmental_prediction_report.txt")
    if os.path.exists(env_path):
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                content = f.read()
                # Simple extraction parsing logic
                for line in content.split("\n"):
                    if "Mean Absolute Error (MAE)" in line:
                        parts = line.split(":")
                        if len(parts) > 1:
                            val = parts[1].strip()
                            if "Model A" in content.split("Model B")[0] and line in content.split("Model B")[0]:
                                metrics["temp_mae"] = val
                            else:
                                metrics["hum_mae"] = val
                    elif "Root Mean Squared Error (RMSE)" in line:
                        parts = line.split(":")
                        if len(parts) > 1:
                            val = parts[1].strip()
                            if line in content.split("Model B")[0]:
                                metrics["temp_rmse"] = val
                            else:
                                metrics["hum_rmse"] = val
                    elif "R² Score" in line:
                        parts = line.split(":")
                        if len(parts) > 1:
                            val = parts[1].strip()
                            if line in content.split("Model B")[0]:
                                metrics["temp_r2"] = val
                            else:
                                metrics["hum_r2"] = val
        except Exception:
            pass
            
    # Try parsing machine learning comparison report (contains GB scores)
    comp_path = os.path.join(REPORTS_DIR, "model_comparison_report.txt")
    if os.path.exists(comp_path):
        try:
            with open(comp_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
                current_model = None
                is_gb = False
                for line in lines:
                    line = line.strip()
                    if "MODEL:" in line:
                        current_model = line
                    elif "Gradient Boosting" in line:
                        is_gb = True
                    elif "Linear Regression" in line:
                        is_gb = False
                    
                    if is_gb and current_model:
                        if "MAE" in line:
                            val = line.split(":")[1].strip()
                            if "Battery" in current_model:
                                metrics["bat_mae"] = val + " %"
                            elif "Latency" in current_model:
                                metrics["lat_mae"] = val + " ms"
                            elif "Packet Loss" in current_model:
                                metrics["loss_mae"] = val + " %"
                        elif "RMSE" in line:
                            val = line.split(":")[1].strip()
                            if "Battery" in current_model:
                                metrics["bat_rmse"] = val + " %"
                            elif "Latency" in current_model:
                                metrics["lat_rmse"] = val + " ms"
                            elif "Packet Loss" in current_model:
                                metrics["loss_rmse"] = val + " %"
                        elif "R²" in line:
                            val = line.split(":")[1].strip()
                            if "Battery" in current_model:
                                metrics["bat_r2"] = val
                            elif "Latency" in current_model:
                                metrics["lat_r2"] = val
                            elif "Packet Loss" in current_model:
                                metrics["loss_r2"] = val
        except Exception:
            pass
            
    return metrics

def get_dataset_stats():
    """Gathers raw statistical boundaries and counts directly from PostgreSQL telemetry table."""
    stats = {
        "total_records": 0,
        "anomaly_count": 0,
        "anomaly_percentage": 0.0,
        "temp_min": 0.0, "temp_max": 0.0, "temp_mean": 0.0,
        "humidity_min": 0.0, "humidity_max": 0.0, "humidity_mean": 0.0,
        "battery_min": 0.0, "battery_max": 0.0, "battery_mean": 0.0,
        "latency_min": 0.0, "latency_max": 0.0, "latency_mean": 0.0,
        "loss_min": 0.0, "loss_max": 0.0, "loss_mean": 0.0
    }
    
    try:
        with get_sync_db() as session:
            stmt = select(
                func.count(Telemetry.id),
                func.sum(Telemetry.anomaly_flag),
                func.min(Telemetry.temp), func.max(Telemetry.temp), func.avg(Telemetry.temp),
                func.min(Telemetry.humidity), func.max(Telemetry.humidity), func.avg(Telemetry.humidity),
                func.min(Telemetry.battery_level), func.max(Telemetry.battery_level), func.avg(Telemetry.battery_level),
                func.min(Telemetry.latency_ms), func.max(Telemetry.latency_ms), func.avg(Telemetry.latency_ms),
                func.min(Telemetry.packet_loss_rate), func.max(Telemetry.packet_loss_rate), func.avg(Telemetry.packet_loss_rate)
            )
            res = session.execute(stmt).first()
            if res and res[0] > 0:
                stats["total_records"] = res[0]
                stats["anomaly_count"] = int(res[1] or 0)
                stats["anomaly_percentage"] = round((stats["anomaly_count"] / stats["total_records"]) * 100.0, 2)
                
                stats["temp_min"] = round(float(res[2] or 0.0), 2)
                stats["temp_max"] = round(float(res[3] or 0.0), 2)
                stats["temp_mean"] = round(float(res[4] or 0.0), 2)
                
                stats["humidity_min"] = round(float(res[5] or 0.0), 2)
                stats["humidity_max"] = round(float(res[6] or 0.0), 2)
                stats["humidity_mean"] = round(float(res[7] or 0.0), 2)
                
                stats["battery_min"] = round(float(res[8] or 0.0), 2)
                stats["battery_max"] = round(float(res[9] or 0.0), 2)
                stats["battery_mean"] = round(float(res[10] or 0.0), 2)
                
                stats["latency_min"] = round(float(res[11] or 0.0), 2)
                stats["latency_max"] = round(float(res[12] or 0.0), 2)
                stats["latency_mean"] = round(float(res[13] or 0.0), 2)
                
                stats["loss_min"] = round(float(res[14] or 0.0), 2)
                stats["loss_max"] = round(float(res[15] or 0.0), 2)
                stats["loss_mean"] = round(float(res[16] or 0.0), 2)
    except Exception:
        pass
    return stats

def format_active_alerts():
    """Formats current alerts feed inside text documents."""
    try:
        active_alerts = get_alerts(include_history=False)
    except Exception:
        active_alerts = []
        
    recent_logged = []
    try:
        with get_sync_db() as session:
            stmt = select(Alert).order_by(desc(Alert.timestamp)).limit(5)
            results = session.execute(stmt).scalars().all()
            for a in results:
                recent_logged.append({
                    "alert_type": a.alert_type,
                    "severity": a.severity,
                    "node_id": a.node_id,
                    "message": a.message,
                    "timestamp": a.timestamp.strftime("%Y-%m-%d %H:%M:%S")
                })
    except Exception:
        pass
            
    lines = []
    if active_alerts:
        lines.append("Active Alerts (Real-Time):")
        for alert in active_alerts:
            lines.append(f"  - [{alert.alert_type}] ({alert.severity}) Node {alert.node_id}: {alert.message} at {alert.timestamp}")
    else:
        lines.append("No active alerts detected on running simulation nodes.")
        
    if recent_logged:
        lines.append("\nRecent Logged Alerts History (Database):")
        for alert in recent_logged:
            lines.append(f"  - [{alert.get('alert_type', '')}] ({alert.get('severity', '')}) Node {alert.get('node_id', '')}: {alert.get('message', '')} at {alert.get('timestamp', '')}")
            
    return "\n".join(lines)

def format_node_status():
    """Formats node network health listings."""
    try:
        nodes = get_network_health()
    except Exception:
        nodes = []
        
    lines = []
    for node in nodes:
        lines.append(
            f"  * Node: {node.node_id:<15} | Status: {node.network_health_status:<10} | NHI Score: {node.network_health_score:<6.2f} | Battery: {node.battery_level:>5.1f}% | Latency: {node.latency_ms:>6.1f} ms | RSSI: {node.signal_strength:>6.1f} dBm"
        )
    return "\n".join(lines)

@router.get("/export/telemetry")
def export_telemetry():
    """Streams the master processed csv telemetry database table on the fly."""
    def generate():
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "timestamp", "unix_ts", "node_id", "condition", "temp", "humidity",
            "pressure", "wind_speed", "battery_level", "signal_strength",
            "latency_ms", "packet_loss_rate", "seq_num", "anomaly_flag"
        ])
        yield output.getvalue()
        output.seek(0)
        output.truncate(0)
        
        try:
            with get_sync_db() as session:
                # Query in batches to keep memory usage low
                stmt = select(Telemetry).order_by(Telemetry.timestamp.asc())
                chunk_size = 1000
                offset = 0
                while True:
                    chunk_stmt = stmt.offset(offset).limit(chunk_size)
                    results = session.execute(chunk_stmt).scalars().all()
                    if not results:
                        break
                    for t in results:
                        writer.writerow([
                            t.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                            t.unix_ts,
                            t.node_id,
                            t.condition,
                            t.temp or 0.0,
                            t.humidity or 0.0,
                            t.pressure or 0.0,
                            t.wind_speed or 0.0,
                            t.battery_level or 0.0,
                            t.signal_strength or 0.0,
                            t.latency_ms or 0.0,
                            t.packet_loss_rate or 0.0,
                            t.seq_num or 0,
                            t.anomaly_flag
                        ])
                    yield output.getvalue()
                    output.seek(0)
                    output.truncate(0)
                    offset += chunk_size
        except Exception as e:
            print(f"Error streaming telemetry export: {e}")
            
    return StreamingResponse(
        generate(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=wsn_telemetry_dataset.csv"}
    )

@router.get("/export/predictions")
def export_predictions(type: str = Query(..., description="Target predictive output type to export")):
    """Streams predictions history from the database as a CSV output."""
    pred_models = {
        "temp_pred": "temp_model",
        "humidity_pred": "humidity_model",
        "battery_pred": "battery_model",
        "latency_pred": "latency_model",
        "packet_loss_pred": "packet_loss_model"
    }
    
    if type not in pred_models:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid prediction dataset type: '{type}'. Available: {list(pred_models.keys())}"
        )
        
    model_key = pred_models[type]
    
    def generate():
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(["timestamp", "unix_ts", "actual", "predicted"])
        yield output.getvalue()
        output.seek(0)
        output.truncate(0)
        
        try:
            with get_sync_db() as session:
                stmt = select(PredictionsHistory).where(PredictionsHistory.model_key == model_key).order_by(PredictionsHistory.timestamp.asc())
                results = session.execute(stmt).scalars().all()
                for r in results:
                    writer.writerow([
                        r.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                        r.unix_ts,
                        r.actual,
                        r.predicted
                    ])
                yield output.getvalue()
        except Exception as e:
            print(f"Error streaming predictions: {e}")
            
    return StreamingResponse(
        generate(),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={type}_export.csv"}
    )

@router.get("/export/alerts")
def export_alerts():
    """Converts PostgreSQL database alerts ledger into standard CSV streams on the fly."""
    def generate():
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(["timestamp", "unix_ts", "node_id", "alert_type", "severity", "message", "value", "resolved_at"])
        yield output.getvalue()
        output.seek(0)
        output.truncate(0)
        
        try:
            with get_sync_db() as session:
                stmt = select(Alert).order_by(Alert.timestamp.asc())
                results = session.execute(stmt).scalars().all()
                for a in results:
                    res_at = a.resolved_at.strftime("%Y-%m-%d %H:%M:%S") if a.resolved_at else ""
                    writer.writerow([
                        a.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                        a.unix_ts,
                        a.node_id,
                        a.alert_type,
                        a.severity,
                        a.message,
                        a.value,
                        res_at
                    ])
                yield output.getvalue()
        except Exception as e:
            print(f"Error streaming alerts: {e}")
            
    return StreamingResponse(
        generate(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=alerts_history_export.csv"}
    )

@router.get("/export/report/anomaly")
def export_report_anomaly():
    """Serves static Exploratory Data Analysis and Anomaly Detection report."""
    report_path = os.path.join(REPORTS_DIR, "EDA_report.txt")
    if not os.path.exists(report_path):
        raise HTTPException(status_code=404, detail="Exploratory Data Analysis / Anomaly report not found.")
    return FileResponse(path=report_path, media_type="text/plain", filename="wsn_anomaly_report.txt")

@router.get("/export/report/network-health")
def export_report_network_health():
    """Serves static Network Health Index (NHI) analysis metrics report."""
    report_path = os.path.join(REPORTS_DIR, "network_health_report.txt")
    if not os.path.exists(report_path):
        raise HTTPException(status_code=404, detail="WSN network health metrics report not found.")
    return FileResponse(path=report_path, media_type="text/plain", filename="wsn_network_health_report.txt")

@router.get("/reports/system-summary")
def generate_system_summary():
    """Gathers live stats, merges metadata, parses predictions benchmarks, and compiles grid summaries."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # Grid Score Stats
    try:
        sys_score = get_system_score()
        avg_health = round(sys_score.average_health, 2)
        system_status = sys_score.system_status
        status_counts = sys_score.status_counts
    except Exception:
        avg_health = 0.0
        system_status = "UNKNOWN"
        status_counts = {"EXCELLENT": 0, "GOOD": 0, "WARNING": 0, "CRITICAL": 0, "FAILING": 0}
        
    nodes_str = format_node_status()
    alerts_str = format_active_alerts()
    ds_stats = get_dataset_stats()
    pred_metrics = parse_pred_metrics()
    
    report_content = f"""====================================================================
                  WSN GRID SYSTEM SUMMARY REPORT
====================================================================
Generated Timestamp: {timestamp}

1. GRID SCORE & NETWORK HEALTH
------------------------------
Average Grid-wide Health Score: {avg_health}%
Operational Status Category   : {system_status}

Status Distribution:
  * EXCELLENT : {status_counts.get("EXCELLENT", 0)} nodes
  * GOOD      : {status_counts.get("GOOD", 0)} nodes
  * WARNING   : {status_counts.get("WARNING", 0)} nodes
  * CRITICAL  : {status_counts.get("CRITICAL", 0)} nodes
  * FAILING   : {status_counts.get("FAILING", 0)} nodes

2. INDIVIDUAL NODE STATUS
-------------------------
{nodes_str}

3. RECENT & ACTIVE ALERTS
-------------------------
{alerts_str}

4. DATASET PROFILE & STATISTICS
------------------------------
Total Observations Logged : {ds_stats['total_records']}
Total Anomalies Flagged   : {ds_stats['anomaly_count']} ({ds_stats['anomaly_percentage']}%)

Feature Statistics (Min / Max / Mean):
  * Temperature      : [{ds_stats['temp_min']} to {ds_stats['temp_max']}] | Mean: {ds_stats['temp_mean']} °C
  * Humidity         : [{ds_stats['humidity_min']} to {ds_stats['humidity_max']}] | Mean: {ds_stats['humidity_mean']} %
  * Battery Level    : [{ds_stats['battery_min']} to {ds_stats['battery_max']}] | Mean: {ds_stats['battery_mean']} %
  * Latency          : [{ds_stats['latency_min']} to {ds_stats['latency_max']}] | Mean: {ds_stats['latency_mean']} ms
  * Packet Loss Rate : [{ds_stats['loss_min']} to {ds_stats['loss_max']}] | Mean: {ds_stats['loss_mean']} %

5. MACHINE LEARNING PREDICTION METRICS
--------------------------------------
A. Environmental Predictions (Linear Regression):
  * Temperature Model : MAE={pred_metrics['temp_mae']}, RMSE={pred_metrics['temp_rmse']}, R²={pred_metrics['temp_r2']}
  * Humidity Model    : MAE={pred_metrics['hum_mae']}, RMSE={pred_metrics['hum_rmse']}, R²={pred_metrics['hum_r2']}

B. Network Predictions (Gradient Boosting):
  * Battery Model     : MAE={pred_metrics['bat_mae']}, RMSE={pred_metrics['bat_rmse']}, R²={pred_metrics['bat_r2']}
  * Latency Model     : MAE={pred_metrics['lat_mae']}, RMSE={pred_metrics['lat_rmse']}, R²={pred_metrics['lat_r2']}
  * Packet Loss Model : MAE={pred_metrics['loss_mae']}, RMSE={pred_metrics['loss_rmse']}, R²={pred_metrics['loss_r2']}

====================================================================
End of Report
"""
    return StreamingResponse(
        iter([report_content]),
        media_type="text/plain",
        headers={"Content-Disposition": "attachment; filename=wsn_grid_system_summary.txt"}
    )
