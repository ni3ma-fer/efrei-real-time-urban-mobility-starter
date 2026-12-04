"""Étape TRANSFORM : nettoyage et normalisation des données sources."""
from datetime import datetime, timezone

from mobility.etl import transform
from tests.factories import EPOCH_OLDER, EPOCH_RECENT, SNAPSHOT_TS, make_raw_vehicle


def _by_id(df):
    return {row["bike_id"]: row for row in df.to_dict("records")}


def test_transform_nominal(raw_vehicles):
    df, report = transform.transform_vehicles(raw_vehicles, SNAPSHOT_TS)
    rows = _by_id(df)

    assert list(df.columns) == transform.VEHICLE_COLUMNS
    assert report.received == report.loaded == 6
    assert rows["crit-1"]["battery_pct"] == 10.0
    assert rows["crit-1"]["battery_level"] == "critical"
    assert rows["low-1"]["battery_level"] == "low"
    assert rows["ok-1"]["battery_level"] == "ok"
    assert rows["ok-2"]["range_km"] == 100.0
    assert rows["crit-2"]["status"] == "reserved" and rows["crit-2"]["is_available"] is False
    assert rows["low-2"]["status"] == "disabled"
    assert rows["ok-1"]["is_available"] is True
    assert rows["ok-1"]["last_reported"].to_pydatetime() == datetime.fromtimestamp(EPOCH_RECENT, timezone.utc)


def test_transform_empty_input():
    df, report = transform.transform_vehicles([], SNAPSHOT_TS)
    assert df.empty
    assert list(df.columns) == transform.VEHICLE_COLUMNS
    assert report.received == 0


def test_missing_ids_are_rejected():
    raw = [make_raw_vehicle("a"), make_raw_vehicle(None), make_raw_vehicle("  ")]
    df, report = transform.transform_vehicles(raw, SNAPSHOT_TS)
    assert report.missing_id == 2
    assert list(df["bike_id"]) == ["a"]


def test_duplicates_keep_most_recent_report():
    raw = [
        make_raw_vehicle("dup", current_fuel_percent=0.30, last_reported=EPOCH_OLDER),
        make_raw_vehicle("dup", current_fuel_percent=0.90, last_reported=EPOCH_RECENT),
    ]
    df, report = transform.transform_vehicles(raw, SNAPSHOT_TS)
    assert report.duplicates == 1
    assert df.iloc[0]["battery_pct"] == 90.0


def test_invalid_coordinates_are_rejected():
    raw = [
        make_raw_vehicle("ok"),
        make_raw_vehicle("lyon", lat=45.76, lon=4.83),
        make_raw_vehicle("nolat", lat=None),
        make_raw_vehicle("text", lat="abc"),
    ]
    df, report = transform.transform_vehicles(raw, SNAPSHOT_TS)
    assert report.invalid_coordinates == 3
    assert list(df["bike_id"]) == ["ok"]


def test_invalid_battery_and_range_become_null_but_row_is_kept():
    raw = [
        make_raw_vehicle("bad-battery", current_fuel_percent=3.5e3),
        make_raw_vehicle("bad-range", current_range_meters=-10),
        make_raw_vehicle("missing", current_fuel_percent=None, current_range_meters=None),
    ]
    df, report = transform.transform_vehicles(raw, SNAPSHOT_TS)
    rows = _by_id(df)
    assert report.loaded == 3
    assert report.invalid_battery == 1  # une valeur absente n'est pas « invalide »
    assert report.invalid_range == 1
    assert rows["bad-battery"]["battery_pct"] is None
    assert rows["bad-battery"]["battery_level"] == "unknown"
    assert rows["bad-range"]["range_km"] is None


def test_last_reported_validation():
    future = int(datetime(2030, 1, 1, tzinfo=timezone.utc).timestamp())
    raw = [
        make_raw_vehicle("future", last_reported=future),
        make_raw_vehicle("text", last_reported="hier"),
        make_raw_vehicle("zero", last_reported=0),
        make_raw_vehicle("bool", last_reported=True),
        make_raw_vehicle("huge", last_reported=1e20),
    ]
    df, report = transform.transform_vehicles(raw, SNAPSHOT_TS)
    assert report.invalid_last_reported == 5
    assert all(value is None for value in df["last_reported"])


def test_boolean_parsing_and_missing_columns():
    raw = [
        {"bike_id": "s1", "lat": 48.85, "lon": 2.35, "is_disabled": "true", "is_reserved": 0},
        {"bike_id": "s2", "lat": 48.85, "lon": 2.35, "is_disabled": 1, "is_reserved": "no"},
        {"bike_id": "s3", "lat": 48.85, "lon": 2.35},
    ]
    df, _ = transform.transform_vehicles(raw, SNAPSHOT_TS)
    rows = _by_id(df)
    assert rows["s1"]["is_disabled"] is True
    assert rows["s2"]["is_disabled"] is True and rows["s2"]["is_reserved"] is False
    assert rows["s3"]["status"] == "available"
    assert rows["s3"]["vehicle_type_id"] == "unknown"


def test_transform_vehicle_types():
    raw = [
        {"vehicle_type_id": "dott_bicycle", "form_factor": "bicycle", "propulsion_type": "electric_assist",
         "max_range_meters": 100000},
        {"form_factor": "scooter"},  # sans identifiant : ignoré
    ]
    assert transform.transform_vehicle_types(raw) == [
        {"vehicle_type_id": "dott_bicycle", "form_factor": "bicycle", "propulsion_type": "electric_assist",
         "max_range_km": 100.0}
    ]


def test_transform_weather_converts_paris_time_to_utc():
    current = {"time": "2026-12-04T10:15", "temperature_2m": 5.7, "relative_humidity_2m": 94,
               "precipitation": 0.0, "wind_speed_10m": 4.3}
    result = transform.transform_weather(current, SNAPSHOT_TS)
    assert result["observed_at"] == datetime(2026, 12, 4, 9, 15, tzinfo=timezone.utc)
    assert result["temperature_c"] == 5.7
    assert result["humidity_pct"] == 94.0


def test_transform_weather_out_of_bounds_and_bad_time():
    current = {"time": "pas une date", "temperature_2m": 99, "relative_humidity_2m": 120,
               "precipitation": "x", "wind_speed_10m": True}
    result = transform.transform_weather(current, SNAPSHOT_TS)
    assert result["observed_at"] == SNAPSHOT_TS
    assert result["temperature_c"] is None
    assert result["humidity_pct"] is None
    assert result["precipitation_mm"] is None
    assert result["wind_speed_kmh"] is None


def test_transform_weather_absent():
    assert transform.transform_weather(None, SNAPSHOT_TS) is None
    assert transform.transform_weather({}, SNAPSHOT_TS) is None
