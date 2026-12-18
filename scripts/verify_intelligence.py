"""Exercise the Phase 3 intelligence and local operator workflow through SAM."""

import argparse
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


def call(client, method, path, payload=None, expected=200):
    before = perf_counter()
    r = client.request(method, path, json=payload)
    print(f"{method} {path} {r.status_code} {perf_counter() - before:.3f}s", flush=True)
    assert r.status_code == expected, r.text[:1600]
    return r.json()


def present(result):
    print(json.dumps({
        "mode": result["mode"], "snapshot_version": result["snapshot_version"],
        "baseline": result["baseline"]["metrics"], "optimized": result["optimized"]["metrics"],
        "solver": {k: v for k, v in result["optimized"]["plan"].items() if k != "trips"},
        "trips": [
            {key: t[key] for key in ("vehicle_id", "route_id", "shipment_ids", "load_kg", "departure_utc", "arrival_utc")}
            for t in result["optimized"]["plan"]["trips"]
        ],
        "replanning": result.get("replanning"), "explanations": result["explanations"],
    }), flush=True)


def checks(client):
    call(client, "GET", "/health")
    routes = call(client, "GET", "/data/routes")["data"]["routes"]
    history = call(client, "GET", "/intelligence/history")
    assert history["replay_day"] == "2022-12-24"
    hotspots = call(client, "GET", "/intelligence/hotspots?hour_utc=3")
    print("Historical map statuses:", {status: sum(s["support"] == status for s in hotspots["segments"])
                                      for status in ("High", "Moderate", "Low", "Unknown")})
    options = {"planning_start": "2022-12-24T03:00:00Z", "mode": "historical", "allow_review": True}
    risk = call(client, "POST", f"/intelligence/routes/{routes[0]['id']}/eta", options)
    print("Historical primary 03 UTC:", {k: risk[k] for k in ("eta_status", "travel_s", "weather_delay_s", "exposure")})
    call(client, "POST", "/intelligence/options", options)
    unknown = call(client, "POST", f"/intelligence/routes/{routes[0]['id']}/eta",
                   options | {"mode": "hypothetical", "scenario": "missing_forecasts"})
    assert unknown["eta_status"] == "incomplete"
    assert len(unknown["segments"]) == routes[0]["segment_count"]
    assert unknown["segments"][0]["intervals"][0]["risk"] == "Unknown"
    assert all(row["assessment"] == "Unknown" and row["entry_utc"] is None
               for row in unknown["segments"][1:])
    print("Explicit downstream Unknown map rows:", len(unknown["segments"]) - 1)
    historical = call(client, "POST", "/intelligence/simulate", options)
    present(historical)
    for scenario in ("favorable", "deterioration", "primary_route_disruption", "missing_forecasts",
                     "insufficient_capacity", "unavailable_vehicle", "missed_targets"):
        response = call(client, "POST", "/intelligence/simulate",
                        options | {"scenario": scenario, "mode": "hypothetical"})
        if scenario == "favorable":
            assert response["optimized"]["metrics"]["assigned"] == 8
            present(response)
        elif scenario == "missing_forecasts":
            assert response["optimized"]["metrics"]["assigned"] == 0
        elif scenario == "primary_route_disruption":
            assert all(t["route_id"] != routes[0]["id"] for t in response["optimized"]["plan"]["trips"])
        elif scenario == "missed_targets":
            assert response["optimized"]["metrics"]["lateness_s"] > 0
        print("Scenario", scenario, "assigned", response["optimized"]["metrics"]["assigned"])


def initialize(client, state_file):
    start = (datetime.now(UTC) + timedelta(minutes=25)).replace(second=0, microsecond=0)
    session = f"verify-{uuid4().hex[:12]}"
    request = {"planning_start": start.isoformat(), "planning_session": session, "allow_review": True}
    proposals = "/intelligence/proposals"
    plan = f"/intelligence/plans/{session}"
    first, sibling, rejected = [call(client, "POST", proposals, request, expected=201) for _ in range(3)]
    assert call(client, "GET", plan)["approved"] is None
    if first["review_required"]:
        call(client, "POST", f"{proposals}/{first['proposal_id']}/decision", {"decision": "approve"}, expected=409)
    call(client, "POST", f"{proposals}/{first['proposal_id']}/decision",
         {"decision": "approve", "acknowledge_review": True})
    call(client, "POST", f"{proposals}/{sibling['proposal_id']}/decision",
         {"decision": "approve", "acknowledge_review": True}, expected=409)
    call(client, "POST", f"{proposals}/{rejected['proposal_id']}/decision", {"decision": "reject"})
    assert call(client, "GET", f"{proposals}/{rejected['proposal_id']}")["state"] == "rejected"
    current = call(client, "GET", plan)
    assert current["proposal_id"] == first["proposal_id"] and current["revision"] == 1
    locked = current["approved"]["result"]["optimized"]["plan"]["trips"][0]
    lock = call(client, "POST", f"{plan}/locks", {"expected_revision": 1, "shipment_ids": locked["shipment_ids"][:1]})
    assert lock["revision"] == 2
    retried = call(client, "POST", f"{plan}/locks",
                   {"expected_revision": 1, "shipment_ids": locked["shipment_ids"][:1]})
    assert retried["revision"] == 2 and retried["locked_shipment_ids"] == lock["locked_shipment_ids"]
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps({"request": request, "old": first["proposal_id"], "trip": locked}))
    present(first["result"])


def replan(client, state_file, exercise_closure=False):
    test = json.loads(state_file.read_text())
    request, original = test["request"], test["old"]
    previous_trip = test["trip"]
    if exercise_closure:
        # Verification-only operational input. No route or provider data changes.
        request = {**request, "blocked_route_ids": [previous_trip["route_id"]]}
    plan = f"/intelligence/plans/{request['planning_session']}"
    proposals = "/intelligence/proposals"
    current = call(client, "GET", plan)
    assert current["revision"] == 2 and current["proposal_id"] == original
    retry = call(client, "POST", f"{plan}/locks",
                 {"expected_revision": 1, "shipment_ids": current["locked_shipment_ids"]})
    assert retry["revision"] == 2 and retry["locked_shipment_ids"] == current["locked_shipment_ids"]
    rejected, stale, proposal = [call(client, "POST", proposals, request, expected=201) for _ in range(3)]
    rejection = call(client, "POST", f"{proposals}/{rejected['proposal_id']}/decision", {"decision": "reject"})
    assert rejection["state"] == "rejected"
    assert call(client, "GET", plan)["proposal_id"] == original
    locked = next(t for t in proposal["result"]["optimized"]["plan"]["trips"]
                  if t["vehicle_id"] == previous_trip["vehicle_id"])
    assert locked == previous_trip
    assert proposal["result"]["replanning"]["approved_snapshot_version"] != proposal["snapshot_version"]
    before = {t["vehicle_id"]: t for t in current["approved"]["result"]["optimized"]["plan"]["trips"]}
    after = proposal["result"]["optimized"]["plan"]["trips"]
    affected = proposal["result"]["replanning"]["affected"]
    for trip in after:
        if trip["vehicle_id"] not in before:
            assert trip["vehicle_id"] in affected["vehicles"]
            assert trip["route_id"] in affected["routes"]
            assert set(trip["shipment_ids"]) <= set(affected["shipments"])
    if exercise_closure:
        movable = [t for t in after if t["vehicle_id"] != locked["vehicle_id"]]
        assert movable and all(t["route_id"] != locked["route_id"] for t in movable)
        assert {locked["route_id"], *(t["route_id"] for t in movable)} <= set(affected["routes"])
        assert {t["vehicle_id"] for t in movable} <= set(affected["vehicles"])
        assert {sid for t in movable for sid in t["shipment_ids"]} <= set(affected["shipments"])
    comparison = proposal["result"]["replanning"]
    old_metrics = comparison["existing_under_new_snapshot"]
    new_metrics = proposal["result"]["optimized"]["metrics"]
    assert comparison["differences"]["assigned"]["absolute"] == new_metrics["assigned"] - old_metrics["assigned"]
    assert comparison["tradeoffs"]
    decision_path = f"{proposals}/{proposal['proposal_id']}/decision"
    if proposal["review_required"]:
        block = call(client, "POST", decision_path, {"decision": "approve"}, expected=409)
        assert "acknowledged" in block["error"]["message"]
    approved_decision = call(client, "POST", decision_path, {"decision": "approve", "acknowledge_review": True})
    print("Decision-time review vehicles:", approved_decision["review_vehicles_at_approval"])
    stale_decision = call(client, "POST", f"{proposals}/{stale['proposal_id']}/decision",
                          {"decision": "approve", "acknowledge_review": True}, expected=409)
    assert "stale relative" in stale_decision["error"]["message"]
    approved = call(client, "GET", plan)
    assert approved["revision"] == 3 and approved["proposal_id"] == proposal["proposal_id"]
    present(proposal["result"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("checks", "initialize", "replan"))
    parser.add_argument("--base-url", default="http://127.0.0.1:3002")
    parser.add_argument("--state", type=Path, default=Path("data/cache/phase3-verification.json"))
    parser.add_argument("--exercise-closure", action="store_true",
                        help="During replan, test a restriction on the locked trip's road")
    args = parser.parse_args()
    if urlsplit(args.base_url).hostname not in ("127.0.0.1", "::1", "localhost"):
        parser.error("Only local services may be verified")
    with httpx.Client(base_url=args.base_url, timeout=60, trust_env=False) as client:
        if args.stage == "checks":
            checks(client)
        elif args.stage == "initialize":
            initialize(client, args.state)
        else:
            replan(client, args.state, args.exercise_closure)


if __name__ == "__main__":
    main()
