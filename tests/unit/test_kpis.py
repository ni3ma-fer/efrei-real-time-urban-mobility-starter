"""Calcul des KPI et des répartitions."""
from mobility.domain import kpis


def _vehicle(battery, range_km, status="available", level=None):
    from mobility.domain.rules import battery_level

    return {
        "battery_pct": battery,
        "range_km": range_km,
        "is_disabled": status == "disabled",
        "is_reserved": status == "reserved",
        "is_available": status == "available",
        "status": status,
        "battery_level": level or battery_level(battery).value,
    }


FLEET = [
    _vehicle(10, 5),
    _vehicle(15, 8, status="reserved"),
    _vehicle(30, 20),
    _vehicle(35, 25, status="disabled"),
    _vehicle(80, 60),
    _vehicle(None, None),
]


def test_compute_fleet_kpis():
    result = kpis.compute_fleet_kpis(FLEET)
    assert result["total_vehicles"] == 6
    assert result["available_vehicles"] == 4
    assert result["reserved_vehicles"] == 1
    assert result["disabled_vehicles"] == 1
    assert result["critical_vehicles"] == 2
    assert result["low_battery_vehicles"] == 2
    assert result["ok_battery_vehicles"] == 1
    assert result["unknown_battery_vehicles"] == 1
    assert result["avg_battery_pct"] == 34.0  # (10+15+30+35+80)/5, valeur nulle ignorée
    assert result["avg_range_km"] == 23.6
    assert result["availability_rate_pct"] == 66.7


def test_compute_fleet_kpis_empty():
    result = kpis.compute_fleet_kpis([])
    assert result["total_vehicles"] == 0
    assert result["avg_battery_pct"] is None
    assert result["avg_range_km"] is None
    assert result["availability_rate_pct"] is None


def test_battery_distribution_buckets_and_levels():
    result = kpis.battery_distribution(FLEET + [_vehicle(100, 90)])
    counts = {b["label"]: b["count"] for b in result["buckets"]}
    assert counts["10-20 %"] == 2
    assert counts["30-40 %"] == 2
    assert counts["80-90 %"] == 1
    assert counts["90-100 %"] == 1  # 100 % est rangé dans la dernière tranche
    assert sum(counts.values()) == 6  # la batterie inconnue n'est pas dans l'histogramme
    levels = {item["level"]: item["count"] for item in result["levels"]}
    assert levels == {"critical": 2, "low": 2, "ok": 2, "unknown": 1}


def test_range_distribution_includes_overflow_in_last_bucket():
    result = kpis.range_distribution([_vehicle(50, 3), _vehicle(50, 55), _vehicle(50, 140)])
    counts = {b["label"]: b["count"] for b in result["buckets"]}
    assert counts["0-10 km"] == 1
    assert counts["50-60 km"] == 1
    assert counts["90-100 km"] == 1


def test_status_distribution():
    result = kpis.status_distribution(FLEET)
    assert result == [
        {"status": "available", "count": 4},
        {"status": "reserved", "count": 1},
        {"status": "disabled", "count": 1},
    ]
