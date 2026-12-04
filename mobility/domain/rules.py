"""Règles métier de la flotte.

Ces règles sont la référence unique : l'ETL les applique au chargement et l'API
les réutilise pour les filtres et les KPI. Elles sont documentées dans
docs/data-pipeline.md (section « Règles métier »).
"""
from __future__ import annotations

import math
from enum import Enum
from typing import Any

def is_missing(value: Any) -> bool:
    """Vrai pour None et NaN (valeur absente dans un DataFrame pandas)."""
    if value is None:
        return True
    try:
        return math.isnan(value)
    except TypeError:  # chaîne, booléen non numérique… : valeur présente
        return False


# Seuils du cahier des charges (§5.3) : < 20 % critique, 20-40 % faible, >= 40 % correct.
CRITICAL_BATTERY_THRESHOLD = 20.0
LOW_BATTERY_THRESHOLD = 40.0

# Emprise géographique acceptée (Paris + petite couronne). Les points hors de cette
# boîte sont considérés comme des coordonnées invalides et écartés par l'ETL.
PARIS_BBOX = {
    "lat_min": 48.70,
    "lat_max": 49.05,
    "lon_min": 2.10,
    "lon_max": 2.65,
}


class BatteryLevel(str, Enum):
    """Niveau de batterie affiché sur le dashboard (couleur indicative)."""

    CRITICAL = "critical"  # rouge
    LOW = "low"  # orange
    OK = "ok"  # vert
    UNKNOWN = "unknown"  # batterie absente ou invalide


class VehicleStatus(str, Enum):
    """Statut opérationnel dérivé des indicateurs GBFS."""

    AVAILABLE = "available"
    RESERVED = "reserved"
    DISABLED = "disabled"


def battery_level(battery_pct: float | None) -> BatteryLevel:
    """Classe une charge (en %) selon les seuils du cahier des charges."""
    if is_missing(battery_pct):
        return BatteryLevel.UNKNOWN
    if battery_pct < CRITICAL_BATTERY_THRESHOLD:
        return BatteryLevel.CRITICAL
    if battery_pct < LOW_BATTERY_THRESHOLD:
        return BatteryLevel.LOW
    return BatteryLevel.OK


def is_available(is_disabled: bool, is_reserved: bool) -> bool:
    """Disponibilité estimée : ni désactivé, ni réservé.

    Règle simplifiée imposée par les données GBFS : elle ne garantit pas la
    disponibilité commerciale réelle (véhicule hors zone, en maintenance non
    signalée, batterie trop faible pour être loué, etc.).
    """
    return not is_disabled and not is_reserved


def vehicle_status(is_disabled: bool, is_reserved: bool) -> VehicleStatus:
    """Statut unique d'un véhicule. La désactivation prime sur la réservation."""
    if is_disabled:
        return VehicleStatus.DISABLED
    if is_reserved:
        return VehicleStatus.RESERVED
    return VehicleStatus.AVAILABLE


def normalize_battery_pct(raw: float | None) -> float | None:
    """Convertit ``current_fuel_percent`` en pourcentage 0-100.

    Le standard GBFS publie une fraction entre 0 et 1 (0.88 = 88 %). Une valeur
    déjà exprimée entre 1 et 100 est conservée telle quelle (tolérance si le
    fournisseur change de convention). Toute autre valeur est invalide.
    """
    if is_missing(raw):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if 0.0 <= value <= 1.0:
        return round(value * 100.0, 1)
    if 1.0 < value <= 100.0:
        return round(value, 1)
    return None


def meters_to_km(raw: float | None) -> float | None:
    """Convertit une autonomie en mètres vers des kilomètres (valeurs négatives rejetées)."""
    if is_missing(raw):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value < 0:
        return None
    return round(value / 1000.0, 2)


def in_paris_bbox(lat: float | None, lon: float | None) -> bool:
    """Vrai si les coordonnées sont présentes et dans l'emprise de Paris."""
    if is_missing(lat) or is_missing(lon):
        return False
    return (
        PARIS_BBOX["lat_min"] <= lat <= PARIS_BBOX["lat_max"]
        and PARIS_BBOX["lon_min"] <= lon <= PARIS_BBOX["lon_max"]
    )
