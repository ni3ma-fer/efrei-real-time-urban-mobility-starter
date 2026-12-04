"""Cas d'erreur des clients du starter kit (réseau, JSON invalide, flux absent)."""
import pytest
import requests

from starter.api import dott_api, weather_api


class BadJsonResponse:
    def raise_for_status(self):
        pass

    def json(self):
        raise ValueError("Expecting value")


class JsonResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def _raise(exc):
    def _inner(*args, **kwargs):
        raise exc
    return _inner


def test_dott_network_error(monkeypatch):
    monkeypatch.setattr(dott_api.requests, "get", _raise(requests.ConnectionError("DNS")))
    with pytest.raises(dott_api.GBFSError, match="Impossible de récupérer"):
        dott_api.discover_feeds()


def test_dott_invalid_json(monkeypatch):
    monkeypatch.setattr(dott_api.requests, "get", lambda *a, **k: BadJsonResponse())
    with pytest.raises(dott_api.GBFSError, match="JSON valide"):
        dott_api.discover_feeds()


def test_dott_non_object_json(monkeypatch):
    monkeypatch.setattr(dott_api.requests, "get", lambda *a, **k: JsonResponse([1, 2]))
    with pytest.raises(dott_api.GBFSError, match="inattendu"):
        dott_api.discover_feeds()


def test_dott_unknown_feed(monkeypatch):
    monkeypatch.setattr(dott_api, "discover_feeds", lambda: {"system_information": "https://x"})
    with pytest.raises(dott_api.GBFSError, match="introuvable"):
        dott_api.get_feed("free_bike_status")


def test_dott_flat_feed_structure_and_invalid_bikes(monkeypatch):
    payloads = {
        dott_api.GBFS_DISCOVERY_URL: {"data": {"feeds": [{"name": "free_bike_status", "url": "https://v"}]}},
        "https://v": {"data": {"bikes": "oops"}},
    }
    monkeypatch.setattr(dott_api, "_get_json", lambda url: payloads[url])
    with pytest.raises(dott_api.GBFSError, match="data.bikes"):
        dott_api.get_vehicles()


@pytest.mark.parametrize(
    ("func", "stations", "ok"),
    [
        (dott_api.get_station_information, [{"station_id": "s1"}], True),
        (dott_api.get_station_status, [{"station_id": "s1"}], True),
        (dott_api.get_station_information, "bad", False),
        (dott_api.get_station_status, None, False),
    ],
)
def test_station_feeds(monkeypatch, func, stations, ok):
    monkeypatch.setattr(dott_api, "get_feed", lambda name: {"data": {"stations": stations}})
    if ok:
        assert func() == stations
    else:
        with pytest.raises(dott_api.GBFSError):
            func()


def test_weather_network_error(monkeypatch):
    monkeypatch.setattr(weather_api.requests, "get", _raise(requests.Timeout("slow")))
    with pytest.raises(weather_api.WeatherAPIError, match="Impossible"):
        weather_api.get_current_weather()


def test_weather_invalid_json(monkeypatch):
    monkeypatch.setattr(weather_api.requests, "get", lambda *a, **k: BadJsonResponse())
    with pytest.raises(weather_api.WeatherAPIError, match="JSON valide"):
        weather_api.get_current_weather()
