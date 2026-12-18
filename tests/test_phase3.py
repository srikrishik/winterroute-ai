from copy import deepcopy
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path

import pytest

from app.engines.eta import adjusted_duration, evaluate_route
from app.engines.historical import nearby_history, station_hour_bins, statistics, support
from app.engines.planning import baseline, candidate_departures, compare_options, differences, metrics, optimize, route_options
from app.engines.risk import RiskRules, assess
from app.engines.scenarios import hypothetical, historical_weather, live_weather
from app.models.corridor import Corridor
from app.models.planning import PlanningRequest

START = datetime(2026, 12, 18, 5, 45, tzinfo=UTC)
RULES = RiskRules()


def weather(visibility=1000, **kwargs):
    return {"visibility": visibility, "weather_code": 0, "precipitation": 0,
            "wind_speed_10m": 0, "wind_gusts_10m": 0, **kwargs}


def road(identifier, *durations):
    return {"route_id": identifier, "distance_m": 10000 * len(durations), "duration_s": sum(durations),
            "segments": [{"id": f"{identifier}-{i}", "duration_s": duration, "weather_id": f"w{i}",
                          "distance_m": 10000, "weather_coordinate": (77.2, 28.5),
                          "geometry": {"type": "LineString", "coordinates": [[77.2, 28.5], [77.2, 28.6]]}}
                         for i, duration in enumerate(durations)]}


@pytest.mark.parametrize("value,risk,reduction", [
    (49.9, "Severe", .5), (50, "Severe", .35), (50.1, "Severe", .35),
    (199.9, "Severe", .35), (200, "High", .2), (200.1, "High", .2),
    (499.9, "High", .2), (500, "Moderate", .1), (500.1, "Moderate", .1),
    (999.9, "Moderate", .1), (1000, "Low", 0), (1000.1, "Low", 0),
    (None, "Unknown", None), (-1, "Unknown", None), (float("nan"), "Unknown", None),
])
def test_risk_boundaries(value, risk, reduction):
    result = assess(weather(value), RULES)
    assert result["risk"] == risk and result["reduction"] == reduction


def test_strongest_hazard_and_missing_visibility():
    result = assess(weather(None, weather_code=45, precipitation=20, wind_gusts_10m=90), RULES)
    assert result["risk"] == "High" and result["reduction"] == .2
    assert result["incomplete_data"] and result["review"]
    assert assess(weather(3000, freshness="stale"), RULES)["review"]


@pytest.mark.parametrize("factor,expected", [(0, 180), (.25, 240), (.5, 360)])
def test_exact_eta_math(factor, expected):
    assert adjusted_duration(180, factor) == expected


@pytest.mark.parametrize("factor", [-.1, 1, float("inf"), float("nan")])
def test_invalid_reduction(factor):
    with pytest.raises(ValueError):
        adjusted_duration(180, factor)


def test_cross_hour_then_propagate():
    air = lambda segment, hour: weather(400 if hour.hour == 5 else 2000)
    result = evaluate_route(road("p", 1800, 600), START, air, RULES, detail=True)
    first = result["segments"][0]
    assert first["exit_utc"] == "2026-12-18T06:18:00+00:00"
    assert [i["elapsed_s"] for i in first["intervals"]] == [900, 1080]
    assert result["segments"][1]["entry_utc"] == first["exit_utc"]
    assert result["arrival_utc"] == "2026-12-18T06:28:00+00:00"
    assert result["weather_delay_s"] == 180


def test_unknown_eta_and_expired_horizon():
    raw = {"hourly": {"time": ["2026-12-18T05:00:00+00:00"], **{k: [v] for k, v in weather().items()}},
           "retrieved_at": "2026-12-18T05:00:00+00:00", "ttl_s": 1800, "stale_limit_s": 21600}
    expired = live_weather({"w0": raw}, START)
    result = evaluate_route(road("p", 1800), START, expired, RULES, detail=True)
    assert result["arrival_utc"] is None and result["eta_status"] == "incomplete"
    assert result["exposure"]["unknown_untraversed_baseline_s"] == 1800
    unresolved = evaluate_route(road("p", 1800, 600), START, expired, RULES, detail=True)
    assert unresolved["segments"][1]["assessment"] == "Unknown"
    assert unresolved["segments"][1]["entry_utc"] is None
    valid = live_weather({"w0": raw}, START.replace(minute=0))
    ends = evaluate_route(road("p", 1800), START, valid, RULES, detail=True)
    assert ends["travel_s"] is None and ends["exposure"]["unknown_untraversed_baseline_s"] == 900


def test_historical_minimum_and_separate_denominator():
    def report(when, visibility, weather_status=None):
        return {"time": when.isoformat(), "source_uri": "source",
                "measurements": {"visibility": {"status": "accepted", "value": visibility}},
                "present_weather": [] if weather_status is None else [
                    {"class": "fog_at_station", "field": "MW1", "code": "45", "status": weather_status, "source": "223"}
                ]}

    bins = station_hour_bins([report(START, 1600), report(START + timedelta(minutes=4), 50, "calculated"),
                             report(START + timedelta(hours=1), 650, "accepted")])
    values = statistics(bins.values(), 451)
    assert values["observed_hours"] == 2 and values["below_1000_frequency"] == 1
    assert values["below_200_frequency"] == .5
    assert values["fog_frequency"] == 1 and values["interpretable_weather_hours"] == 1
    assert values["support"] == "Low" and support(369, 451) == "High"
    assert support(0, 451) == "Unknown"
    assert nearby_history([77, 28], [], 3)["support"] == "Unknown"


def test_comparison_example_and_waiting():
    request = PlanningRequest(planning_start=START, window_minutes=0, allow_review=True)
    routes = [road("p", 3600, 10022.2 - 3600), road("a", 11430.9)]
    lookup = lambda segment, hour: weather(100 if segment["id"] == "p-0" else 2000)
    vehicles = [{"id": "V", "capacity_kg": 1, "available_after_min": 0}]
    result = route_options(request, routes, vehicles, [], lookup, set())
    primary, alt = result["V"]
    assert primary["travel_s"] / 60 == pytest.approx(199.34436, abs=.001)
    assert (primary["travel_s"] - alt["travel_s"]) / 60 == pytest.approx(8.82936, abs=.001)
    assert compare_options(result["V"], [], START)[0]["route_id"] == "a"
    assert len(candidate_departures(START, 0, 360, 30)) == 13
    assert candidate_departures(START, 15, 360, 30)[0] == START + timedelta(minutes=15)
    assert candidate_departures(START, 15, 5, 30) == []
    later = route_options(request.model_copy(update={"window_minutes": 30}), routes, [{**vehicles[0],
                             "available_after_min": 15}], [], lookup, set())["V"][0]
    assert later["waiting_s"] == 900 and later["elapsed_s"] == later["travel_s"] + 900


def test_fleet_solver_capacity_partial_baseline_and_status():
    corridor = Corridor.model_validate_json(Path("data/samples/delhi-ambala.json").read_text())
    data = corridor.logistics()
    vehicles, shipments = data["vehicles"], data["shipments"]
    routes = [road("p", 10022.2), road("a", 11430.9)]
    req = PlanningRequest(planning_start=START)
    opts = route_options(req, routes, vehicles, shipments, lambda _, __: weather(5000), set())
    conventional = baseline(vehicles, shipments, opts, routes, START)
    result = optimize(vehicles, shipments, opts, START)
    assert result["status"] == "OPTIMAL"
    assert result["objective_values"]["priority_weighted_unassigned"] == 0
    used = []
    for t in result["trips"]:
        vehicle = next(v for v in vehicles if v["id"] == t["vehicle_id"])
        assert t["load_kg"] <= vehicle["capacity_kg"]
        assert datetime.fromisoformat(t["departure_utc"]) >= START + timedelta(minutes=vehicle["available_after_min"])
        used += t["shipment_ids"]
    assert len(used) == len(set(used)) == len(shipments)
    summary, ref = metrics(result, vehicles, shipments, START), metrics(conventional, vehicles, shipments, START)
    assert summary["utilization"] == .8625
    comparison = differences(ref, summary)
    assert comparison["compute_s"]["absolute"] is not None
    assert differences(summary, summary)["lateness_s"]["percent"] is None
    partial = optimize(vehicles[:1], shipments, opts, START)
    assert partial["status"] == "OPTIMAL" and partial["objective_values"]["priority_weighted_unassigned"] > 0
    assert optimize(vehicles, shipments, opts, START, budget_s=0)["status"] == "UNKNOWN"
    locked = result["trips"][0]
    replan = optimize(vehicles, shipments, opts, START, locked=[locked])
    assert next(t for t in replan["trips"] if t["vehicle_id"] == locked["vehicle_id"]) == locked


def test_hypothetical_does_not_mutate_data():
    request = PlanningRequest(planning_start=START, mode="hypothetical", scenario="insufficient_capacity")
    routes = [road("p", 600)]
    data = {"vehicles": [{"id": "v", "capacity_kg": 500}], "shipments": []}
    original = deepcopy(data)
    _, _, hypothetical_data = hypothetical(request, routes, data)
    assert hypothetical_data["vehicles"][0]["capacity_kg"] == 250
    assert data == original
    lookup, blocked, _ = hypothetical(request.model_copy(update={"scenario": "primary_route_disruption"}), routes, data)
    assert blocked == {"p"} and lookup(routes[0]["segments"][0], START)["data_type"] == "hypothetical"


def test_noaa_reference_snapshot_if_present():
    path = Path("data/processed/phase3-history.json")
    if not path.is_file():
        pytest.skip("Run scripts/prepare_intelligence.py to enable the real NOAA snapshot check")
    bundle = json.loads(path.read_text())
    stations = {s["id"]: s for s in bundle["stations"]}
    igi = stations["INI0000VIDP"]
    assert igi["overall"]["observed_hours"] == 10744
    for h, percent, n in [(0, 42.0, 450), (2, 54.1, 449), (3, 55.2, 451), (6, 21.1, 451),
                          (9, 7.1, 450), (13, 3.3, 448)]:
        row = igi["utc_hours"][str(h)]
        assert round(row["below_1000_frequency"] * 100, 1) == percent
        assert row["observed_hours"] == n and row["expected_hours"] == 451
    assert [round(stations[s]["utc_hours"]["3"]["below_200_frequency"] * 100, 1) for s in
            ("INI0000VIDP", "INI0000VIDD", "INMU0020368", "INM00042137")] == [13.3, 6.9, 19.2, 21.4]
    assert sum(row["observed_hours"] for row in igi["months"].values()) == 10744
    assert sum(row["observed_hours"] for row in igi["winters"].values()) == 10744
    karnal = stations["INM00042137"]
    assert karnal["overall"]["support"] == "Low" and karnal["utc_hours"]["3"]["support"] == "High"
    assert karnal["utc_hours"]["6"]["support"] == "Unknown"
    assert bundle["replay_observations"]["INM00042137"].get("6", {}).get("visibility") is None
    look = historical_weather(bundle)
    at = datetime(2022, 12, 24, 3, tzinfo=UTC)
    assert look({"weather_coordinate": karnal["coordinate"]}, at)["visibility"] == 50
    assert look({"weather_coordinate": (0, 0)}, at)["data_type"] == "unavailable"


def test_intelligence_rejects_state_changes_outside_sam(monkeypatch):
    from app.handlers import intelligence_api

    monkeypatch.setattr(intelligence_api, "is_local", lambda: False)
    status = intelligence_api.data_response({"resource": intelligence_api.PROPOSALS, "httpMethod": "POST"})
    assert status["statusCode"] == 403


def test_lock_timeout_recovers_only_matching_write(monkeypatch):
    from types import SimpleNamespace

    from botocore.exceptions import ReadTimeoutError

    from app.repositories.plans import PlanStore

    def lost_response(**kwargs):
        raise ReadTimeoutError(endpoint_url="http://dynamodb:8000")

    fake = SimpleNamespace(
        meta=SimpleNamespace(client=SimpleNamespace(exceptions=SimpleNamespace(
            ConditionalCheckFailedException=type("ConditionalFailure", (Exception,), {})
        ))),
        update_item=lost_response,
    )
    store = PlanStore(fake)
    initial = {"revision": 1, "proposal_id": "p", "locked_shipment_ids": [],
               "approved": {"result": {"optimized": {"plan": {"trips": [{"shipment_ids": ["s"]}]}}}}}
    durable = initial | {"revision": 2, "locked_shipment_ids": ["s"]}
    statuses = iter((initial, durable))
    monkeypatch.setattr(store, "approved", lambda _: next(statuses))
    assert store.lock("test", 1, ["s"]) == durable
    monkeypatch.setattr(store, "approved", lambda _: durable)
    assert store.lock("test", 1, ["s"]) == durable


def test_affected_adds_newly_used_vehicle_route_and_shipments():
    from app.services.intelligence import affected

    routes = {r["route_id"]: r for r in (road("original-road", 600), road("new-road", 600))}
    before = {"vehicle_id": "old", "route_id": "original-road", "shipment_ids": ["a"],
              "departure_utc": START.isoformat()}
    after = {"vehicle_id": "new", "route_id": "new-road", "shipment_ids": ["b"],
             "departure_utc": START.isoformat()}
    result = affected([before], [before | {"operational_conflicts": []}], [before, after], routes)
    assert result["vehicles"] == ["new"] and result["shipments"] == ["b"]
    assert result["routes"] == ["new-road"]
    assert result["segments_on_affected_routes"] == ["new-road-0"]


def test_approval_rechecks_freshness_horizon_and_locked_departures():
    from app.services.intelligence import Intelligence

    slate = START.replace(hour=5, minute=0)
    departure = START + timedelta(minutes=45)
    raw = {
        "retrieved_at": slate.isoformat(), "ttl_s": 1800, "stale_limit_s": 7200,
        "hourly": {"time": [departure.replace(minute=0).isoformat()],
                   **{k: [v] for k, v in weather().items()}},
    }
    service = object.__new__(Intelligence)
    service.routes = [road("r", 600)]
    request = PlanningRequest(planning_start=START)
    trip = {"vehicle_id": "vehicle", "route_id": "r", "shipment_ids": ["shipment"],
            "departure_utc": departure.isoformat()}

    def scenario(_):
        service.forecast_valid_until = (slate + timedelta(hours=2)).isoformat()
        return live_weather({"w0": raw}, service.now), set(), {}

    service.scenario = scenario
    service.now = slate + timedelta(minutes=10)
    assert service.approval_review(request, [trip], set()) == []
    service.now = slate + timedelta(minutes=40)
    assert service.approval_review(request, [trip], set()) == ["vehicle"]
    raw["hourly"]["time"] = [slate.isoformat()]
    with pytest.raises(ValueError, match="no longer eligible"):
        service.approval_review(request, [trip], set())
    assert service.approval_review(request, [trip], {"shipment"}) == ["vehicle"]
    service.now = slate + timedelta(hours=3)
    with pytest.raises(ValueError, match="expired"):
        service.approval_review(request, [trip], set())


def test_approval_requires_new_review_even_if_proposal_was_fresh(monkeypatch):
    from app.repositories.plans import PlanConflict, PlanStore

    store = PlanStore(None)
    monkeypatch.setattr(store, "proposal", lambda _: {
        "state": "pending", "session": "session", "base_revision": 0,
        "snapshot_version": "current", "review_required": False,
    })
    monkeypatch.setattr(store.data, "version", lambda: "current")
    monkeypatch.setattr(store.data, "item", lambda _: None)
    monkeypatch.setattr(store, "approval_weather", lambda proposal, root: ["vehicle"])
    with pytest.raises(PlanConflict, match="at approval"):
        store.decide("proposal", "approve", False)
