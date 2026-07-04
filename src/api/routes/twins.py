"""
Digital Twin API Router
=======================
Exposes the real-time Digital Twin state maintained by backend.py.

Endpoints:
    GET /api/twins              — All node twins with full state
    GET /api/twins/summary      — Lightweight summary stats
    GET /api/twins/{node_id}    — Single twin by node_id, location, or MAC
"""

import os
import json
import time
from fastapi import APIRouter, HTTPException
from typing import Any, Dict

router = APIRouter()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(BASE_DIR, "..", "..", ".."))
TWINS_STATE_PATH = os.path.join(PROJECT_ROOT, "data", "twins", "twins_state.json")


from src.utils.digital_twin_manager import twin_manager

@router.get("/twins")
def get_all_twins():
    """
    Returns the complete Digital Twin registry from PostgreSQL.
    Each entry contains real-time sensor values, network health metrics,
    computed health score, and online/offline status.
    """
    twins = twin_manager.get_all()
    return {
        "count": len(twins),
        "twins": list(twins.values())
    }


@router.get("/twins/summary")
def get_twins_summary():
    """Returns lightweight aggregate stats across all twins from PostgreSQL."""
    return twin_manager.get_summary()


@router.get("/twins/{node_id}")
def get_twin(node_id: str):
    """
    Returns the Digital Twin for a specific node from PostgreSQL.

    The `node_id` path parameter is resolved in priority order:
      1. Direct key match (location name, e.g. "Bangalore")
      2. Match on `node_id` field (e.g. "node_01")
      3. Match on `mac_address` field (e.g. "24:0a:c4:08:32:01")

    Returns 404 if not found.
    """
    twin = twin_manager.get_by_id(node_id)
    if not twin:
        raise HTTPException(
            status_code=404,
            detail=f"No Digital Twin found for identifier '{node_id}'. "
                   f"Use the node_id, location name, or MAC address."
        )
    return twin
