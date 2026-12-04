"""Fonctions sans Streamlit : couleurs, filtres, mise en forme, données de la carte."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

PARIS_TZ = ZoneInfo("Europe/Paris")
PARIS_CENTER = (48.8566, 2.3522)

# Niveaux de batterie : couleurs imposées par le cahier des charges (rouge / orange / vert),
# prises dans la palette « status ». Le rouge et le vert se confondent en vision
# deutéranope : la couleur n'est jamais seule (libellés, taille et contour sur la carte).
LEVEL_COLORS = {
    "critical": "#dc3c3d",
    "low": "#f18a59",
    "ok": "#0aac23",
    "unknown": "#8a8a8a",
}
LEVEL_LABELS = {
    "critical": "Critique (< 20 %)",
    "low": "Faible (20-40 %)",
    "ok": "Correct (≥ 40 %)",
    "unknown": "Inconnue",
}
LEVEL_ORDER = ["critical", "low", "ok", "unknown"]

# Statuts : palette catégorielle validée (séparation CVD et vision normale OK).
STATUS_COLORS = {"available": "#257de0", "reserved": "#f2a600", "disabled": "#e24d8b"}
STATUS_LABELS = {"available": "Disponible (estimé)", "reserved": "Réservé", "disabled": "Désactivé"}

SERIES_COLOR = "#257de0"  # série unique (autonomie, batterie moyenne)
WEATHER_COLOR = "#6a4ce2"

PERIODS = {
    "Dernière heure": timedelta(hours=1),
    "6 dernières heures": timedelta(hours=6),
    "24 dernières heures": timedelta(hours=24),
    "7 derniers jours": timedelta(days=7),
}


@dataclass(frozen=True)
class DashboardFilters:
    """État des filtres de la barre latérale."""

    battery_range: tuple[float, float] = (0.0, 100.0)
    range_km: tuple[float, float] = (0.0, 100.0)
    range_km_max: float = 100.0
    availability: str = "all"  # all | available | unavailable
    vehicle_types: tuple[str, ...] = ()
    critical_only: bool = False
    levels: tuple[str, ...] = field(default_factory=tuple)


def filters_to_params(filters: DashboardFilters) -> dict[str, Any]:
    """Traduit les filtres en paramètres de l'API (on omet les bornes « tout »)."""
    params: dict[str, Any] = {}
    low, high = filters.battery_range
    if low > 0:
        params["min_battery"] = low
    if high < 100:
        params["max_battery"] = high
    rmin, rmax = filters.range_km
    if rmin > 0:
        params["min_range_km"] = rmin
    # Le curseur s'arrête à range_km_max : la borne haute à fond signifie « sans limite ».
    if rmax < filters.range_km_max:
        params["max_range_km"] = rmax
    if filters.availability == "available":
        params["available"] = "true"
    elif filters.availability == "unavailable":
        params["available"] = "false"
    if filters.vehicle_types:
        params["vehicle_type"] = list(filters.vehicle_types)
    levels = ("critical",) if filters.critical_only else filters.levels
    if levels:
        params["battery_level"] = list(levels)
    return params


def period_bounds(label: str, now: datetime,
                  custom: tuple[datetime, datetime] | None = None) -> tuple[datetime, datetime]:
    """Bornes UTC de la période d'historique choisie."""
    if custom is not None:
        start, end = custom
        return start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    delta = PERIODS.get(label, PERIODS["24 dernières heures"])
    return now - delta, now


def parse_dt(value: str | datetime | None) -> datetime | None:
    """Datetime ISO de l'API -> datetime avec fuseau."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def format_paris(value: str | datetime | None, fmt: str = "%d/%m/%Y %H:%M") -> str:
    parsed = parse_dt(value)
    return parsed.astimezone(PARIS_TZ).strftime(fmt) if parsed else "—"


def format_age(value: str | datetime | None, now: datetime) -> str:
    """Âge lisible : « il y a 3 min »."""
    parsed = parse_dt(value)
    if parsed is None:
        return "jamais"
    seconds = max(0, int((now - parsed).total_seconds()))
    if seconds < 60:
        return f"il y a {seconds} s"
    if seconds < 3600:
        return f"il y a {seconds // 60} min"
    if seconds < 86400:
        return f"il y a {seconds // 3600} h {seconds % 3600 // 60:02d}"
    return f"il y a {seconds // 86400} j"


def freshness_state(value: str | datetime | None, now: datetime, interval_minutes: int = 5) -> str:
    """``fresh`` (≤ 2 collectes de retard), ``late`` ou ``stale`` (> 1 h) — affichage du bandeau."""
    parsed = parse_dt(value)
    if parsed is None:
        return "stale"
    age = now - parsed
    if age <= timedelta(minutes=2 * interval_minutes + 1):
        return "fresh"
    if age <= timedelta(hours=1):
        return "late"
    return "stale"


def fmt_number(value: float | int | None, suffix: str = "", decimals: int = 0) -> str:
    """Nombre au format français (espace fine pour les milliers, virgule décimale)."""
    if value is None:
        return "—"
    text = f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",")
    return f"{text}{suffix}"


def vehicles_frame(items: list[dict[str, Any]]) -> pd.DataFrame:
    """Véhicules de l'API -> DataFrame avec libellés français et couleurs."""
    columns = ["bike_id", "vehicle_type_id", "lat", "lon", "battery_pct", "range_km", "status",
               "battery_level", "is_available", "last_reported"]
    df = pd.DataFrame(items, columns=columns) if items else pd.DataFrame(columns=columns)
    df["level_label"] = df["battery_level"].map(LEVEL_LABELS).fillna(LEVEL_LABELS["unknown"])
    df["status_label"] = df["status"].map(STATUS_LABELS).fillna(df["status"])
    df["color"] = df["battery_level"].map(LEVEL_COLORS).fillna(LEVEL_COLORS["unknown"])
    return df


def table_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Colonnes lisibles pour l'affichage tabulaire et l'export CSV."""
    out = pd.DataFrame({
        "Identifiant": df["bike_id"],
        "Type": df["vehicle_type_id"],
        "Batterie (%)": df["battery_pct"],
        "Niveau": df["level_label"],
        "Autonomie (km)": df["range_km"],
        "Statut": df["status_label"],
        "Latitude": df["lat"],
        "Longitude": df["lon"],
        "Dernière remontée (Paris)": [format_paris(v) for v in df["last_reported"]],
    })
    return out.sort_values("Batterie (%)", na_position="last").reset_index(drop=True)


def marker_style(level: str) -> dict[str, Any]:
    """Style d'un point de la carte. Second codage : les critiques sont plus gros et cerclés de noir."""
    color = LEVEL_COLORS.get(level, LEVEL_COLORS["unknown"])
    critical = level == "critical"
    return {
        "radius": 6 if critical else 4,
        "color": "#191919" if critical else "#ffffff",
        "weight": 1.5 if critical else 0.8,
        "fillColor": color,
        "fillOpacity": 0.9,
    }


def vehicles_geojson(df: pd.DataFrame) -> dict[str, Any]:
    """FeatureCollection GeoJSON pour la couche Folium (un point par véhicule)."""
    features = []
    for row in df.itertuples(index=False):
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [row.lon, row.lat]},
            "properties": {
                "bike_id": row.bike_id,
                "battery_level": row.battery_level,
                "batterie": fmt_number(row.battery_pct, " %") if pd.notna(row.battery_pct) else "—",
                "autonomie": fmt_number(row.range_km, " km", 1) if pd.notna(row.range_km) else "—",
                "niveau": row.level_label,
                "statut": row.status_label,
            },
        })
    return {"type": "FeatureCollection", "features": features}


def nearest_vehicle(df: pd.DataFrame, lat: float, lon: float, tolerance_deg: float = 0.0005) -> str | None:
    """Identifiant du véhicule le plus proche d'un clic (``None`` si aucun à ~50 m)."""
    if df.empty or lat is None or lon is None:
        return None
    distances = (df["lat"] - lat) ** 2 + (df["lon"] - lon) ** 2
    index = distances.idxmin()
    if distances[index] > tolerance_deg ** 2:
        return None
    return str(df.loc[index, "bike_id"])


def history_frame(points: list[dict[str, Any]]) -> pd.DataFrame:
    """Points d'historique -> DataFrame indexé en heure de Paris."""
    if not points:
        return pd.DataFrame(columns=["time", "avg_battery_pct", "critical_vehicles", "total_vehicles",
                                     "available_vehicles", "temperature_c"])
    df = pd.DataFrame(points)
    df["time"] = pd.to_datetime(df["snapshot_ts"], utc=True).dt.tz_convert(PARIS_TZ)
    return df.sort_values("time").reset_index(drop=True)
