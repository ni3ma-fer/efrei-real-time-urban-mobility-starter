"""Étape EXTRACT : reprises, erreurs réseau, réponses invalides, sources optionnelles."""
from datetime import datetime, timezone

import pytest

from mobility.etl import extract
from mobility.etl.extract import ExtractionError, Extractor, with_retries
from starter.api import dott_api, weather_api

FIXED_NOW = datetime(2026, 12, 4, 9, 30, tzinfo=timezone.utc)


def make_extractor(retries=3):
    sleeps = []
    ex = Extractor(latitude=48.85, longitude=2.35, retries=retries, backoff_seconds=1.5,
                   sleep=sleeps.append, clock=lambda: FIXED_NOW)
    return ex, sleeps


class TestWithRetries:
    def test_succeeds_after_transient_failures(self):
        calls = {"n": 0}
        sleeps = []

        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise dott_api.GBFSError("timeout")
            return "ok"

        assert with_retries(flaky, retries=3, backoff_seconds=2, retry_on=(dott_api.GBFSError,),
                            sleep=sleeps.append) == "ok"
        assert sleeps == [2, 4]  # attente croissante

    def test_raises_last_error_when_exhausted(self):
        def always_fail():
            raise dott_api.GBFSError("down")

        with pytest.raises(dott_api.GBFSError, match="down"):
            with_retries(always_fail, retries=2, backoff_seconds=0, retry_on=(dott_api.GBFSError,),
                         sleep=lambda _: None)

    def test_does_not_retry_unexpected_errors(self):
        calls = {"n": 0}

        def boom():
            calls["n"] += 1
            raise KeyError("bug")

        with pytest.raises(KeyError):
            with_retries(boom, retries=3, backoff_seconds=0, retry_on=(dott_api.GBFSError,),
                         sleep=lambda _: None)
        assert calls["n"] == 1


def _feeds(monkeypatch, responses):
    """Programme dott_api.get_feed : valeur ou exception par nom de flux."""

    def fake_get_feed(name):
        value = responses[name]
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(extract.dott_api, "get_feed", fake_get_feed)


def test_extract_full_snapshot(monkeypatch):
    _feeds(monkeypatch, {
        "free_bike_status": {"last_updated": 1796375407, "data": {"bikes": [{"bike_id": "b1"}]}},
        "vehicle_types": {"data": {"vehicle_types": [{"vehicle_type_id": "dott_bicycle"}]}},
    })
    monkeypatch.setattr(extract.weather_api, "get_current_weather",
                        lambda lat, lon, timeout: {"current": {"temperature_2m": 5.0}})
    ex, _ = make_extractor()

    snap = ex.extract()

    assert snap.fetched_at == FIXED_NOW
    assert snap.vehicles == [{"bike_id": "b1"}]
    assert snap.feed_last_updated == 1796375407
    assert snap.vehicle_types == [{"vehicle_type_id": "dott_bicycle"}]
    assert snap.weather == {"temperature_2m": 5.0}


def test_vehicles_unavailable_raises_extraction_error(monkeypatch):
    _feeds(monkeypatch, {"free_bike_status": dott_api.GBFSError("HTTP 503")})
    ex, sleeps = make_extractor(retries=3)
    with pytest.raises(ExtractionError, match="indisponible"):
        ex.fetch_vehicles()
    assert sleeps == [1.5, 3.0]


@pytest.mark.parametrize("payload", [{"data": {"bikes": "oops"}}, {"data": []}, {}])
def test_invalid_vehicle_payload(monkeypatch, payload):
    _feeds(monkeypatch, {"free_bike_status": payload})
    ex, _ = make_extractor()
    with pytest.raises(ExtractionError, match="invalide"):
        ex.fetch_vehicles()


def test_last_updated_must_be_integer(monkeypatch):
    _feeds(monkeypatch, {"free_bike_status": {"last_updated": "hier", "data": {"bikes": []}}})
    ex, _ = make_extractor()
    assert ex.fetch_vehicles() == ([], None)


def test_vehicle_types_are_optional(monkeypatch):
    _feeds(monkeypatch, {"vehicle_types": dott_api.GBFSError("absent")})
    ex, _ = make_extractor(retries=1)
    assert ex.fetch_vehicle_types() == []


def test_vehicle_types_invalid_payload(monkeypatch):
    _feeds(monkeypatch, {"vehicle_types": {"data": {"vehicle_types": None}}})
    ex, _ = make_extractor()
    assert ex.fetch_vehicle_types() == []


def test_weather_is_optional(monkeypatch):
    def fail(*args, **kwargs):
        raise weather_api.WeatherAPIError("timeout")

    monkeypatch.setattr(extract.weather_api, "get_current_weather", fail)
    ex, sleeps = make_extractor(retries=2)
    assert ex.fetch_weather() is None
    assert sleeps == [1.5]
