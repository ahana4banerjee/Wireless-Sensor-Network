import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import logging
logging.basicConfig(level=logging.INFO)

from src.utils.digital_twin_manager import twin_manager
from src.backend import save_telemetry_to_db, log_alert

def main():
    print("=== Testing Digital Twin Manager Scaffolding ===")
    twins = twin_manager.get_all()
    print(f"Scaffolded locations in DB: {list(twins.keys())}")
    
    print("\n=== Testing Digital Twin Manager Update ===")
    test_data = {
        "ts": 1782665741.0,
        "node_id": "24:0a:c4:08:32:01",
        "condition": "Clear",
        "temp": 28.5,
        "humidity": 52.0,
        "pressure": 1011.0,
        "wind_speed": 4.2,
        "battery_level": 94.0,
        "signal_strength": -62.0,
        "latency_ms": 120.0,
        "packet_loss_rate": 0.0,
        "seq_num": 105
    }
    
    # Update twin via status
    twin_manager.update_twin(
        node_id="24:0a:c4:08:32:01",
        location="Bangalore",
        data={"battery_level": 93.0, "signal_strength": -63.0},
        msg_type="status"
    )
    print("Status update sent to twin.")
    
    # Update twin via data
    twin_manager.update_twin(
        node_id="24:0a:c4:08:32:01",
        location="Bangalore",
        data=test_data,
        msg_type="data"
    )
    print("Data update sent to twin.")
    
    # Fetch twin
    twin = twin_manager.get_by_id("Bangalore")
    if twin:
        print(f"Retrieved twin for Bangalore: status={twin['status']}, temp={twin['temperature']}°C, battery={twin['battery_level']}%")
    else:
        print("FAIL: Could not retrieve twin for Bangalore")

    print("\n=== Testing Telemetry DB Write ===")
    save_telemetry_to_db(test_data)
    print("Telemetry write completed.")

    print("\n=== Testing Alert DB Write ===")
    alert_payload = {
        "node_id": "Bangalore",
        "alert_type": "BATTERY",
        "severity": "WARNING",
        "message": "Battery is low: 15%",
        "value": 15.0,
        "unix_ts": 1782665741.0
    }
    log_alert(alert_payload)
    print("Alert write completed.")

    # Resolve alert
    resolve_payload = {
        "node_id": "Bangalore",
        "alert_type": "BATTERY",
        "severity": "RESOLVED",
        "message": "Battery recovered to 94%",
        "value": 94.0,
        "unix_ts": 1782665801.0
    }
    log_alert(resolve_payload)
    print("Alert resolution completed.")

if __name__ == "__main__":
    main()
