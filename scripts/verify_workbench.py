"""Verify the Phase 4 logistics and approval contract on local SAM."""

import argparse
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


def verify(client):
    session = f"contract-{uuid4().hex[:12]}"
    endpoint = "/data/logistics"
    params = {"planning_session": session}
    plan = f"/intelligence/plans/{session}"

    def call(method, path, code, **kwargs):
        response = client.request(method, path, **kwargs)
        print(method, response.status_code, path, f"{response.elapsed.total_seconds():.3f}s", flush=True)
        assert response.status_code == code, response.text[:900]
        return response.json()

    def changed(roster, index):
        rows = [{**row} for row in roster["shipments"]]
        rows[index]["weight_kg"] += 1
        return dict(expected_revision=roster["revision"], vehicles=roster["vehicles"], shipments=rows)

    def decide(proposal, expected):
        return call("POST", f"/intelligence/proposals/{proposal['proposal_id']}/decision", expected,
                    json={"decision": "approve", "acknowledge_review": True})

    roster = call("GET", endpoint, 200, params=params)["data"]
    options = {"planning_session": session, "planning_start": (datetime.now(UTC) + timedelta(minutes=35)).isoformat(),
               "allow_review": True}
    pending = call("POST", "/intelligence/proposals", 201, json=options)
    edit = changed(roster, 0)
    call("PUT", endpoint, 200, params=params, json=edit)
    call("PUT", endpoint, 409, params=params, json=edit)
    assert "Logistics changed" in decide(pending, 409)["error"]["message"]
    first = call("POST", "/intelligence/proposals", 201, json=options)
    assert first["result"]["logistics_revision"] == 1
    decide(first, 200)
    current = call("GET", endpoint, 200, params=params)["data"]
    call("PUT", endpoint, 200, params=params, json=changed(current, 1))
    approved = call("GET", plan, 200)
    assert approved["proposal_id"] == first["proposal_id"]
    assert approved["approved"]["result"]["logistics_revision"] == 1
    revised = call("POST", "/intelligence/proposals", 201, json=options)
    assert revised["result"]["logistics_revision"] == 2 and revised["snapshot_version"] == first["snapshot_version"]
    assert "SHP-002" in revised["result"]["replanning"]["affected"]["shipments"]
    decide(revised, 200)
    current = call("GET", plan, 200)
    trip = current["approved"]["result"]["optimized"]["plan"]["trips"][0]
    sid = trip["shipment_ids"][0]
    call("POST", f"{plan}/locks", 200, json={"expected_revision": 2, "shipment_ids": [sid]})
    current = call("GET", endpoint, 200, params=params)["data"]
    index = next(n for n, row in enumerate(current["shipments"]) if row["id"] == sid)
    assert "locked trip" in call("PUT", endpoint, 409, params=params, json=changed(current, index))["error"]["message"]
    result = revised["result"]["optimized"]
    print(f"Snapshot {revised['snapshot_version']}, logistics revision 2, solver {result['plan']['status']}, "
          f"{result['metrics']['assigned']} assigned and {result['metrics']['on_time']} on time", flush=True)
    print("Verified edit conflicts, same-snapshot replan, approvals, and locked edits.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:3004")
    args = parser.parse_args()
    if urlsplit(args.base_url).hostname not in ("127.0.0.1", "::1", "localhost"):
        parser.error("Only local services may be verified")
    with httpx.Client(base_url=args.base_url, trust_env=False, timeout=45) as client:
        # Run the deterministic scenario before operational writes. This also
        # surfaces a first-invocation solver timeout without altering any plan.
        for attempt in range(2):
            warmup = client.post("/intelligence/simulate", json={
                "mode": "hypothetical", "scenario": "favorable",
                "planning_start": datetime.now(UTC).isoformat(), "window_minutes": 30,
            })
            print(f"First-use solver check {attempt + 1}: HTTP {warmup.status_code} in "
                  f"{warmup.elapsed.total_seconds():.3f}s", flush=True)
            if warmup.status_code not in (502, 504):
                break
        warmup.raise_for_status()
        assert warmup.json()["optimized"]["metrics"]["assigned"] == 8
        verify(client)


if __name__ == "__main__":
    main()
