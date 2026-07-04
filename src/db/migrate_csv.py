import os
import sys
import pandas as pd

# Setup paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(BASE_DIR, "..", ".."))
sys.path.append(PROJECT_ROOT)

from src.api.database import sync_engine

DATASET_PATH = os.path.join(PROJECT_ROOT, "data", "processed", "wsn_dataset.csv")

def run_migration():
    print("=== Starting WSN CSV Data Migration ===")
    if not os.path.exists(DATASET_PATH):
        print(f"Error: Unified dataset not found at {DATASET_PATH}")
        sys.exit(1)
        
    try:
        # Load dataset
        df = pd.read_csv(DATASET_PATH)
        print(f"Loaded {len(df)} rows from {DATASET_PATH}")
        
        # Telemetry columns: timestamp, unix_ts, node_id, condition, temp, humidity, 
        # pressure, wind_speed, battery_level, signal_strength, latency_ms, packet_loss_rate, 
        # seq_num, anomaly_flag
        db_columns = [
            "timestamp", "unix_ts", "node_id", "condition", "temp", "humidity",
            "pressure", "wind_speed", "battery_level", "signal_strength",
            "latency_ms", "packet_loss_rate", "seq_num", "anomaly_flag"
        ]
        
        # Filter columns to only what is defined in the database schema
        valid_cols = [col for col in db_columns if col in df.columns]
        migrate_df = df[valid_cols].copy()
        
        # Ensure timestamp is parsed properly for PostgreSQL timestamptz columns
        migrate_df["timestamp"] = pd.to_datetime(migrate_df["timestamp"], format='mixed')
        
        # Clear existing telemetry table to avoid duplicate keys during migration
        from sqlalchemy import text
        with sync_engine.begin() as conn:
            conn.execute(text("TRUNCATE TABLE telemetry RESTART IDENTITY CASCADE;"))
            print("Truncated existing telemetry records in database to prepare for fresh load.")
        
        # Insert records into database
        print("Inserting records into PostgreSQL 'telemetry' table...")
        migrate_df.to_sql(
            name="telemetry",
            con=sync_engine,
            if_exists="append",
            index=False,
            chunksize=1000
        )
        print(f"Successfully migrated {len(migrate_df)} rows to 'telemetry' table!")
        
    except Exception as e:
        print(f"Migration failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    run_migration()
