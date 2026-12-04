"""Étape TRANSFORM : nettoyage, validation et normalisation avec Pandas.

Chaque règle est décrite dans docs/data-pipeline.md. Le rapport de qualité
(:class:`QualityReport`) compte les lignes rejetées ou corrigées : il est
enregistré avec chaque exécution dans ``ingestion_runs``.
"""
from __future__ import annotations

import logging
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from mobility.domain import rules

logger = logging.getLogger(__name__)

PARIS_TZ = ZoneInfo("Europe/Paris")

# Colonnes produites, dans l'ordre de chargement.
VEHICLE_COLUMNS = [
    "bike_id",
    "vehicle_type_id",
    "lat",
    "lon",
    "battery_pct",
    "range_km",
    "is_disabled",
    "is_reserved",
    "is_available",
    "status",
    "battery_level",
    "last_reported",
    "snapshot_ts",
]

# Une remontée datée de plus d'1 h dans le futur est une horloge source erronée.
MAX_FUTURE_SKEW = timedelta(hours=1)


@dataclass
class QualityReport:
    """Compteurs de qualité des données d'un snapshot."""

    received: int = 0
    missing_id: int = 0
    duplicates: int = 0
    invalid_coordinates: int = 0
    invalid_battery: int = 0
    invalid_range: int = 0
    invalid_last_reported: int = 0
    loaded: int = 0

    def as_dict(self) -> dict[str, int]:
        return asdict(self)


def _to_bool(value: Any) -> bool:
    """Interprète les booléens GBFS (bool, 0/1 ou chaîne). Valeur absente -> False."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not rules.is_missing(value):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    return False


def _parse_epoch(value: Any, now: datetime) -> datetime | None:
    """Convertit un timestamp POSIX (secondes) en datetime UTC ; rejette les valeurs aberrantes."""
    if value is None or isinstance(value, bool):
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(seconds) or seconds <= 0:
        return None
    try:
        parsed = datetime.fromtimestamp(seconds, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    if parsed > now + MAX_FUTURE_SKEW:
        return None
    return parsed


def empty_vehicles_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=VEHICLE_COLUMNS)


def transform_vehicles(
    raw_vehicles: list[dict[str, Any]], snapshot_ts: datetime
) -> tuple[pd.DataFrame, QualityReport]:
    """Nettoie les véhicules bruts GBFS et retourne un DataFrame normalisé + rapport de qualité.

    Règles appliquées, dans l'ordre :
    1. identifiant ``bike_id`` obligatoire (sinon ligne rejetée) ;
    2. doublons : on garde la remontée la plus récente par ``bike_id`` ;
    3. coordonnées obligatoires et dans l'emprise de Paris (sinon ligne rejetée) ;
    4. batterie normalisée en % (0-100), valeur invalide -> NULL (ligne conservée) ;
    5. autonomie convertie en km, valeur invalide -> NULL (ligne conservée) ;
    6. ``last_reported`` converti en UTC, valeur absente/aberrante -> NULL ;
    7. dérivation de ``is_available``, ``status`` et ``battery_level``.
    """
    report = QualityReport(received=len(raw_vehicles))
    if not raw_vehicles:
        return empty_vehicles_frame(), report

    df = pd.DataFrame.from_records(raw_vehicles)
    for column in ("bike_id", "vehicle_type_id", "lat", "lon", "current_fuel_percent",
                   "current_range_meters", "is_disabled", "is_reserved", "last_reported"):
        if column not in df.columns:
            df[column] = None

    # 1. Identifiant obligatoire
    df["bike_id"] = df["bike_id"].astype("string").str.strip()
    missing_id = df["bike_id"].isna() | (df["bike_id"] == "")
    report.missing_id = int(missing_id.sum())
    df = df.loc[~missing_id].copy()

    # 6. Dates (calculées avant le dédoublonnage pour garder la plus récente)
    parsed_dates = df["last_reported"].map(lambda v: _parse_epoch(v, snapshot_ts))
    report.invalid_last_reported = int(parsed_dates.isna().sum())
    df["last_reported"] = pd.to_datetime(parsed_dates, utc=True)

    # 2. Doublons
    before = len(df)
    df = df.sort_values("last_reported", ascending=False, na_position="last")
    df = df.drop_duplicates(subset="bike_id", keep="first")
    report.duplicates = before - len(df)

    # 3. Coordonnées
    df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
    df["lon"] = pd.to_numeric(df["lon"], errors="coerce")
    valid_coords = [rules.in_paris_bbox(lat, lon) for lat, lon in zip(df["lat"], df["lon"])]
    report.invalid_coordinates = len(df) - sum(valid_coords)
    df = df.loc[valid_coords].copy()

    # 4. Batterie en %
    df["battery_pct"] = df["current_fuel_percent"].map(rules.normalize_battery_pct)
    raw_battery_present = df["current_fuel_percent"].notna()
    report.invalid_battery = int((raw_battery_present & df["battery_pct"].isna()).sum())

    # 5. Autonomie en km
    df["range_km"] = df["current_range_meters"].map(rules.meters_to_km)
    raw_range_present = df["current_range_meters"].notna()
    report.invalid_range = int((raw_range_present & df["range_km"].isna()).sum())

    # 7. Statuts dérivés
    df["is_disabled"] = df["is_disabled"].map(_to_bool)
    df["is_reserved"] = df["is_reserved"].map(_to_bool)
    df["is_available"] = [rules.is_available(d, r) for d, r in zip(df["is_disabled"], df["is_reserved"])]
    df["status"] = [rules.vehicle_status(d, r).value for d, r in zip(df["is_disabled"], df["is_reserved"])]
    df["battery_level"] = df["battery_pct"].map(lambda v: rules.battery_level(v).value)

    df["vehicle_type_id"] = df["vehicle_type_id"].astype("string").fillna("unknown")
    df["snapshot_ts"] = pd.Timestamp(snapshot_ts)

    df = df[VEHICLE_COLUMNS].sort_values("bike_id").reset_index(drop=True)
    # Pandas -> types Python natifs (None au lieu de NaN/NaT) pour les drivers de base.
    df = df.astype(object).where(pd.notna(df), None)
    report.loaded = len(df)

    logger.info("Transformation véhicules : %s", report.as_dict())
    return df, report


def transform_vehicle_types(raw_types: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalise le référentiel ``vehicle_types`` (autonomie max en km)."""
    result = []
    for item in raw_types:
        type_id = item.get("vehicle_type_id")
        if not type_id:
            continue
        result.append(
            {
                "vehicle_type_id": str(type_id),
                "form_factor": item.get("form_factor"),
                "propulsion_type": item.get("propulsion_type"),
                "max_range_km": rules.meters_to_km(item.get("max_range_meters")),
            }
        )
    return result


def _bounded(value: Any, low: float, high: float) -> float | None:
    """Retourne la valeur numérique si elle est dans [low, high], sinon None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if low <= number <= high else None


def transform_weather(current: dict[str, Any] | None, fetched_at: datetime) -> dict[str, Any] | None:
    """Normalise la météo Open-Meteo ``current`` (heure locale Paris -> UTC, bornes physiques)."""
    if not current:
        return None
    observed_at = fetched_at
    raw_time = current.get("time")
    if isinstance(raw_time, str):
        try:
            observed_at = datetime.fromisoformat(raw_time).replace(tzinfo=PARIS_TZ).astimezone(timezone.utc)
        except ValueError:
            logger.warning("Horodatage météo invalide (%r), heure de collecte utilisée.", raw_time)
    return {
        "observed_at": observed_at,
        "temperature_c": _bounded(current.get("temperature_2m"), -50, 60),
        "humidity_pct": _bounded(current.get("relative_humidity_2m"), 0, 100),
        "precipitation_mm": _bounded(current.get("precipitation"), 0, 500),
        "wind_speed_kmh": _bounded(current.get("wind_speed_10m"), 0, 400),
    }
