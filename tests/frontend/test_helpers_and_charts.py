"""Fonctions d'aide et graphiques du dashboard (sans Streamlit)."""
from datetime import datetime, timedelta, timezone

import pytest

from frontend import charts, helpers
from frontend.helpers import DashboardFilters

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)

VEHICLES = [
    {"bike_id": "a", "vehicle_type_id": "dott_bicycle", "lat": 48.8566, "lon": 2.3522, "battery_pct": 12.0,
     "range_km": 6.5, "status": "available", "battery_level": "critical", "is_available": True,
     "last_reported": "2026-12-04T09:55:00Z"},
    {"bike_id": "b", "vehicle_type_id": "dott_bicycle", "lat": 48.86, "lon": 2.36, "battery_pct": None,
     "range_km": None, "status": "disabled", "battery_level": "unknown", "is_available": False,
     "last_reported": None},
]


# ------------------------------------------------------------------- filtres
def test_default_filters_send_no_parameter():
    assert helpers.filters_to_params(DashboardFilters()) == {}


def test_filters_to_params_full():
    params = helpers.filters_to_params(DashboardFilters(
        battery_range=(10, 80), range_km=(5, 50), availability="available",
        vehicle_types=("dott_bicycle",), levels=("low", "ok")))
    assert params == {"min_battery": 10, "max_battery": 80, "min_range_km": 5, "max_range_km": 50,
                      "available": "true", "vehicle_type": ["dott_bicycle"], "battery_level": ["low", "ok"]}


def test_critical_only_overrides_levels_and_unavailable():
    params = helpers.filters_to_params(DashboardFilters(critical_only=True, levels=("ok",),
                                                        availability="unavailable"))
    assert params == {"battery_level": ["critical"], "available": "false"}


def test_period_bounds():
    assert helpers.period_bounds("Dernière heure", NOW) == (NOW - timedelta(hours=1), NOW)
    assert helpers.period_bounds("inconnue", NOW) == (NOW - timedelta(hours=24), NOW)
    paris = datetime(2026, 12, 4, 0, 0, tzinfo=helpers.PARIS_TZ)
    start, end = helpers.period_bounds("Personnalisée", NOW, (paris, paris + timedelta(hours=1)))
    assert start == datetime(2026, 12, 3, 23, 0, tzinfo=timezone.utc)
    assert end.tzinfo == timezone.utc


# ------------------------------------------------------------- mise en forme
def test_parse_and_format_dates():
    assert helpers.parse_dt(None) is None
    assert helpers.parse_dt("2026-12-04T09:00:00Z") == datetime(2026, 12, 4, 9, tzinfo=timezone.utc)
    assert helpers.parse_dt("2026-12-04T09:00:00").tzinfo == timezone.utc
    assert helpers.parse_dt(datetime(2026, 12, 4)).tzinfo == timezone.utc
    assert helpers.format_paris("2026-12-04T09:00:00Z") == "04/12/2026 10:00"
    assert helpers.format_paris(None) == "—"


@pytest.mark.parametrize(
    ("delta", "expected"),
    [(timedelta(seconds=20), "il y a 20 s"), (timedelta(minutes=3), "il y a 3 min"),
     (timedelta(hours=2, minutes=5), "il y a 2 h 05"), (timedelta(days=3), "il y a 3 j")],
)
def test_format_age(delta, expected):
    assert helpers.format_age(NOW - delta, NOW) == expected


def test_format_age_never():
    assert helpers.format_age(None, NOW) == "jamais"


@pytest.mark.parametrize(
    ("delta", "state"),
    [(timedelta(minutes=4), "fresh"), (timedelta(minutes=30), "late"), (timedelta(hours=3), "stale")],
)
def test_freshness_state(delta, state):
    assert helpers.freshness_state(NOW - delta, NOW) == state
    assert helpers.freshness_state(None, NOW) == "stale"


def test_fmt_number_french():
    assert helpers.fmt_number(5035) == "5 035"
    assert helpers.fmt_number(53.47, " %", 1) == "53,5 %"
    assert helpers.fmt_number(None) == "—"


# ---------------------------------------------------------------- données carte
def test_vehicles_frame_labels_and_colors():
    df = helpers.vehicles_frame(VEHICLES)
    assert list(df["color"]) == [helpers.LEVEL_COLORS["critical"], helpers.LEVEL_COLORS["unknown"]]
    assert df.loc[0, "level_label"] == "Critique (< 20 %)"
    assert df.loc[1, "status_label"] == "Désactivé"
    assert helpers.vehicles_frame([]).empty


def test_table_frame_sorted_by_battery():
    table = helpers.table_frame(helpers.vehicles_frame(VEHICLES))
    assert list(table["Identifiant"]) == ["a", "b"]  # batterie inconnue en dernier
    assert table.loc[0, "Dernière remontée (Paris)"] == "04/12/2026 10:55"


def test_marker_style_secondary_encoding_for_critical():
    critical, ok = helpers.marker_style("critical"), helpers.marker_style("ok")
    assert critical["radius"] > ok["radius"]
    assert critical["color"] == "#191919"
    assert helpers.marker_style("weird")["fillColor"] == helpers.LEVEL_COLORS["unknown"]


def test_geojson_and_nearest_vehicle():
    df = helpers.vehicles_frame(VEHICLES)
    geo = helpers.vehicles_geojson(df)
    assert geo["features"][0]["geometry"]["coordinates"] == [2.3522, 48.8566]
    assert geo["features"][0]["properties"]["batterie"] == "12 %"
    assert geo["features"][1]["properties"]["autonomie"] == "—"
    assert helpers.nearest_vehicle(df, 48.85661, 2.35221) == "a"
    assert helpers.nearest_vehicle(df, 48.90, 2.30) is None
    assert helpers.nearest_vehicle(df.iloc[0:0], 48.85, 2.35) is None


def test_history_frame():
    df = helpers.history_frame([{"snapshot_ts": "2026-12-04T09:05:00Z", "avg_battery_pct": 50.0},
                                {"snapshot_ts": "2026-12-04T09:00:00Z", "avg_battery_pct": 52.0}])
    assert list(df["avg_battery_pct"]) == [52.0, 50.0]
    assert str(df["time"].dt.tz) == "Europe/Paris"
    assert helpers.history_frame([]).empty


# -------------------------------------------------------------------- graphiques
LEVELS = [{"level": "critical", "count": 5}, {"level": "low", "count": 10},
          {"level": "ok", "count": 35}, {"level": "unknown", "count": 0}]


def test_battery_levels_chart_colors_and_labels():
    fig = charts.battery_levels_chart(LEVELS)
    bar = fig.data[0]
    assert list(bar.y) == ["Critique (< 20 %)", "Faible (20-40 %)", "Correct (≥ 40 %)"]  # inconnue vide masquée
    assert list(bar.marker.color) == ["#dc3c3d", "#f18a59", "#0aac23"]
    assert bar.text[0] == "5 (10,0 %)"
    assert fig.layout.showlegend is False


def test_battery_levels_chart_shows_unknown_when_present():
    levels = LEVELS[:3] + [{"level": "unknown", "count": 2}]
    assert len(charts.battery_levels_chart(levels).data[0].y) == 4


def test_empty_category_chart_has_message():
    fig = charts.status_chart([{"status": "available", "count": 0}])
    assert fig.data == ()
    assert "Aucune donnée" in fig.layout.annotations[0].text


def test_status_chart_colors():
    fig = charts.status_chart([{"status": "available", "count": 3}, {"status": "reserved", "count": 1},
                               {"status": "disabled", "count": 1}])
    assert list(fig.data[0].marker.color) == ["#257de0", "#f2a600", "#e24d8b"]


def test_histograms():
    buckets = [{"label": f"{i}-{i + 10} %", "min": i, "max": i + 10, "count": 1} for i in range(0, 100, 10)]
    battery = charts.battery_histogram(buckets)
    colors = list(battery.data[0].marker.color)
    assert colors[0] == colors[1] == "#dc3c3d"
    assert colors[2] == colors[3] == "#f18a59"
    assert colors[4] == "#0aac23"
    assert charts.range_histogram(buckets).data[0].marker.color == helpers.SERIES_COLOR
    assert charts.range_histogram([]).data == ()


def test_time_charts():
    history = helpers.history_frame([
        {"snapshot_ts": f"2026-12-04T09:{m:02d}:00Z", "avg_battery_pct": 50.0 + m, "critical_vehicles": 500 - m,
         "temperature_c": None if m == 0 else 6.1} for m in range(0, 30, 5)])
    avg = charts.avg_battery_chart(history)
    assert list(avg.layout.yaxis.range) == [0, 100]
    assert avg.data[0].mode == "lines+markers"
    assert charts.critical_count_chart(history).data[0].line.color == "#dc3c3d"
    assert len(charts.temperature_chart(history).data[0].x) == 5  # valeur manquante ignorée
    empty = charts.avg_battery_chart(helpers.history_frame([]))
    assert "Pas encore d'historique" in empty.layout.annotations[0].text


def test_long_history_uses_lines_only():
    points = [{"snapshot_ts": (NOW + timedelta(minutes=5 * i)).isoformat(), "avg_battery_pct": 50.0}
              for i in range(40)]
    assert charts.avg_battery_chart(helpers.history_frame(points)).data[0].mode == "lines"


def test_vehicle_history_chart():
    points = [{"snapshot_ts": "2026-12-04T09:00:00Z", "battery_pct": 19.0},
              {"snapshot_ts": "2026-12-04T09:05:00Z", "battery_pct": 18.0}]
    fig = charts.vehicle_history_chart(points)
    assert fig.layout.height == 240
    assert list(fig.data[0].y) == [19.0, 18.0]
    assert "indisponible" in charts.vehicle_history_chart([]).layout.annotations[0].text
