"""Modèles de réponse (contrat de l'API, visibles dans la documentation OpenAPI /docs)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

# Les exemples ci-dessous reprennent des valeurs réelles observées le 04/12/2026 ;
# Swagger UI les affiche comme réponses types.


class ErrorResponse(BaseModel):
    detail: str = Field(description="Message d'erreur lisible")


class HealthResponse(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "status": "ok", "version": "1.0.0", "postgres": "ok", "cassandra": "ok",
        "last_ingestion_at": "2026-12-04T09:41:56Z", "last_ingestion_status": "success"}]})

    status: str = Field(description="ok | degraded | down")
    version: str
    postgres: str = Field(description="ok | error")
    cassandra: str = Field(description="ok | error | disabled")
    last_ingestion_at: datetime | None = None
    last_ingestion_status: str | None = None


class Vehicle(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "bike_id": "00031fc9-2d09-455b-8ee1-c97ef3b8614b", "vehicle_type_id": "dott_bicycle",
        "lat": 48.820664, "lon": 2.451402, "battery_pct": 19.0, "range_km": 11.4,
        "is_disabled": False, "is_reserved": False, "is_available": True, "status": "available",
        "battery_level": "critical", "last_reported": "2026-12-04T09:24:10Z",
        "snapshot_ts": "2026-12-04T09:41:56Z"}]})

    bike_id: str
    vehicle_type_id: str
    lat: float
    lon: float
    battery_pct: float | None = Field(None, description="Charge en % (0-100)")
    range_km: float | None = Field(None, description="Autonomie estimée en km")
    is_disabled: bool
    is_reserved: bool
    is_available: bool = Field(description="Règle : ni désactivé, ni réservé")
    status: str = Field(description="available | reserved | disabled")
    battery_level: str = Field(description="critical (<20 %) | low (20-40 %) | ok (>=40 %) | unknown")
    last_reported: datetime | None = None
    snapshot_ts: datetime


class VehicleList(BaseModel):
    total: int = Field(description="Nombre de véhicules correspondant aux filtres")
    limit: int
    offset: int
    items: list[Vehicle]


class VehicleHistoryPoint(BaseModel):
    snapshot_ts: datetime
    battery_pct: float | None = None
    range_km: float | None = None
    lat: float | None = None
    lon: float | None = None
    status: str | None = None
    battery_level: str | None = None


class VehicleDetail(Vehicle):
    history: list[VehicleHistoryPoint] = Field(default_factory=list,
                                               description="Snapshots récents (Cassandra)")
    history_available: bool = Field(description="Faux si Cassandra est injoignable")


class FleetKpis(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "total_vehicles": 5030, "available_vehicles": 5030, "disabled_vehicles": 0, "reserved_vehicles": 0,
        "critical_vehicles": 496, "low_battery_vehicles": 1251, "ok_battery_vehicles": 3283,
        "unknown_battery_vehicles": 0, "avg_battery_pct": 53.6, "avg_range_km": 39.3,
        "availability_rate_pct": 100.0, "last_ingestion_at": "2026-12-04T09:41:56Z"}]})

    total_vehicles: int
    available_vehicles: int
    disabled_vehicles: int
    reserved_vehicles: int
    critical_vehicles: int = Field(description="Batterie < 20 %")
    low_battery_vehicles: int = Field(description="Batterie entre 20 et 40 %")
    ok_battery_vehicles: int = Field(description="Batterie >= 40 %")
    unknown_battery_vehicles: int
    avg_battery_pct: float | None
    avg_range_km: float | None
    availability_rate_pct: float | None
    last_ingestion_at: datetime | None = None


class Bucket(BaseModel):
    label: str
    min: int
    max: int
    count: int


class LevelCount(BaseModel):
    level: str
    count: int


class StatusCount(BaseModel):
    status: str
    count: int


class BatteryDistribution(BaseModel):
    buckets: list[Bucket]
    levels: list[LevelCount]


class RangeDistribution(BaseModel):
    buckets: list[Bucket]


class FleetHistoryPoint(BaseModel):
    snapshot_ts: datetime
    total_vehicles: int
    available_vehicles: int
    critical_vehicles: int
    disabled_vehicles: int | None = None
    reserved_vehicles: int | None = None
    avg_battery_pct: float | None = None
    avg_range_km: float | None = None
    temperature_c: float | None = None
    precipitation_mm: float | None = None


class FleetHistory(BaseModel):
    source: str = Field(description="postgres | cassandra")
    points: list[FleetHistoryPoint]


class Weather(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "observed_at": "2026-12-04T09:15:00Z", "temperature_c": 5.7, "humidity_pct": 94.0,
        "precipitation_mm": 0.0, "wind_speed_kmh": 4.3}]})

    observed_at: datetime
    temperature_c: float | None = None
    humidity_pct: float | None = None
    precipitation_mm: float | None = None
    wind_speed_kmh: float | None = None


class VehicleType(BaseModel):
    vehicle_type_id: str
    form_factor: str | None = None
    propulsion_type: str | None = None
    max_range_km: float | None = None


class IngestionRun(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "id": 2, "status": "success", "started_at": "2026-12-04T09:41:56Z",
        "finished_at": "2026-12-04T09:41:59Z", "snapshot_ts": "2026-12-04T09:41:56Z",
        "feed_last_updated": "2026-12-04T09:41:10Z", "vehicles_received": 5030, "vehicles_loaded": 5030,
        "rejected_missing_id": 0, "rejected_duplicates": 0, "rejected_coordinates": 0,
        "invalid_battery": 0, "invalid_range": 0, "cassandra_rows": 5030, "duration_seconds": 2.4,
        "error_message": None}]})

    id: int
    status: str
    started_at: datetime
    finished_at: datetime | None = None
    snapshot_ts: datetime | None = None
    feed_last_updated: datetime | None = None
    vehicles_received: int | None = None
    vehicles_loaded: int | None = None
    rejected_missing_id: int | None = None
    rejected_duplicates: int | None = None
    rejected_coordinates: int | None = None
    invalid_battery: int | None = None
    invalid_range: int | None = None
    cassandra_rows: int | None = None
    duration_seconds: float | None = None
    error_message: str | None = None
