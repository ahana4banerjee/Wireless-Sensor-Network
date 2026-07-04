import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import logging
logging.basicConfig(level=logging.INFO)

from src.ml.training_manager import retrain_models
from src.api.routes.nodes import get_latest_telemetry_for_all
from src.api.routes.analytics import get_analytics_summary, get_network_health_history
from src.api.routes.predictions import load_predictions

def main():
    print("=== Testing REST API Database Routing ===")
    
    # 1. Telemetry query check
    latest = get_latest_telemetry_for_all()
    print(f"Latest telemetry fetched from DB: {len(latest)} records. Nodes: {[t['node_id'] for t in latest]}")
    
    # 2. Analytics summary check
    summary = get_analytics_summary()
    print(f"Analytics summary from DB: total_records={summary.total_records}, avg_temp={summary.average_temperature}°C")
    
    # 3. Network health history check
    history = get_network_health_history(limit=5)
    print(f"Network health history from DB: {len(history)} records fetched.")
    for h in history:
        print(f"  - Node {h.node_id} ({h.timestamp}): NHI Score {h.network_health_score}")
        
    print("\n=== Testing ML Retraining Pipeline DB Integration ===")
    print("Executing model retraining and validation logging to database...")
    # Run retraining (bootstrap mode to force new model registration & metrics logging)
    success = retrain_models(bootstrap=True)
    if success:
        print("Retraining completed successfully and logged to DB tables!")
        
        # Verify predictions history loaded
        temp_preds = load_predictions("temp_model", limit=5)
        print(f"Logged validation predictions for temp_model: {len(temp_preds)} records. First few:")
        for p in temp_preds:
            print(f"  - Time {p.timestamp}: actual={p.actual}, predicted={p.predicted}")
    else:
        print("FAIL: Retraining failed.")

if __name__ == "__main__":
    main()
