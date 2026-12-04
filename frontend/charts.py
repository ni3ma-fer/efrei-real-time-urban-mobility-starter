"""Graphiques Plotly du dashboard (construits ici pour être testés hors Streamlit).

Choix de mise en forme : un graphique = une mesure sur un seul axe ; pas de légende
pour une série unique (le titre la nomme) ; libellés visibles sur les barres de
catégories, car l'orange et le jaune sont sous 3:1 de contraste sur fond blanc.
"""
from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go

from frontend.helpers import (
    LEVEL_COLORS,
    LEVEL_LABELS,
    LEVEL_ORDER,
    SERIES_COLOR,
    STATUS_COLORS,
    STATUS_LABELS,
    WEATHER_COLOR,
    fmt_number,
)

TEXT_PRIMARY = "#191919"
TEXT_SECONDARY = "#666666"
GRID = "#ececec"


def _layout(fig: go.Figure, title: str, height: int = 320, x_title: str = "", y_title: str = "") -> go.Figure:
    fig.update_layout(
        title={"text": title, "font": {"size": 15, "color": TEXT_PRIMARY}, "x": 0, "xanchor": "left"},
        template="plotly_white",
        height=height,
        margin={"l": 10, "r": 10, "t": 48, "b": 10},
        font={"color": TEXT_SECONDARY, "size": 12},
        showlegend=False,
        hoverlabel={"bgcolor": "white", "font_size": 12},
        barcornerradius=4,
        separators=", ",
    )
    fig.update_xaxes(title_text=x_title, gridcolor=GRID, zeroline=False)
    fig.update_yaxes(title_text=y_title, gridcolor=GRID, zeroline=False)
    return fig


def _empty(title: str, message: str = "Aucune donnée pour ces filtres") -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=message, showarrow=False, font={"size": 13, "color": TEXT_SECONDARY},
                       xref="paper", yref="paper", x=0.5, y=0.5)
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _layout(fig, title)


def _category_bar(labels: list[str], counts: list[int], colors: list[str], title: str) -> go.Figure:
    total = sum(counts)
    if total == 0:
        return _empty(title)
    texts = [f"{fmt_number(c)} ({fmt_number(100 * c / total, ' %', 1)})" for c in counts]
    fig = go.Figure(go.Bar(
        x=counts, y=labels, orientation="h", marker={"color": colors, "line": {"color": "white", "width": 2}},
        text=texts, textposition="outside", cliponaxis=False, textfont={"color": TEXT_PRIMARY},
        hovertemplate="%{y} : %{x} véhicules<extra></extra>",
    ))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(range=[0, max(counts) * 1.35])
    return _layout(fig, title, x_title="Véhicules")


def battery_levels_chart(levels: list[dict[str, Any]]) -> go.Figure:
    """Répartition critique / faible / correct / inconnue."""
    counts = {item["level"]: item["count"] for item in levels}
    order = [lvl for lvl in LEVEL_ORDER if lvl != "unknown" or counts.get("unknown")]
    return _category_bar([LEVEL_LABELS[lvl] for lvl in order], [counts.get(lvl, 0) for lvl in order],
                         [LEVEL_COLORS[lvl] for lvl in order], "Répartition des niveaux de batterie")


def status_chart(statuses: list[dict[str, Any]]) -> go.Figure:
    """Répartition disponible / réservé / désactivé."""
    keys = [item["status"] for item in statuses]
    return _category_bar([STATUS_LABELS.get(k, k) for k in keys], [item["count"] for item in statuses],
                         [STATUS_COLORS.get(k, SERIES_COLOR) for k in keys], "Répartition des statuts")


def _bucket_color(low: int) -> str:
    if low < 20:
        return LEVEL_COLORS["critical"]
    if low < 40:
        return LEVEL_COLORS["low"]
    return LEVEL_COLORS["ok"]


def _histogram(buckets: list[dict[str, Any]], title: str, x_title: str, colors: list[str] | str) -> go.Figure:
    if not buckets or sum(b["count"] for b in buckets) == 0:
        return _empty(title)
    fig = go.Figure(go.Bar(
        x=[b["label"] for b in buckets], y=[b["count"] for b in buckets],
        marker={"color": colors, "line": {"color": "white", "width": 2}},
        hovertemplate="%{x} : %{y} véhicules<extra></extra>",
    ))
    fig.update_layout(bargap=0.08)
    fig.update_xaxes(showgrid=False)
    return _layout(fig, title, x_title=x_title, y_title="Véhicules")


def battery_histogram(buckets: list[dict[str, Any]]) -> go.Figure:
    """Histogramme par tranche de 10 % ; chaque barre prend la couleur de son niveau."""
    return _histogram(buckets, "Distribution des charges de batterie", "Charge",
                      [_bucket_color(b["min"]) for b in buckets])


def range_histogram(buckets: list[dict[str, Any]]) -> go.Figure:
    return _histogram(buckets, "Distribution des autonomies", "Autonomie estimée", SERIES_COLOR)


def _time_line(df: pd.DataFrame, column: str, title: str, y_title: str, color: str,
               value_format: str, y_range: list[float] | None = None) -> go.Figure:
    if df.empty or column not in df or df[column].dropna().empty:
        return _empty(title, "Pas encore d'historique sur cette période")
    data = df.dropna(subset=[column])
    fig = go.Figure(go.Scatter(
        x=data["time"], y=data[column], mode="lines+markers" if len(data) < 30 else "lines",
        line={"color": color, "width": 2}, marker={"size": 8, "color": color, "line": {"color": "white", "width": 2}},
        hovertemplate=f"%{{x|%d/%m %H:%M}}<br>{y_title} : %{{y:{value_format}}}<extra></extra>",
    ))
    fig.update_layout(hovermode="x unified")
    fig.update_xaxes(tickformat="%H:%M<br>%d/%m")  # format français (la locale Plotly par défaut est anglaise)
    if y_range:
        fig.update_yaxes(range=y_range)
    return _layout(fig, title, y_title=y_title)


def avg_battery_chart(df: pd.DataFrame) -> go.Figure:
    return _time_line(df, "avg_battery_pct", "Évolution de la batterie moyenne", "Batterie moyenne (%)",
                      SERIES_COLOR, ".1f", [0, 100])


def critical_count_chart(df: pd.DataFrame) -> go.Figure:
    return _time_line(df, "critical_vehicles", "Évolution du nombre de véhicules critiques (< 20 %)",
                      "Véhicules critiques", LEVEL_COLORS["critical"], ",.0f")


def temperature_chart(df: pd.DataFrame) -> go.Figure:
    """Météo sur un graphique séparé : jamais de double axe avec la batterie."""
    return _time_line(df, "temperature_c", "Température à Paris (Open-Meteo)", "Température (°C)",
                      WEATHER_COLOR, ".1f")


def vehicle_history_chart(points: list[dict[str, Any]]) -> go.Figure:
    """Charge d'un véhicule sur ses derniers snapshots (fiche de détail)."""
    if not points:
        return _empty("Historique de charge", "Historique indisponible (Cassandra)")
    df = pd.DataFrame(points)
    df["time"] = pd.to_datetime(df["snapshot_ts"], utc=True).dt.tz_convert("Europe/Paris")
    fig = _time_line(df.sort_values("time"), "battery_pct", "Historique de charge", "Batterie (%)",
                     SERIES_COLOR, ".0f", [0, 100])
    fig.update_layout(height=240)
    return fig
