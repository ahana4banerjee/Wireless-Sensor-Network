from datetime import datetime
from typing import Optional, Dict, Any
from sqlmodel import SQLModel, Field
from sqlalchemy import Column, BigInteger, Index, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB

# ==============================================================================
# 1. Telemetry Model
# ==============================================================================
class Telemetry(SQLModel, table=True):
    __tablename__ = "telemetry"
    __table_args__ = (
        Index("idx_telemetry_timestamp", "timestamp"),
        Index("idx_telemetry_node_id", "node_id"),
        Index("idx_telemetry_node_timestamp", "node_id", "timestamp"),
        Index("idx_telemetry_seq_num", "seq_num"),
    )

    # Use BigInteger for time-series row IDs
    id: Optional[int] = Field(
        default=None,
        sa_column=Column(BigInteger, primary_key=True, autoincrement=True)
    )
    timestamp: datetime = Field(nullable=False)
    unix_ts: float = Field(nullable=False)
    node_id: str = Field(nullable=False)
    condition: str = Field(nullable=False)
    temp: Optional[float] = Field(default=None)
    humidity: Optional[float] = Field(default=None)
    pressure: Optional[float] = Field(default=None)
    wind_speed: Optional[float] = Field(default=None)
    battery_level: Optional[float] = Field(default=None)
    signal_strength: Optional[float] = Field(default=None)
    latency_ms: Optional[float] = Field(default=None)
    packet_loss_rate: Optional[float] = Field(default=None)
    seq_num: Optional[int] = Field(default=None)
    anomaly_flag: int = Field(default=0, nullable=False)

# ==============================================================================
# 2. Digital Twin Model
# ==============================================================================
class DigitalTwin(SQLModel, table=True):
    __tablename__ = "digital_twins"

    # node_id serves as the primary key (typically location name, e.g. "Bangalore")
    node_id: str = Field(primary_key=True)
    status: str = Field(default="OFFLINE", nullable=False)
    last_heartbeat: Optional[datetime] = Field(default=None)
    last_data: Optional[datetime] = Field(default=None)
    
    # Store dynamic dict attributes using PostgreSQL JSONB
    sensor_values: Optional[Dict[str, Any]] = Field(
        default=None,
        sa_column=Column(JSONB)
    )
    network_metrics: Optional[Dict[str, Any]] = Field(
        default=None,
        sa_column=Column(JSONB)
    )
    health_score: Optional[float] = Field(default=None)
    updated_at: datetime = Field(
        default_factory=datetime.utcnow,
        nullable=False
    )

# ==============================================================================
# 3. Alerts Model
# ==============================================================================
class Alert(SQLModel, table=True):
    __tablename__ = "alerts"
    __table_args__ = (
        Index("idx_alerts_history", "timestamp"),
        Index("idx_alerts_node_type", "node_id", "alert_type"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    timestamp: datetime = Field(nullable=False)
    unix_ts: float = Field(nullable=False)
    node_id: str = Field(nullable=False)
    alert_type: str = Field(nullable=False) # OFFLINE, BATTERY, LATENCY, SIGNAL_STRENGTH, ANOMALY
    severity: str = Field(nullable=False) # WARNING, CRITICAL
    message: str = Field(nullable=False)
    value: float = Field(nullable=False)
    resolved_at: Optional[datetime] = Field(default=None)

# ==============================================================================
# 4. Model Registry Model
# ==============================================================================
class ModelRegistry(SQLModel, table=True):
    __tablename__ = "model_registry"

    model_key: str = Field(primary_key=True) # e.g. "temp_model", "gb_battery_model"
    active_version: str = Field(nullable=False) # e.g. "v1"
    description: Optional[str] = Field(default=None)
    updated_at: datetime = Field(
        default_factory=datetime.utcnow,
        nullable=False
    )

# ==============================================================================
# 5. Training Runs Model
# ==============================================================================
class TrainingRun(SQLModel, table=True):
    __tablename__ = "training_runs"
    __table_args__ = (
        Index("idx_runs_model_version", "model_key", "version"),
    )

    run_id: Optional[int] = Field(default=None, primary_key=True)
    model_key: str = Field(
        foreign_key="model_registry.model_key",
        nullable=False
    )
    version: str = Field(nullable=False)
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        nullable=False
    )
    dataset_size: int = Field(nullable=False)
    algorithm: str = Field(nullable=False)
    status: str = Field(nullable=False) # ACTIVE, REJECTED, ARCHIVED
    file_path: str = Field(nullable=False)

# ==============================================================================
# 6. Model Metrics Model
# ==============================================================================
class ModelMetrics(SQLModel, table=True):
    __tablename__ = "model_metrics"
    __table_args__ = (
        UniqueConstraint("run_id", "metric_name", name="uq_run_metric"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: int = Field(
        foreign_key="training_runs.run_id",
        nullable=False
    )
    metric_name: str = Field(nullable=False) # MAE, RMSE, R2
    metric_value: float = Field(nullable=False)

# ==============================================================================
# 7. Predictions History Model
# ==============================================================================
class PredictionsHistory(SQLModel, table=True):
    __tablename__ = "predictions_history"
    __table_args__ = (
        Index("idx_predictions_lookup", "model_key", "timestamp"),
    )

    id: Optional[int] = Field(
        default=None,
        sa_column=Column(BigInteger, primary_key=True, autoincrement=True)
    )
    timestamp: datetime = Field(nullable=False)
    unix_ts: float = Field(nullable=False)
    node_id: str = Field(nullable=False)
    model_key: str = Field(
        foreign_key="model_registry.model_key",
        nullable=False
    )
    actual: Optional[float] = Field(default=None)
    predicted: Optional[float] = Field(default=None)

# ==============================================================================
# 8. Maintenance Logs Model
# ==============================================================================
class MaintenanceLog(SQLModel, table=True):
    __tablename__ = "maintenance_logs"

    id: Optional[int] = Field(default=None, primary_key=True)
    node_id: str = Field(nullable=False)
    technician_name: str = Field(nullable=False)
    action_performed: str = Field(nullable=False)
    notes: Optional[str] = Field(default=None)
    performed_at: datetime = Field(
        default_factory=datetime.utcnow,
        nullable=False
    )
