"""Calcul des indicateurs de flotte.

Fonctions pures, sans dépendance à une base : l'ETL les applique pour historiser
les agrégats de chaque snapshot, l'API pour répondre au dashboard selon les filtres.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from mobility.domain.rules import BatteryLevel, VehicleStatus

# Tranches de batterie (en %) pour l'histogramme de répartition.
BATTERY_BUCKETS: list[tuple[int, int]] = [(i, i + 10) for i in range(0, 100, 10)]
# Tranches d'autonomie (en km) pour la distribution des autonomies.
RANGE_BUCKETS_KM: list[tuple[int, int]] = [(0, 10), (10, 20), (20, 30), (30, 40), (40, 50),
                                           (50, 60), (60, 70), (70, 80), (80, 90), (90, 100)]


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def _present(value: Any) -> bool:
    return value is not None and value == value  # exclut None et NaN


def compute_fleet_kpis(vehicles: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Indicateurs du cahier des charges (§5.3) pour un ensemble de véhicules.

    Chaque véhicule doit exposer : ``battery_pct``, ``range_km``, ``is_disabled``,
    ``is_reserved``, ``is_available`` et ``battery_level``.
    """
    total = available = disabled = reserved = 0
    levels: Counter[str] = Counter()
    batteries: list[float] = []
    ranges: list[float] = []

    for v in vehicles:
        total += 1
        available += bool(v.get("is_available"))
        disabled += bool(v.get("is_disabled"))
        reserved += bool(v.get("is_reserved"))
        levels[str(v.get("battery_level") or BatteryLevel.UNKNOWN.value)] += 1
        if _present(v.get("battery_pct")):
            batteries.append(float(v["battery_pct"]))
        if _present(v.get("range_km")):
            ranges.append(float(v["range_km"]))

    return {
        "total_vehicles": total,
        "available_vehicles": available,
        "disabled_vehicles": disabled,
        "reserved_vehicles": reserved,
        "critical_vehicles": levels[BatteryLevel.CRITICAL.value],
        "low_battery_vehicles": levels[BatteryLevel.LOW.value],
        "ok_battery_vehicles": levels[BatteryLevel.OK.value],
        "unknown_battery_vehicles": levels[BatteryLevel.UNKNOWN.value],
        "avg_battery_pct": _mean(batteries),
        "avg_range_km": _mean(ranges),
        "availability_rate_pct": round(100.0 * available / total, 1) if total else None,
    }


def _bucketize(values: Iterable[float], buckets: list[tuple[int, int]], unit: str) -> list[dict[str, Any]]:
    counts = [0] * len(buckets)
    last = len(buckets) - 1
    for value in values:
        for index, (low, high) in enumerate(buckets):
            # La dernière tranche est fermée à droite (100 % ou plus de 100 km y sont rangés).
            if low <= value < high or (index == last and value >= low):
                counts[index] += 1
                break
    return [
        {"label": f"{low}-{high} {unit}", "min": low, "max": high, "count": count}
        for (low, high), count in zip(buckets, counts)
    ]


def battery_distribution(vehicles: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Histogramme par tranche de 10 % et répartition par niveau (critique/faible/correct)."""
    rows = list(vehicles)
    values = [float(v["battery_pct"]) for v in rows if _present(v.get("battery_pct"))]
    levels = Counter(str(v.get("battery_level") or BatteryLevel.UNKNOWN.value) for v in rows)
    return {
        "buckets": _bucketize(values, BATTERY_BUCKETS, "%"),
        "levels": [{"level": level.value, "count": levels[level.value]} for level in BatteryLevel],
    }


def range_distribution(vehicles: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Distribution des autonomies par tranche de 10 km."""
    values = [float(v["range_km"]) for v in vehicles if _present(v.get("range_km"))]
    return {"buckets": _bucketize(values, RANGE_BUCKETS_KM, "km")}


def status_distribution(vehicles: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Répartition des statuts : disponible, réservé, désactivé."""
    counts = Counter(str(v.get("status")) for v in vehicles)
    return [{"status": status.value, "count": counts[status.value]} for status in VehicleStatus]
