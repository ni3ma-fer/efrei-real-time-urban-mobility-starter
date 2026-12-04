"""Client HTTP du dashboard : pagination, erreurs affichables, 404 tolérés."""
from datetime import datetime, timezone

import pytest
import requests

from frontend.api_client import ApiError, MobilityApiClient


class FakeResponse:
    def __init__(self, status=200, payload=None, text="", bad_json=False):
        self.status_code = status
        self.payload = payload
        self.text = text
        self.bad_json = bad_json

    def json(self):
        if self.bad_json:
            raise ValueError("not json")
        return self.payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def client(*responses):
    session = FakeSession(responses)
    return MobilityApiClient("http://api:8000/", session=session), session


def test_base_url_from_environment(monkeypatch):
    monkeypatch.setenv("API_URL", "http://example:9000/")
    assert MobilityApiClient().base_url == "http://example:9000"


def test_vehicles_paginates_until_total():
    c, session = client(
        FakeResponse(payload={"total": 3, "items": [{"bike_id": "a"}, {"bike_id": "b"}]}),
        FakeResponse(payload={"total": 3, "items": [{"bike_id": "c"}]}),
    )
    items = c.vehicles({"battery_level": ["critical"]}, page_size=2)
    assert [i["bike_id"] for i in items] == ["a", "b", "c"]
    assert session.calls[1][1] == {"battery_level": ["critical"], "limit": 2, "offset": 2}


def test_vehicles_respects_max_items():
    c, session = client(FakeResponse(payload={"total": 100, "items": [{"bike_id": "a"}]}))
    assert len(c.vehicles({}, page_size=1, max_items=1)) == 1
    assert len(session.calls) == 1


def test_api_error_message_uses_detail():
    c, _ = client(FakeResponse(status=422, payload={"detail": "min_battery invalide"}))
    with pytest.raises(ApiError, match="422.*min_battery invalide"):
        c.kpis({})


def test_api_error_without_json_body():
    c, _ = client(FakeResponse(status=502, text="Bad Gateway", bad_json=True))
    with pytest.raises(ApiError, match="Bad Gateway"):
        c.status_stats({})


def test_network_error_is_wrapped():
    c, _ = client(requests.ConnectionError("refused"))
    with pytest.raises(ApiError, match="injoignable"):
        c.range_stats({})


def test_non_json_success_response():
    c, _ = client(FakeResponse(payload=None, bad_json=True))
    with pytest.raises(ApiError, match="non JSON"):
        c.vehicle_types()


def test_not_found_returns_none_where_allowed():
    c, _ = client(FakeResponse(status=404, payload={"detail": "absent"}),
                  FakeResponse(status=404, payload={"detail": "absent"}))
    assert c.vehicle("ghost") is None
    assert c.weather() is None


def test_health_accepts_503_body():
    c, _ = client(FakeResponse(status=503, payload={"status": "down"}))
    assert c.health()["status"] == "down"


def test_health_unreachable():
    c, _ = client(requests.Timeout("slow"))
    with pytest.raises(ApiError):
        c.health()


def test_simple_endpoints_and_parameters():
    start = datetime(2026, 12, 4, 8, tzinfo=timezone.utc)
    end = datetime(2026, 12, 4, 9, tzinfo=timezone.utc)
    c, session = client(
        FakeResponse(payload={"total_vehicles": 1}),
        FakeResponse(payload={"buckets": [], "levels": []}),
        FakeResponse(payload={"source": "postgres", "points": [{"snapshot_ts": "x"}]}),
        FakeResponse(payload={"total": 1, "items": [{"bike_id": "a"}]}),
        FakeResponse(payload=[{"id": 1}]),
    )
    assert c.kpis({"available": "true"}) == {"total_vehicles": 1}
    assert c.battery_stats({}) == {"buckets": [], "levels": []}
    assert c.fleet_history(start, end) == [{"snapshot_ts": "x"}]
    assert session.calls[2][1] == {"start": start.isoformat(), "end": end.isoformat()}
    assert c.critical_vehicles() == [{"bike_id": "a"}]
    assert c.ingestions(5) == [{"id": 1}]
    assert session.calls[4] == ("http://api:8000/api/ingestions", {"limit": 5})
