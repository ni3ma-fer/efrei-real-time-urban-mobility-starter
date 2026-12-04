"""Fabriques de données de test (importables depuis les modules de test)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

SNAPSHOT_TS = datetime(2026, 12, 4, 9, 30, tzinfo=timezone.utc)
EPOCH_RECENT = int(datetime(2026, 12, 4, 9, 25, tzinfo=timezone.utc).timestamp())
EPOCH_OLDER = int(datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc).timestamp())


def make_raw_vehicle(bike_id: str = "bike-1", **overrides: Any) -> dict[str, Any]:
    """Véhicule au format GBFS ``free_bike_status``."""
    vehicle = {
        "bike_id": bike_id,
        "vehicle_type_id": "dott_bicycle",
        "lat": 48.8566,
        "lon": 2.3522,
        "current_fuel_percent": 0.75,
        "current_range_meters": 45000,
        "is_disabled": False,
        "is_reserved": False,
        "last_reported": EPOCH_RECENT,
    }
    vehicle.update(overrides)
    return vehicle
