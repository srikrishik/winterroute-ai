"""Small synthetic fixtures for deterministic provider and storage checks."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
import csv
import json
from pathlib import Path
import random

import httpx
import pytest
from pydantic import ValidationError

from app.handlers import data_api
from app.models.corridor import Corridor
from app.repositories.phase2 import PART_SIZE, MissingData, PreparedData
from app.services.corridor_data import with_freshness
from app.services.provider import ProviderClient, ProviderError, retry_delay
from app.services.routing import parse_routes
from app.services.segmentation import segment_route
from app.services.weather import UNITS, get_forecasts, parse_forecast
from scripts.prepare_history import WEATHER_FIELDS, parse_report, prepare, weather_meaning

NOW = datetime(2026, 12, 18, 7, tzinfo=UTC)
ORIGIN = (77.2, 28.6)
DESTINATION = (77.2, 28.9)


def road():
    return {
        "code": "Ok",
        "waypoints": [{"location": p, "distance": 0, "name": ""} for p in (ORIGIN, DESTINATION)],
        "routes": [{
            "distance": 30000, "duration": 910,
            "geometry": {"type": "LineString", "coordinates": [ORIGIN, (77.2, 28.85), DESTINATION]},
            "legs": [{"annotation": {"distance": [25000.1, 5000], "duration": [750, 150]}}],
        }],
    }


def forecast(hours=24):
    return {
        "longitude": ORIGIN[0], "latitude": ORIGIN[1], "utc_offset_seconds": 0,
        "hourly_units": {"time": "iso8601", **UNITS}, "current_units": {"time": "iso8601", **UNITS},
        "hourly": {"time": [(NOW.replace(hour=0) + timedelta(hours=i)).isoformat() for i in range(hours)],
                   **{name: [0] * hours for name in UNITS}},
        "current": {"time": NOW.isoformat(), **dict.fromkeys(UNITS, 0)},
    }


def client(tmp_path, callback):
    tick = [0.0]

    def sleep(seconds):
        tick[0] += seconds

    http = httpx.Client(transport=httpx.MockTransport(callback))
    provider = ProviderClient(http, tmp_path, clock=lambda: NOW + timedelta(seconds=tick[0]),
                              monotonic=lambda: tick[0], sleep=sleep)
    return provider, tick


def test_route_segmentation_and_stable_ids():
    payload = road()
    parsed = parse_routes(payload, ORIGIN, DESTINATION)
    assert not parsed["alternative_available"]
    alt = deepcopy(payload["routes"][0])
    alt["geometry"]["coordinates"][1] = (77.3, 28.85)
    payload["routes"].append(alt)
    parsed = parse_routes(payload, ORIGIN, DESTINATION)
    assert parsed["alternative_available"]
    route = parsed["routes"][0]
    segments = segment_route(route, 11000)["segments"]
    assert [s["distance_m"] for s in segments] == [11000, 11000, 8000]
    assert sum(s["duration_s"] for s in segments) == pytest.approx(910, abs=1e-6)
    assert all(a["end"] == b["start"] for a, b in zip(segments, segments[1:]))
    assert route["raw_edge_durations_s"] == [750, 150]
    assert segments == segment_route(route, 11000)["segments"]
    assert len({segment["id"] for segment in segments}) == 3


@pytest.mark.parametrize("case", ["no_route", "coordinate", "edge_count", "negative", "bad_total"])
def test_osrm_invalid(case):
    payload = road()
    route = payload["routes"][0]
    if case == "no_route":
        payload["code"] = "NoRoute"
    if case == "coordinate":
        route["geometry"]["coordinates"][0] = [28.6, 77.2]
    if case == "edge_count":
        route["legs"][0]["annotation"]["distance"].pop()
    if case == "negative":
        route["legs"][0]["annotation"]["duration"][0] = -1
    if case == "bad_total":
        route["distance"] = 300000
    with pytest.raises(ProviderError):
        parse_routes(payload, ORIGIN, DESTINATION)


def test_forecast_units_missing_values_and_coordinate_identity():
    raw = forecast()
    raw["longitude"] += 0.01
    raw["hourly"]["visibility"][0] = None
    [parsed] = parse_forecast(raw, [ORIGIN], 24)
    assert parsed["requested_coordinate"] == ORIGIN
    assert parsed["grid_coordinate"] != ORIGIN
    assert parsed["hourly"]["visibility"][:2] == [None, 0]
    assert parsed["hourly_missing_counts"]["visibility"] == 1
    assert parsed["current"]["data_type"] == "modelled_current"


@pytest.mark.parametrize("case", ["unit", "length", "offset", "missing_location", "bad_time"])
def test_invalid_forecasts(case):
    payload = forecast()
    if case == "unit":
        payload["hourly_units"]["visibility"] = "km"
    if case == "length":
        payload["hourly"]["visibility"].pop()
    if case == "offset":
        payload["utc_offset_seconds"] = 3600
    if case == "bad_time":
        payload["hourly"]["time"][4] = payload["hourly"]["time"][3]
    points = [ORIGIN, DESTINATION] if case == "missing_location" else [ORIGIN]
    with pytest.raises(ProviderError):
        parse_forecast(payload, points, 24)


def test_batched_requests_deduplicate_points(tmp_path):
    requests = []

    def callback(request):
        requests.append(request)
        return httpx.Response(200, json=[forecast(), forecast() | {"latitude": DESTINATION[1]}])

    provider, _ = client(tmp_path, callback)
    values = get_forecasts(provider, [ORIGIN, DESTINATION, ORIGIN], days=1)
    assert len(values) == 2 and len(requests) == 1
    assert requests[0].url.params["latitude"] == "28.60000,28.90000"
    assert all(record["source"] == "live" for record in values.values())


def test_retry_after_cache_stale_and_unavailable(tmp_path):
    responses = [httpx.Response(429, headers={"Retry-After": "3"}), httpx.Response(200, json={"ok": True})]
    requests = []

    def callback(request):
        requests.append(request)
        return responses.pop(0) if responses else httpx.Response(503)

    provider, tick = client(tmp_path, callback)
    url = "https://example.test"
    args = (url, {"b": 3, "a": 1}, dict)
    assert provider.fetch(*args, ttl=10, stale_limit=60)["source"] == "live"
    assert tick[0] == 3
    assert provider.fetch(url, {"a": 1, "b": 3}, dict, ttl=10, stale_limit=60)["source"] == "cache"
    assert len(requests) == 2
    tick[0] = 20
    assert provider.fetch(*args, ttl=10, stale_limit=60)["freshness"] == "stale"
    assert len(requests) == 4
    tick[0] = 90
    with pytest.raises(ProviderError):
        provider.fetch(*args, ttl=10, stale_limit=60)
    assert retry_delay("Fri, 18 Dec 2026 07:00:05 GMT", NOW) == 5


def test_offline_timeout_and_cooldown(tmp_path):
    calls = []

    def callback(request):
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ReadTimeout("simulated timeout")
        return httpx.Response(429, headers={"Retry-After": "120"})

    provider, _ = client(tmp_path, callback)
    args = ("https://example.test", {}, dict)
    with pytest.raises(ProviderError):
        provider.fetch(*args, ttl=10, stale_limit=60)
    with pytest.raises(ProviderError):
        provider.fetch(*args, ttl=10, stale_limit=60)
    with pytest.raises(ProviderError):
        provider.fetch(*args, ttl=10, stale_limit=60, offline=True)
    assert len(calls) == 2


def test_expired_forecast_exposes_missing_state():
    item = {
        "retrieved_at": (NOW - timedelta(hours=7)).isoformat(), "ttl_s": 1800, "stale_limit_s": 21600,
        "hourly": {"time": [(NOW + timedelta(hours=1)).isoformat()]}, "current": {"visibility": 0},
    }
    result = with_freshness(item, now=NOW)
    assert result["freshness"] == "unavailable"
    assert "hourly" not in result and "current" not in result


def test_logistics_validation():
    raw = json.loads(Path("data/samples/delhi-ambala.json").read_text())
    logistics = Corridor.model_validate(raw).logistics()
    assert logistics["data_type"] == "simulated"
    assert logistics["total_capacity_kg"] == 4000
    assert logistics["total_demand_kg"] == 3450
    raw["vehicles"][1]["id"] = raw["vehicles"][0]["id"]
    with pytest.raises(ValidationError):
        Corridor.model_validate(raw)


def test_history_quality_and_normalized_weather():
    row = {"visibility": "0.6", "visibility_Source_Code": "223", "visibility_Measurement_Code": "P",
           "visibility_Quality_Code": "1", "wind_speed": "1.5", "wind_gust": "",
           "pres_wx_MW1": "FG:45", "pres_wx_MW1_Quality_Code": "4", "pres_wx_MW1_Source_Code": "223"}
    values, weather = parse_report(row)
    assert values["visibility"]["value"] == 600 and values["visibility"]["status"] == "accepted"
    assert values["wind_speed"]["value"] == 5.4
    assert weather[0]["status"] == "calculated" and weather[0]["class"] == "fog_at_station"
    assert weather_meaning("pres_wx_MW1", "FG:40", "") == "fog_at_distance"
    assert weather_meaning("pres_wx_MW1", "28", "") == "fog_preceding_hour"
    assert weather_meaning("pres_wx_AW1", "FG:30", "") == "fog_at_station"
    assert weather_meaning("pres_wx_AW1", "20", "") == "fog_preceding_hour"
    assert weather_meaning("pres_wx_AU1", "FG:2", "4") == "fog_at_distance"
    assert weather_meaning("pres_wx_AU1", "HZ:7", "") == "other_obstruction"
    for code in ("0", "2", "3", "5"):
        row["visibility_Quality_Code"] = code
        assert parse_report(row)[0]["visibility"]["status"] == "rejected"
    row.update(visibility_Source_Code="313", visibility_Quality_Code="5", visibility_Measurement_Code="N")
    assert parse_report(row)[0]["visibility"]["status"] == "accepted"


def test_reproducible_hourly_dedup(tmp_path):
    root, output = tmp_path / "raw", tmp_path / "out"
    (root / "2021").mkdir(parents=True)
    (root / "ghcnh-station-list.csv").write_text("GHCN_ID,LATITUDE,LONGITUDE,NAME\nS,28,77,Test\n")
    sample = {"STATION": "S", "LATITUDE": "28", "LONGITUDE": "77", "DATE": "2021-12-01T00:00:00",
              "visibility": "0", "visibility_Measurement_Code": "P", "visibility_Quality_Code": "1",
              "visibility_Source_Code": "223", "wind_speed": "", "wind_gust": "",
              **dict.fromkeys(WEATHER_FIELDS, "")}
    with (root / "2021/GHCNh_S_2021.psv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(sample), delimiter="|")
        writer.writeheader()
        writer.writerows([sample, sample, sample | {"DATE": "2021-12-01T00:30:00", "visibility": "2"}])
    report = prepare(root, output, ["S"])
    station = report["stations"][0]
    assert station["accepted_visibility_records"] == 3 and station["skipped"]["duplicate_report"] == 1
    assert station["coverage"]["observed_hours"] == 1
    assert station["coverage"]["expected_hours"] == 10824
    assert station["coverage"]["low_visibility_hours"] == 1
    before = (output / "S.hourly.ndjson.gz").read_bytes()
    assert report == prepare(root, output, ["S"])
    assert before == (output / "S.hourly.ndjson.gz").read_bytes()


class FakeTable:
    def __init__(self):
        self.items = {}

    def put_item(self, Item):
        assert len(Item.get("payload", "")) <= PART_SIZE
        self.items[Item["id"]] = Item

    def get_item(self, Key, ConsistentRead):
        assert ConsistentRead
        item = self.items.get(Key["id"])
        return {"Item": item} if item is not None else {}


def test_versioned_storage_shards_and_api(monkeypatch):
    from app.handlers.api import handler

    table = FakeTable()
    store = PreparedData(table)
    monkeypatch.setattr(data_api, "operations_table", lambda: table)
    with pytest.raises(MissingData):
        store.version()
    payload = {"content": random.Random(0).randbytes(250000).hex()}
    version = store.publish({"routes": payload, "logistics": {"vehicles": [], "shipments": []}})
    assert table.items[store.key(version, "routes")]["parts"] > 1
    assert store.get(version, "routes") == payload
    event = {"resource": "/data/logistics", "httpMethod": "GET"}
    assert handler(event, None)["statusCode"] == 200
    invalid = {**event, "queryStringParameters": {"planning_start": "2026-12-17T00:00"}}
    assert handler(invalid, None)["statusCode"] == 400
    good = {**event, "queryStringParameters": {"planning_start": "2026-12-17T08:00:00+05:30"}}
    assert json.loads(handler(good, None)["body"])["data"]["planning_start"].startswith("2026-12-17T02:30")
    assert handler({**event, "httpMethod": "PUT"}, None)["statusCode"] == 404
