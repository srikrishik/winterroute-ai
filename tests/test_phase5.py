"""Publication regressions with deterministic provider and DynamoDB doubles."""

from datetime import timedelta

import httpx
import pytest

from app.handlers import data_api, intelligence_api
from app.engines.risk import FIELDS
from app.engines.planning import baseline, meets_deadline, metrics, optimize, route_options
from app.models.planning import PlanningRequest
from app.repositories.phase2 import ACTIVE, PreparedData
from app.services.intelligence import Intelligence
from app.services.weather import get_forecasts, sampling_id
from scripts.publish_corridor import RefreshUnavailable, publish_snapshot
from test_phase2 import FakeTable, NOW, client, forecast
from test_phase3 import road, weather


def publication(points, records):
    return {
        "weather-index": {f"segment-{i}": {"id": sampling_id(point), "requested_coordinate": point}
                          for i, point in enumerate(points)},
        **{f"forecast#{key}": value for key, value in records.items()},
    }


def provider_body(request):
    params = request.url.params
    return [forecast() | {"longitude": float(lon), "latitude": float(lat)}
            for lon, lat in zip(params["longitude"].split(","), params["latitude"].split(","), strict=True)]


@pytest.mark.parametrize("failure", ["timeout", "http_503", "malformed", "null_measurements"])
def test_failed_refresh_does_not_activate_anything(tmp_path, failure):
    points = [(77.2, 28.6)]
    healthy, _ = client(tmp_path / "healthy", lambda req: httpx.Response(200, json=provider_body(req)))
    initial = publication(points, get_forecasts(healthy, points, days=1))
    store = PreparedData(FakeTable())
    version, _ = publish_snapshot(store, initial, lambda: {"ready": True}, live=True, now=NOW)
    before = store.table.items.copy()

    def unavailable(request):
        if failure == "timeout":
            raise httpx.ReadTimeout("simulated", request=request)
        if failure == "null_measurements":
            payload = provider_body(request)
            for field in FIELDS:
                payload[0]["hourly"][field] = [None] * 24
            return httpx.Response(200, json=payload)
        return httpx.Response(503) if failure == "http_503" else httpx.Response(200, json={"error": True})

    provider, _ = client(tmp_path / "empty", unavailable)
    failed = publication(points, get_forecasts(provider, points, days=1))
    key = f"forecast#{sampling_id(points[0])}"
    if failure == "null_measurements":
        assert "hourly" in failed[key]
    else:
        assert failed[key]["reason"] == "provider_unavailable"
    with pytest.raises(RefreshUnavailable, match="Existing publication unchanged"):
        publish_snapshot(store, failed, lambda: pytest.fail("History preparation should be skipped"), live=True, now=NOW)
    assert store.table.items == before
    assert store.version() == version and "hourly" in store.get(version, key)
    with pytest.raises(RefreshUnavailable, match="Usable weather is already published"):
        publish_snapshot(store, publication(points, {}), lambda: {}, live=False, now=NOW)
    assert store.version() == version


def test_partial_refresh_retains_only_usable_matching_cache(tmp_path):
    points = [(77.2 + i / 10000, 28.6) for i in range(53)]
    now = NOW + timedelta(hours=1)
    healthy, _ = client(tmp_path / "healthy", lambda req: httpx.Response(200, json=provider_body(req)))
    previous = publication(points[:-1], get_forecasts(healthy, points[:-1], days=1))
    keys = [f"forecast#{sampling_id(point)}" for point in points[-3:]]
    previous[keys[1]]["retrieved_at"] = (NOW - timedelta(hours=12)).isoformat()
    store = PreparedData(FakeTable())
    old, _ = publish_snapshot(store, previous, lambda: {"revision": 1}, live=True, now=NOW)

    def partially_available(request):
        payload = provider_body(request)
        return httpx.Response(200, json=payload) if len(payload) == 50 else httpx.Response(503)

    provider, _ = client(tmp_path / "partial", partially_available)
    provider.clock = lambda: now
    candidate = publication(points, get_forecasts(provider, points, days=1))
    version, _ = publish_snapshot(store, candidate, lambda: {"revision": 2}, live=True, now=now)
    assert store.version() == version != old
    assert store.get(version, "intelligence-history") == {"revision": 2}
    assert store.get(old, "intelligence-history") == {"revision": 1}
    cached = store.get(version, keys[0])
    assert (cached["source"], cached["freshness"], cached["hourly"]["data_type"]) == ("cache", "stale", "forecast")
    assert cached["retrieved_at"] == previous[keys[0]]["retrieved_at"]
    for key in keys[1:]:
        unavailable = store.get(version, key)
        assert unavailable["freshness"] == "unavailable" and "hourly" not in unavailable


@pytest.mark.parametrize("fail_at", ["prepare", "intelligence-history", "active"])
def test_history_or_database_failure_leaves_previous_publication_active(fail_at, monkeypatch):
    table = FakeTable()
    store = PreparedData(table)
    old, records = publish_snapshot(store, publication([(77.2, 28.6)], {}), lambda: {"ready": 1}, live=False, now=NOW)
    write = table.put_item

    def put(Item):
        assert store.version() == old
        assert store.get(store.version(), "intelligence-history") == {"ready": 1}
        key = Item["id"]
        if (fail_at == "active" and key == ACTIVE) or key.endswith(f"#{fail_at}"):
            raise OSError("simulated storage failure")
        write(Item)

    def history():
        if fail_at == "prepare":
            raise OSError("simulated missing NOAA inputs")
        return {"ready": 2}

    with monkeypatch.context() as patch:
        patch.setattr(table, "put_item", put)
        with pytest.raises(OSError):
            publish_snapshot(store, records, history, live=False, now=NOW)
        assert store.version() == old
    new, _ = publish_snapshot(store, records, history if fail_at != "prepare" else lambda: {"ready": 2}, live=False, now=NOW)
    assert store.version() == new != old
    assert store.get(new, "intelligence-history") == {"ready": 2}
    assert store.get(new, f"forecast#{sampling_id((77.2, 28.6))}")["reason"] == "forecast_not_prepared"


@pytest.mark.parametrize("resource", [intelligence_api.PROPOSALS, intelligence_api.DECISION, intelligence_api.LOCK])
def test_plan_mutations_reject_non_json_media_type(resource, monkeypatch):
    monkeypatch.setattr(intelligence_api, "is_local", lambda: True)
    monkeypatch.setattr(intelligence_api, "operations_table", lambda: pytest.fail("Storage must not be accessed"))
    event = {"resource": resource, "httpMethod": "POST", "headers": {"Content-Type": "text/plain"}, "body": "{}"}
    assert intelligence_api.data_response(event)["statusCode"] == 415
    assert intelligence_api.data_response({**event, "headers": {}})["statusCode"] == 415


def test_logistics_mutation_rejects_non_json_media_type(monkeypatch):
    monkeypatch.setattr(data_api, "is_local", lambda: True)
    monkeypatch.setattr(data_api, "operations_table", lambda: pytest.fail("Storage must not be accessed"))
    event = {"resource": "/data/logistics", "httpMethod": "PUT", "body": "{}",
             "queryStringParameters": {"planning_session": "verify"}, "headers": {"Content-Type": "text/plain"}}
    assert data_api.data_response(event)["statusCode"] == 415


def test_deadline_constrains_both_plans_and_keeps_soft_lateness():
    vehicles = [{"id": "vehicle", "available_after_min": 0, "capacity_kg": 1000}]
    soft = {"id": "soft", "weight_kg": 100, "priority": "high", "delivery_target_min": 10}
    shipments = [soft, soft | {"id": "due", "delivery_deadline_min": 19}]
    routes = [road("route", 1200)]
    request = PlanningRequest(planning_start=NOW, window_minutes=0)
    options = route_options(request, routes, vehicles, shipments, lambda _, __: weather(), set())
    for plan in (baseline(vehicles, shipments, options, routes, NOW), optimize(vehicles, shipments, options, NOW)):
        output = metrics(plan, vehicles, shipments, NOW)
        assert output["assigned"] == 1 and output["unassigned"] == ["due"]
        assert output["missed_targets"] == [{"id": "soft", "lateness_s": 600}]
        assert not output["missed_deadlines"]
    deadline = NOW + timedelta(minutes=19)
    assert meets_deadline({"arrival_utc": deadline.isoformat()}, shipments[1], NOW)
    assert not meets_deadline({"arrival_utc": (deadline + timedelta(microseconds=1)).isoformat()}, shipments[1], NOW)


def test_approval_flags_deadline_conflict_and_preserves_committed_trip():
    service = object.__new__(Intelligence)
    service.routes = [road("route", 1200)]
    service.now = NOW
    service.forecast_valid_until = (NOW + timedelta(hours=1)).isoformat()
    shipments = [{"id": "due", "delivery_deadline_min": 19}]
    service.scenario = lambda _: (lambda _, __: weather(), set(), {"shipments": shipments})
    trip = {"vehicle_id": "vehicle", "route_id": "route", "shipment_ids": ["due"], "departure_utc": NOW.isoformat()}
    request = PlanningRequest(planning_start=NOW)
    with pytest.raises(ValueError, match="mandatory shipment deadline"):
        service.approval_review(request, [trip], set())
    assert service.approval_review(request, [trip], {"due"}) == ["vehicle"]
