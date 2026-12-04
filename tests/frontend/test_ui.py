"""Fragments HTML du dashboard : contenu, couleurs, échappement."""
from frontend import ui
from frontend.helpers import LEVEL_COLORS

KPIS = {"total_vehicles": 5044, "available_vehicles": 5044, "disabled_vehicles": 0, "reserved_vehicles": 0,
        "critical_vehicles": 512, "low_battery_vehicles": 1241, "ok_battery_vehicles": 3291,
        "unknown_battery_vehicles": 0, "avg_battery_pct": 53.4, "avg_range_km": 39.1}

VEHICLE = {"bike_id": "d7e1", "battery_level": "critical", "battery_pct": 10.0, "range_km": 4.1,
           "vehicle_type_id": "dott_bicycle", "lat": 48.90889, "lon": 2.30219}


def test_css_is_a_style_block():
    assert ui.CSS.strip().startswith("<style>") and ui.CSS.strip().endswith("</style>")
    assert '[role="tab"]' in ui.CSS


def test_hero_shows_freshness_services_and_weather():
    html = ui.hero_html({"status": "ok", "postgres": "ok", "cassandra": "down"}, "late",
                        "04/12/2026 11:13", "il y a 20 min",
                        {"temperature_c": 6.1, "humidity_pct": 93, "precipitation_mm": 0, "wind_speed_kmh": 2.8})
    assert "Collecte en retard" in html and "il y a 20 min" in html
    assert f"background:{ui.SERVICE_COLORS['down']}'></span>Cassandra : down" in html
    assert "6,1 °C" in html


def test_hero_without_weather_and_unknown_service():
    html = ui.hero_html({}, "stale", "—", "jamais", None)
    assert "Données périmées" in html and "API : inconnu" in html
    assert "°C" not in html


def test_hero_escapes_api_values():
    assert "<script>" not in ui.hero_html({"status": "<script>"}, "fresh", "x", "y", None)


def test_fleet_kpis_are_the_seven_of_the_spec():
    kpis = ui.fleet_kpis(KPIS)
    assert [k.label for k in kpis] == ["Véhicules", "Disponibles", "Batterie moyenne", "Critiques < 20 %",
                                       "Désactivés", "Réservés", "Autonomie moyenne"]
    assert kpis[3].value == "512" and kpis[3].sub == "10,2 % de la flotte"
    assert kpis[3].accent == LEVEL_COLORS["critical"]
    assert ui.fleet_kpis({"total_vehicles": 0})[1].sub == ""


def test_kpi_grid_html_has_one_card_per_kpi_and_tooltip():
    html = ui.kpi_grid_html(ui.fleet_kpis(KPIS))
    assert html.count("class='um-kpi'") == 7
    assert "title='Batterie strictement inférieure à 20 %.'" in html
    assert "5 044" in html


def test_battery_health_bar_segments_and_shares():
    html = ui.battery_health_html(KPIS)
    assert html.count("um-swatch") == 3  # « inconnue » à 0 est masquée
    assert "width:10.15%" in html
    assert "65,2 %" in html


def test_battery_health_empty():
    assert "Aucun véhicule" in ui.battery_health_html({})


def test_brand_map_legend_and_empty_card():
    assert "Urban Mobility" in ui.brand_html()
    assert "5 044 véhicules" in ui.map_legend_html(5044)
    assert "&lt;b&gt;" in ui.empty_card_html("📍", "<b>")


def test_vehicle_card_gauge_and_facts():
    html = ui.vehicle_card_html(VEHICLE, "Disponible (estimé)", "04/12/2026 11:09")
    assert "Critique (&lt; 20 %)" in html
    assert f"width:10%;background:{LEVEL_COLORS['critical']}" in html
    assert "48.90889, 2.30219" in html and "4,1 km" in html


def test_vehicle_card_unknown_battery():
    html = ui.vehicle_card_html({**VEHICLE, "battery_level": "unknown", "battery_pct": None,
                                 "vehicle_type_id": None}, "disabled", "—")
    assert "width:0%" in html and "<dd>—</dd>" in html
