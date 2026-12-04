"""Composants visuels du dashboard : feuille de style et fragments HTML.

Les fragments sont des fonctions pures (texte HTML) pour être testés sans Streamlit.
Toute valeur venant de l'API passe par ``html.escape``.
"""
from __future__ import annotations

from dataclasses import dataclass
from html import escape
from typing import Any

from frontend.helpers import LEVEL_COLORS, LEVEL_LABELS, fmt_number

INK = "#14213d"
MUTED = "#5b6475"
BRAND = "#257de0"
BRAND_DARK = "#123a7a"

FRESHNESS = {
    "fresh": ("#0aac23", "Données à jour"),
    "late": ("#f2a600", "Collecte en retard"),
    "stale": ("#dc3c3d", "Données périmées"),
}
SERVICE_COLORS = {"ok": "#0aac23", "degraded": "#f2a600", "down": "#dc3c3d"}

CSS = f"""
<style>
:root {{ --ink: {INK}; --muted: {MUTED}; --brand: {BRAND}; --card: #ffffff; --line: #e3e8f0; }}
.stApp {{ background: #f3f6fb; }}
.block-container {{ padding-top: 1.6rem; padding-bottom: 2rem; max-width: 1500px; }}
header[data-testid="stHeader"] {{ background: transparent; }}

/* Barre latérale */
section[data-testid="stSidebar"] {{ background: #ffffff; border-right: 1px solid var(--line); }}
section[data-testid="stSidebar"] h2 {{
  font-size: .78rem; letter-spacing: .08em; text-transform: uppercase; color: var(--muted);
  margin: 1.1rem 0 .3rem; padding-top: .8rem; border-top: 1px solid var(--line);
}}
.um-brand {{ display: flex; align-items: center; gap: .7rem; margin-bottom: .4rem; }}
.um-brand-logo {{
  width: 42px; height: 42px; border-radius: 12px; display: grid; place-items: center; font-size: 1.4rem;
  background: linear-gradient(135deg, {BRAND} 0%, {BRAND_DARK} 100%); box-shadow: 0 4px 12px rgba(37,125,224,.35);
}}
.um-brand b {{ display: block; color: var(--ink); font-size: 1rem; line-height: 1.1; }}
.um-brand span {{ color: var(--muted); font-size: .78rem; }}

/* Bandeau */
.um-hero {{
  background: linear-gradient(120deg, {BRAND_DARK} 0%, #1d5fb8 55%, {BRAND} 100%);
  color: #fff; border-radius: 18px; padding: 1.4rem 1.7rem; margin-bottom: 1.1rem;
  box-shadow: 0 10px 30px rgba(18,58,122,.25); position: relative; overflow: hidden;
}}
.um-hero::after {{
  content: "🚲"; position: absolute; right: 1.5rem; top: -.4rem; font-size: 7.5rem; opacity: .10;
}}
.um-title {{ color: #fff; font-size: 1.85rem; font-weight: 750; margin: 0; padding: 0; }}
.um-hero p {{ color: rgba(255,255,255,.82); margin: .25rem 0 .9rem; font-size: .95rem; }}
.um-chips {{ display: flex; flex-wrap: wrap; gap: .5rem; }}
.um-chip {{
  display: inline-flex; align-items: center; gap: .45rem; background: rgba(255,255,255,.14);
  border: 1px solid rgba(255,255,255,.22); border-radius: 999px; padding: .32rem .8rem;
  font-size: .84rem; color: #fff; backdrop-filter: blur(4px);
}}
.um-dot {{ width: 9px; height: 9px; border-radius: 50%; display: inline-block; box-shadow: 0 0 0 2px rgba(255,255,255,.85); }}

/* Cartes KPI */
.um-kpis {{ display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: .8rem; margin-bottom: 1rem; }}
@media (max-width: 1200px) {{ .um-kpis {{ grid-template-columns: repeat(4, minmax(0, 1fr)); }} }}
@media (max-width: 700px) {{ .um-kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
.um-kpi {{
  background: var(--card); border-radius: 14px; padding: .8rem .85rem; min-width: 0; border: 1px solid var(--line);
  border-top: 4px solid var(--accent); box-shadow: 0 2px 8px rgba(20,33,61,.05);
}}
.um-kpi-head {{ display: flex; align-items: center; gap: .5rem; color: var(--muted); font-size: .78rem; font-weight: 600;
  line-height: 1.15; min-height: 2.3em; }}
.um-kpi-icon {{ flex: none; }}
.um-kpi-icon {{
  width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; font-size: .95rem;
  background: var(--accent-soft);
}}
.um-kpi-value {{ color: var(--ink); font-size: clamp(1.15rem, 1.55vw, 1.75rem); white-space: nowrap; font-weight: 750; margin-top: .45rem; line-height: 1.1; }}
.um-kpi-sub {{ color: var(--muted); font-size: .78rem; margin-top: .2rem; min-height: 1.1em; }}

/* Santé batterie */
.um-panel {{
  background: var(--card); border-radius: 14px; border: 1px solid var(--line); padding: 1rem 1.2rem;
  box-shadow: 0 2px 8px rgba(20,33,61,.05); margin-bottom: 1rem;
}}
.um-panel-title {{ color: var(--ink); font-weight: 700; font-size: .98rem; margin-bottom: .7rem; }}
.um-bar {{ display: flex; gap: 2px; height: 16px; border-radius: 8px; overflow: hidden; background: #eef1f6; }}
.um-bar > div {{ height: 100%; }}
.um-bar-legend {{ display: flex; flex-wrap: wrap; gap: 1.4rem; margin-top: .65rem; font-size: .85rem; color: var(--ink); }}
.um-swatch {{ width: 11px; height: 11px; border-radius: 3px; display: inline-block; margin-right: .4rem; vertical-align: -1px; }}
.um-bar-legend small {{ color: var(--muted); margin-left: .3rem; }}

/* Onglets (Streamlit ≥ 1.50 : react-aria, role="tablist" / role="tab") */
.stTabs [role="tablist"] {{
  gap: .35rem; background: #e7ecf4; padding: .3rem; border-radius: 12px; width: fit-content;
  border: none; box-shadow: none; margin-bottom: .6rem;
}}
.stTabs [role="tab"] {{
  border-radius: 9px; padding: .45rem 1.05rem; color: var(--muted); font-weight: 600; border: none;
}}
.stTabs [role="tab"]::after, .stTabs [role="tab"]::before {{ display: none; }}
.stTabs [role="tab"][aria-selected="true"] {{
  background: #fff; color: var(--ink); box-shadow: 0 1px 4px rgba(20,33,61,.14);
}}
.stTabs [role="tab"] p {{ font-size: .92rem; }}

/* Conteneurs à bordure = cartes */
div[class*="st-key-card"] {{
  background: var(--card); border-radius: 14px !important; border: 1px solid var(--line) !important;
  box-shadow: 0 2px 8px rgba(20,33,61,.05); padding: .4rem .5rem;
}}

/* Fiche véhicule */
.um-vehicle-head {{ display: flex; align-items: center; justify-content: space-between; gap: .5rem; }}
.um-badge {{
  display: inline-flex; align-items: center; gap: .35rem; padding: .2rem .65rem; border-radius: 999px;
  font-size: .78rem; font-weight: 700; color: var(--ink); background: var(--soft); border: 1px solid var(--accent);
}}
.um-id {{ font-family: ui-monospace, monospace; font-size: .78rem; color: var(--muted); word-break: break-all; }}
.um-gauge {{ margin: .9rem 0 .4rem; }}
.um-gauge-value {{ font-size: 2.2rem; font-weight: 800; color: var(--ink); line-height: 1; }}
.um-gauge-track {{ height: 12px; border-radius: 6px; background: #eef1f6; margin-top: .5rem; overflow: hidden; }}
.um-gauge-fill {{ height: 100%; border-radius: 6px; }}
.um-facts {{ display: grid; grid-template-columns: auto 1fr; gap: .35rem .9rem; font-size: .86rem; margin-top: .8rem; }}
.um-facts dt {{ color: var(--muted); }}
.um-facts dd {{ color: var(--ink); margin: 0; font-weight: 600; }}
.um-empty {{ text-align: center; color: var(--muted); padding: 2.2rem .8rem; font-size: .9rem; }}
.um-empty div {{ font-size: 2.4rem; margin-bottom: .5rem; }}

/* Légende carte */
.um-legend {{ display: flex; flex-wrap: wrap; align-items: center; gap: 1rem; font-size: .85rem; color: var(--ink); margin: .1rem 0 .5rem; }}
.um-legend-dot {{ width: 12px; height: 12px; border-radius: 50%; display: inline-block; margin-right: .35rem; vertical-align: -1px; }}
.um-legend small {{ color: var(--muted); }}

.um-footer {{ color: var(--muted); font-size: .78rem; text-align: right; margin-top: 1rem; }}
</style>
"""


def _soft(hex_color: str, alpha: float = 0.13) -> str:
    """Teinte claire d'une couleur (fond d'icône, de badge)."""
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r},{g},{b},{alpha})"


def brand_html() -> str:
    return ("<div class='um-brand'><div class='um-brand-logo'>🚲</div>"
            "<div><b>Urban Mobility</b><span>Intelligence temps réel</span></div></div>")


def hero_html(health: dict[str, Any], freshness: str, last_label: str, age_label: str,
              weather: dict[str, Any] | None) -> str:
    color, label = FRESHNESS[freshness]
    chips = [f"<span class='um-chip'><span class='um-dot' style='background:{color}'></span>"
             f"{label} · {escape(last_label)} ({escape(age_label)})</span>"]
    for name, key in (("API", "status"), ("PostgreSQL", "postgres"), ("Cassandra", "cassandra")):
        state = str(health.get(key, "inconnu"))
        dot = SERVICE_COLORS.get(state, "#8a8a8a")
        chips.append(f"<span class='um-chip'><span class='um-dot' style='background:{dot}'></span>"
                     f"{name} : {escape(state)}</span>")
    if weather:
        chips.append(
            "<span class='um-chip'>🌡️ " + fmt_number(weather.get("temperature_c"), " °C", 1)
            + " · 💧 " + fmt_number(weather.get("humidity_pct"), " %")
            + " · 🌧️ " + fmt_number(weather.get("precipitation_mm"), " mm", 1)
            + " · 💨 " + fmt_number(weather.get("wind_speed_kmh"), " km/h", 1) + "</span>")
    return ("<div class='um-hero'><div class='um-title'>Flotte Dott · Paris</div>"
            "<p>Vélos électriques en libre-service : état de charge, disponibilité et historique, "
            "mis à jour toutes les 5 minutes.</p>"
            f"<div class='um-chips'>{''.join(chips)}</div></div>")


@dataclass(frozen=True)
class Kpi:
    label: str
    value: str
    icon: str
    accent: str
    sub: str = ""
    help: str = ""


def _share(part: float | None, total: float | None) -> str:
    if not total or part is None:
        return ""
    return fmt_number(100 * part / total, " % de la flotte", 1)


def fleet_kpis(k: dict[str, Any]) -> list[Kpi]:
    """Les 7 KPI du cahier des charges, avec une ligne de contexte chacun."""
    total = k.get("total_vehicles")
    return [
        Kpi("Véhicules", fmt_number(total), "🚲", BRAND, "dans le dernier snapshot"),
        Kpi("Disponibles", fmt_number(k.get("available_vehicles")), "✅", "#0aac23",
            _share(k.get("available_vehicles"), total), "Estimation : ni désactivés, ni réservés."),
        Kpi("Batterie moyenne", fmt_number(k.get("avg_battery_pct"), " %", 1), "🔋", "#6a4ce2",
            "batteries connues"),
        Kpi("Critiques < 20 %", fmt_number(k.get("critical_vehicles")), "🪫", LEVEL_COLORS["critical"],
            _share(k.get("critical_vehicles"), total), "Batterie strictement inférieure à 20 %."),
        Kpi("Désactivés", fmt_number(k.get("disabled_vehicles")), "⛔", "#e24d8b",
            _share(k.get("disabled_vehicles"), total)),
        Kpi("Réservés", fmt_number(k.get("reserved_vehicles")), "🔒", "#f2a600",
            _share(k.get("reserved_vehicles"), total)),
        Kpi("Autonomie moyenne", fmt_number(k.get("avg_range_km"), " km", 1), "🛣️", "#0f8b8d",
            "autonomies connues"),
    ]


def kpi_grid_html(kpis: list[Kpi]) -> str:
    cards = []
    for kpi in kpis:
        title = f" title='{escape(kpi.help, quote=True)}'" if kpi.help else ""
        cards.append(
            f"<div class='um-kpi' style='--accent:{kpi.accent};--accent-soft:{_soft(kpi.accent)}'{title}>"
            f"<div class='um-kpi-head'><span class='um-kpi-icon'>{kpi.icon}</span>{escape(kpi.label)}</div>"
            f"<div class='um-kpi-value'>{escape(kpi.value)}</div>"
            f"<div class='um-kpi-sub'>{escape(kpi.sub)}</div></div>")
    return f"<div class='um-kpis'>{''.join(cards)}</div>"


def battery_health_html(k: dict[str, Any]) -> str:
    """Barre segmentée critique / faible / correct / inconnue, avec effectifs et parts."""
    counts = {"critical": k.get("critical_vehicles") or 0, "low": k.get("low_battery_vehicles") or 0,
              "ok": k.get("ok_battery_vehicles") or 0, "unknown": k.get("unknown_battery_vehicles") or 0}
    total = sum(counts.values())
    title = "<div class='um-panel-title'>Santé des batteries de la flotte</div>"
    if total == 0:
        return f"<div class='um-panel'>{title}<div class='um-kpi-sub'>Aucun véhicule pour ces filtres.</div></div>"
    shown = [lvl for lvl in ("critical", "low", "ok", "unknown") if counts[lvl]]
    segments = "".join(
        f"<div style='width:{100 * counts[lvl] / total:.2f}%;background:{LEVEL_COLORS[lvl]}' "
        f"title='{LEVEL_LABELS[lvl]}'></div>" for lvl in shown)
    legend = "".join(
        f"<span><span class='um-swatch' style='background:{LEVEL_COLORS[lvl]}'></span>{LEVEL_LABELS[lvl]} "
        f"<b>{fmt_number(counts[lvl])}</b><small>{fmt_number(100 * counts[lvl] / total, ' %', 1)}</small></span>"
        for lvl in shown)
    return (f"<div class='um-panel'>{title}<div class='um-bar'>{segments}</div>"
            f"<div class='um-bar-legend'>{legend}</div></div>")


def map_legend_html(count: int) -> str:
    dots = "".join(
        f"<span><span class='um-legend-dot' style='background:{LEVEL_COLORS[lvl]}'></span>{LEVEL_LABELS[lvl]}</span>"
        for lvl in ("critical", "low", "ok"))
    return (f"<div class='um-legend'><b>{fmt_number(count)} véhicules</b>{dots}"
            "<small>critiques : point plus gros cerclé de noir · clic = fiche</small></div>")


def empty_card_html(icon: str, text: str) -> str:
    return f"<div class='um-empty'><div>{icon}</div>{escape(text)}</div>"


def vehicle_card_html(vehicle: dict[str, Any], status_label: str, last_label: str) -> str:
    level = vehicle.get("battery_level", "unknown")
    color = LEVEL_COLORS.get(level, LEVEL_COLORS["unknown"])
    pct = vehicle.get("battery_pct")
    width = max(0.0, min(100.0, float(pct))) if pct is not None else 0.0
    facts = [
        ("Autonomie", fmt_number(vehicle.get("range_km"), " km", 1)),
        ("Statut", status_label),
        ("Type", str(vehicle.get("vehicle_type_id") or "—")),
        ("Position", f"{vehicle['lat']:.5f}, {vehicle['lon']:.5f}"),
        ("Remontée", last_label),
    ]
    rows = "".join(f"<dt>{escape(name)}</dt><dd>{escape(value)}</dd>" for name, value in facts)
    return (
        "<div class='um-vehicle-head'>"
        f"<span class='um-badge' style='--soft:{_soft(color, .16)};--accent:{color}'>"
        f"<span class='um-legend-dot' style='background:{color};margin:0'></span>"
        f"{escape(LEVEL_LABELS.get(level, level))}</span></div>"
        f"<div class='um-id'>{escape(str(vehicle.get('bike_id')))}</div>"
        f"<div class='um-gauge'><div class='um-gauge-value'>{fmt_number(pct, ' %')}</div>"
        f"<div class='um-gauge-track'><div class='um-gauge-fill' style='width:{width:.0f}%;background:{color}'>"
        "</div></div></div>"
        f"<dl class='um-facts'>{rows}</dl>")
