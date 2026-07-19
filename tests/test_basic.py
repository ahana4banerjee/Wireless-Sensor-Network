import unittest
import time
import os
import sys

# Ensure project root is in python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.utils.fault_detector import FaultDetector

class TestFaultDetector(unittest.TestCase):
    def setUp(self):
        self.detector = FaultDetector()

    def test_battery_thresholds(self):
        # 1. Normal battery (no alert)
        telemetry = {"unix_ts": time.time(), "battery_level": 85.0}
        alerts = self.detector.check_telemetry("node_01", telemetry)
        self.assertEqual(len(alerts), 0)

        # 2. Low battery (WARNING alert)
        telemetry = {"unix_ts": time.time(), "battery_level": 12.0}
        alerts = self.detector.check_telemetry("node_01", telemetry)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["alert_type"], "BATTERY")
        self.assertEqual(alerts[0]["severity"], "WARNING")

        # 3. Critical battery (CRITICAL alert)
        telemetry = {"unix_ts": time.time(), "battery_level": 4.0}
        alerts = self.detector.check_telemetry("node_01", telemetry)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["alert_type"], "BATTERY")
        self.assertEqual(alerts[0]["severity"], "CRITICAL")

        # 4. Recovered battery (RESOLVED alert)
        telemetry = {"unix_ts": time.time(), "battery_level": 90.0}
        alerts = self.detector.check_telemetry("node_01", telemetry)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["alert_type"], "BATTERY")
        self.assertEqual(alerts[0]["severity"], "RESOLVED")

    def test_rssi_thresholds(self):
        # 1. Normal RSSI
        telemetry = {"unix_ts": time.time(), "signal_strength": -50.0}
        alerts = self.detector.check_telemetry("node_01", telemetry)
        self.assertEqual(len(alerts), 0)

        # 2. Weak RSSI (WARNING)
        telemetry = {"unix_ts": time.time(), "signal_strength": -88.0}
        alerts = self.detector.check_telemetry("node_01", telemetry)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["alert_type"], "SIGNAL_STRENGTH")
        self.assertEqual(alerts[0]["severity"], "WARNING")

    def test_latency_thresholds(self):
        # 1. Normal latency
        telemetry = {"unix_ts": time.time(), "latency_ms": 100.0}
        alerts = self.detector.check_telemetry("node_01", telemetry)
        self.assertEqual(len(alerts), 0)

        # 2. High latency (WARNING)
        telemetry = {"unix_ts": time.time(), "latency_ms": 1200.0}
        alerts = self.detector.check_telemetry("node_01", telemetry)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["alert_type"], "LATENCY")
        self.assertEqual(alerts[0]["severity"], "WARNING")

if __name__ == "__main__":
    unittest.main()
