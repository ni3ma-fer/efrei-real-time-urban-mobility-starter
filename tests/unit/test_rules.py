"""Règles métier : seuils de batterie, disponibilité, conversions d'unités, emprise."""
import math

import pytest

from mobility.domain import rules
from mobility.domain.rules import BatteryLevel, VehicleStatus


@pytest.mark.parametrize(
    ("pct", "expected"),
    [
        (0, BatteryLevel.CRITICAL),
        (19.9, BatteryLevel.CRITICAL),
        (20, BatteryLevel.LOW),  # borne basse incluse dans « faible »
        (39.9, BatteryLevel.LOW),
        (40, BatteryLevel.OK),  # borne basse incluse dans « correct »
        (100, BatteryLevel.OK),
        (None, BatteryLevel.UNKNOWN),
        (math.nan, BatteryLevel.UNKNOWN),
    ],
)
def test_battery_level_thresholds(pct, expected):
    assert rules.battery_level(pct) is expected


@pytest.mark.parametrize(
    ("disabled", "reserved", "available", "status"),
    [
        (False, False, True, VehicleStatus.AVAILABLE),
        (False, True, False, VehicleStatus.RESERVED),
        (True, False, False, VehicleStatus.DISABLED),
        (True, True, False, VehicleStatus.DISABLED),  # la désactivation prime
    ],
)
def test_availability_and_status(disabled, reserved, available, status):
    assert rules.is_available(disabled, reserved) is available
    assert rules.vehicle_status(disabled, reserved) is status


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (0.88, 88.0),
        (0, 0.0),
        (1, 100.0),
        (0.095, 9.5),
        (55, 55.0),  # déjà en pourcentage
        (100, 100.0),
        (150, None),
        (-0.1, None),
        (None, None),
        (math.nan, None),
        ("abc", None),
        ("0.5", 50.0),
    ],
)
def test_normalize_battery_pct(raw, expected):
    assert rules.normalize_battery_pct(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(67562, 67.56), (0, 0.0), (-5, None), (None, None), (math.nan, None), ("x", None), ("1500", 1.5)],
)
def test_meters_to_km(raw, expected):
    assert rules.meters_to_km(raw) == expected


@pytest.mark.parametrize(
    ("lat", "lon", "inside"),
    [
        (48.8566, 2.3522, True),
        (48.70, 2.10, True),
        (45.76, 4.83, False),  # Lyon
        (0.0, 0.0, False),
        (None, 2.35, False),
        (48.85, math.nan, False),
    ],
)
def test_in_paris_bbox(lat, lon, inside):
    assert rules.in_paris_bbox(lat, lon) is inside
