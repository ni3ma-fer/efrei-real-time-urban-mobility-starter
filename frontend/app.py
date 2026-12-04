"""Tableau de bord métier — Real-Time Urban Mobility Intelligence.

Lancement : ``streamlit run frontend/app.py`` (variable ``API_URL`` vers l'API FastAPI).
Toutes les données viennent de l'API ; ce fichier ne contient que la mise en page.
La logique testable est dans api_client.py, helpers.py et charts.py.
"""
from __future__ import annotations

import sys
from datetime import datetime, time, timezone
from pathlib import Path

import folium
import streamlit as st
from streamlit_folium import st_folium

# Permet `streamlit run frontend/app.py` depuis la racine du dépôt.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from frontend import charts, ui  # noqa: E402
from frontend.api_client import ApiError, MobilityApiClient  # noqa: E402
from frontend.helpers import (  # noqa: E402
    PARIS_CENTER,
    PARIS_TZ,
    PERIODS,
    DashboardFilters,
    filters_to_params,
    fmt_number,
    format_age,
    format_paris,
    freshness_state,
    history_frame,
    marker_style,
    nearest_vehicle,
    period_bounds,
    table_frame,
    vehicles_frame,
    vehicles_geojson,
)

st.set_page_config(page_title="Urban Mobility — Flotte Dott Paris", page_icon="🚲", layout="wide")
st.markdown(ui.CSS, unsafe_allow_html=True)

CACHE_TTL = 30  # secondes ; l'ETL collecte toutes les 5 min
REFRESH_OPTIONS = {"Désactivée": None, "Toutes les minutes": 60, "Toutes les 5 minutes": 300}


@st.cache_resource
def get_client() -> MobilityApiClient:
    return MobilityApiClient()


# Appels API mis en cache : les paramètres sont convertis en tuple pour être hashables.
def _params(items: tuple) -> dict:
    return {k: list(v) if isinstance(v, tuple) else v for k, v in items}


def _key(params: dict) -> tuple:
    return tuple(sorted((k, tuple(v) if isinstance(v, list) else v) for k, v in params.items()))


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_health() -> dict:
    return get_client().health()


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_kpis(key: tuple) -> dict:
    return get_client().kpis(_params(key))


@st.cache_data(ttl=CACHE_TTL, show_spinner="Chargement des véhicules…")
def load_vehicles(key: tuple) -> list[dict]:
    return get_client().vehicles(_params(key))


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_stats(key: tuple) -> tuple[dict, dict, list]:
    client, params = get_client(), _params(key)
    return client.battery_stats(params), client.range_stats(params), client.status_stats(params)


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_history(start: datetime, end: datetime) -> list[dict]:
    return get_client().fleet_history(start, end)


@st.cache_data(ttl=300, show_spinner=False)
def load_vehicle_types() -> list[dict]:
    return get_client().vehicle_types()


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_weather() -> dict | None:
    return get_client().weather()


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_ingestions() -> list[dict]:
    return get_client().ingestions(20)


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_vehicle(bike_id: str) -> dict | None:
    return get_client().vehicle(bike_id, history_limit=96)


# --------------------------------------------------------------------- barre latérale
def sidebar() -> tuple[DashboardFilters, tuple[datetime, datetime], int | None]:
    st.sidebar.markdown(ui.brand_html(), unsafe_allow_html=True)
    st.sidebar.header("Filtres")
    critical_only = st.sidebar.toggle(
        "Uniquement batterie < 20 %", help="Cas d'usage terrain : véhicules critiques à recharger en priorité.")
    battery = st.sidebar.slider("Batterie (%)", 0, 100, (0, 100), step=5, disabled=critical_only)
    range_km = st.sidebar.slider("Autonomie (km)", 0, 100, (0, 100), step=5,
                                 help="La borne haute à 100 inclut les autonomies supérieures.")
    availability = st.sidebar.radio(
        "Disponibilité", ["all", "available", "unavailable"], horizontal=True,
        format_func={"all": "Tous", "available": "Disponibles", "unavailable": "Indisponibles"}.get,
        help="Disponible = ni désactivé, ni réservé (estimation à partir des indicateurs GBFS).")
    try:
        types = [t["vehicle_type_id"] for t in load_vehicle_types()]
    except ApiError:
        types = []
    vehicle_types = st.sidebar.multiselect("Type de véhicule", types, placeholder="Tous les types")

    st.sidebar.header("Période (historique)")
    period = st.sidebar.selectbox("Période", [*PERIODS, "Personnalisée"], index=2, label_visibility="collapsed")
    now = datetime.now(timezone.utc)
    custom = None
    if period == "Personnalisée":
        today = now.astimezone(PARIS_TZ).date()
        dates = st.sidebar.date_input("Du … au", (today, today), max_value=today, format="DD/MM/YYYY")
        if isinstance(dates, tuple) and len(dates) == 2:
            custom = (datetime.combine(dates[0], time.min, PARIS_TZ), datetime.combine(dates[1], time.max, PARIS_TZ))
    bounds = period_bounds(period, now, custom)

    st.sidebar.header("Actualisation")
    refresh_label = st.sidebar.selectbox("Automatique", list(REFRESH_OPTIONS), index=1)
    if st.sidebar.button("Actualiser maintenant", icon="🔄", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    filters = DashboardFilters(battery_range=(float(battery[0]), float(battery[1])),
                               range_km=(float(range_km[0]), float(range_km[1])), range_km_max=100.0,
                               availability=availability, vehicle_types=tuple(vehicle_types),
                               critical_only=critical_only)
    return filters, bounds, REFRESH_OPTIONS[refresh_label]


# -------------------------------------------------------------------------- en-tête
def header() -> None:
    now = datetime.now(timezone.utc)
    try:
        health = load_health()
    except ApiError as exc:
        st.error(f"Impossible de joindre l'API : {exc}")
        st.stop()
    last = health.get("last_ingestion_at")
    state = freshness_state(last, now)
    try:
        weather = load_weather()
    except ApiError:
        weather = None
    st.markdown(ui.hero_html(health, state, format_paris(last), format_age(last, now), weather),
                unsafe_allow_html=True)
    if state != "fresh":
        st.warning("Les données ne sont plus à jour : vérifier le pipeline ETL (onglet « Qualité des données »).",
                   icon="⚠️")


def kpi_row(params: dict) -> None:
    k = load_kpis(_key(params))
    st.markdown(ui.kpi_grid_html(ui.fleet_kpis(k)) + ui.battery_health_html(k), unsafe_allow_html=True)


# --------------------------------------------------------------------------- onglets
def map_tab(params: dict) -> None:
    df = vehicles_frame(load_vehicles(_key(params)))
    map_col, detail_col = st.columns([3, 1.3])
    with map_col, st.container(border=True, key="card-map"):
        st.markdown(ui.map_legend_html(len(df)), unsafe_allow_html=True)
        # Tuiles OpenStreetMap standard : sans clé d'API (CARTO en exige une désormais).
        fmap = folium.Map(location=PARIS_CENTER, zoom_start=12, prefer_canvas=True, tiles="OpenStreetMap")
        if not df.empty:
            folium.GeoJson(
                vehicles_geojson(df),
                name="Véhicules",
                marker=folium.CircleMarker(radius=4, fill=True),
                style_function=lambda feature: marker_style(feature["properties"]["battery_level"]),
                tooltip=folium.GeoJsonTooltip(fields=["batterie", "niveau"], aliases=["Batterie", "Niveau"]),
                popup=folium.GeoJsonPopup(fields=["bike_id", "batterie", "autonomie", "statut"],
                                          aliases=["Véhicule", "Batterie", "Autonomie", "Statut"]),
            ).add_to(fmap)
        result = st_folium(fmap, height=560, use_container_width=True, key="vehicle_map",
                           returned_objects=["last_object_clicked"])
    clicked = (result or {}).get("last_object_clicked")
    if clicked:
        selected = nearest_vehicle(df, clicked.get("lat"), clicked.get("lng"))
        if selected:
            st.session_state["selected_bike"] = selected
    with detail_col, st.container(border=True, key="card-vehicle"):
        vehicle_card(st.session_state.get("selected_bike"))


def vehicle_card(bike_id: str | None) -> None:
    st.markdown("**Fiche véhicule**")
    if not bike_id:
        st.markdown(ui.empty_card_html("📍", "Cliquer sur un point de la carte pour afficher la fiche du véhicule."),
                    unsafe_allow_html=True)
        return
    vehicle = load_vehicle(bike_id)
    if vehicle is None:
        st.warning("Ce véhicule n'apparaît plus dans le dernier snapshot (loué ou retiré du flux).")
        return
    status = "Disponible (estimé)" if vehicle["is_available"] else vehicle["status"]
    st.markdown(ui.vehicle_card_html(vehicle, status, format_paris(vehicle["last_reported"])),
                unsafe_allow_html=True)
    if vehicle.get("history_available"):
        st.plotly_chart(charts.vehicle_history_chart(vehicle["history"]), width="stretch")
    else:
        st.caption("Historique indisponible (Cassandra injoignable).")


def _chart(column, figure, key: str) -> None:
    with column, st.container(border=True, key=f"card-chart-{key}"):
        st.plotly_chart(figure, width="stretch")


def analysis_tab(params: dict, bounds: tuple[datetime, datetime]) -> None:
    battery, ranges, statuses = load_stats(_key(params))
    c1, c2 = st.columns(2)
    _chart(c1, charts.battery_levels_chart(battery["levels"]), "levels")
    _chart(c2, charts.status_chart(statuses), "status")
    c3, c4 = st.columns(2)
    _chart(c3, charts.battery_histogram(battery["buckets"]), "battery")
    _chart(c4, charts.range_histogram(ranges["buckets"]), "range")

    st.markdown(f"#### Évolution · {format_paris(bounds[0])} → {format_paris(bounds[1])}")
    st.caption("Historique de toute la flotte (un point par collecte ETL) : les filtres véhicules ne s'y appliquent pas.")
    history = history_frame(load_history(*bounds))
    c5, c6 = st.columns(2)
    _chart(c5, charts.avg_battery_chart(history), "avg")
    _chart(c6, charts.critical_count_chart(history), "critical")
    _chart(st.container(), charts.temperature_chart(history), "weather")


def critical_tab(params: dict) -> None:
    critical_params = {**params, "battery_level": ["critical"]}
    df = vehicles_frame(load_vehicles(_key(critical_params)))
    st.markdown(f"**{fmt_number(len(df))} véhicules** avec une batterie inférieure à 20 % "
                "(autres filtres appliqués), du plus déchargé au moins déchargé.")
    table = table_frame(df)
    with st.container(border=True, key="card-critical-table"):
        st.dataframe(
            table, hide_index=True, width="stretch", height=480,
            column_config={"Batterie (%)": st.column_config.ProgressColumn(
                "Batterie (%)", min_value=0, max_value=100, format="%d %%")},
        )
    st.download_button("Exporter en CSV", table.to_csv(index=False, sep=";").encode("utf-8-sig"),
                       file_name="vehicules_critiques.csv", mime="text/csv", icon="⬇️")


def quality_tab() -> None:
    st.caption("Journal des exécutions du pipeline ETL : statut, durée et lignes rejetées par les contrôles de qualité.")
    runs = load_ingestions()
    if not runs:
        st.info("Aucune exécution enregistrée.")
        return
    rows = [{
        "Début (Paris)": format_paris(r["started_at"], "%d/%m %H:%M:%S"),
        "Statut": r["status"],
        "Reçus": r.get("vehicles_received"),
        "Chargés": r.get("vehicles_loaded"),
        "Doublons": r.get("rejected_duplicates"),
        "Coordonnées invalides": r.get("rejected_coordinates"),
        "Batterie invalide": r.get("invalid_battery"),
        "Lignes Cassandra": r.get("cassandra_rows"),
        "Durée (s)": r.get("duration_seconds"),
        "Erreur": r.get("error_message") or "",
    } for r in runs]
    with st.container(border=True, key="card-runs"):
        st.dataframe(rows, hide_index=True, width="stretch")


# --------------------------------------------------------------------------- page
def main() -> None:
    filters, bounds, refresh_seconds = sidebar()
    params = filters_to_params(filters)

    @st.fragment(run_every=refresh_seconds)
    def content() -> None:
        header()
        try:
            kpi_row(params)
            tab_map, tab_analysis, tab_critical, tab_quality = st.tabs(
                ["🗺️ Carte", "📊 Analyses", "🔋 Véhicules critiques", "🧪 Qualité des données"])
            with tab_map:
                map_tab(params)
            with tab_analysis:
                analysis_tab(params, bounds)
            with tab_critical:
                critical_tab(params)
            with tab_quality:
                quality_tab()
        except ApiError as exc:
            st.error(str(exc))
        st.markdown(f"<div class='um-footer'>Page générée à {datetime.now(PARIS_TZ):%H:%M:%S} · "
                    f"source : API {get_client().base_url}</div>", unsafe_allow_html=True)

    content()


main()
