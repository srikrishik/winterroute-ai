"""Session rosters, compare-and-swap writes and actual CP-SAT integration."""
from copy import deepcopy
from datetime import UTC, datetime
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError

from app.handlers import data_api
from app.models.corridor import Corridor
from app.models.logistics import LogisticsEdit
from app.models.planning import PlanningRequest
from app.repositories.logistics import LogisticsConflict, LogisticsStore
from app.repositories.phase2 import ACTIVE, PreparedData
from app.repositories.plans import PlanConflict, PlanStore, pack
from app.services.intelligence import Intelligence
from test_phase3 import road


class TransactionCanceled(ClientError):
    pass


class Table:
    name = "test-table"

    def __init__(self):
        self.items = {}
        self.meta = SimpleNamespace(client=SimpleNamespace(
            transact_write_items=self.transact,
            exceptions=SimpleNamespace(TransactionCanceledException=TransactionCanceled)))
        self.intercept = None

    def put_item(self, Item, **_):
        self.items[Item["id"]] = deepcopy(Item)

    def get_item(self, Key, ConsistentRead):
        assert ConsistentRead
        row = self.items.get(Key["id"])
        return {"Item": deepcopy(row)} if row else {}

    def transact(self, TransactItems):
        if self.intercept:
            self.intercept(self)
        for action in TransactItems:
            name, payload = next(iter(action.items()))
            key = (payload["Key"] if "Key" in payload else payload["Item"])["id"]
            row = self.items.get(key, {})
            expression, values = payload["ConditionExpression"], payload.get("ExpressionAttributeValues", {})
            passed = (not row if expression == "attribute_not_exists(id)" else
                      row.get("version") == values[":version"] if "#v" in expression else
                      row.get("revision") == values[":revision"])
            if not passed:
                raise TransactionCanceled({"Error": {"Code": "TransactionCanceledException"},
                                           "CancellationReasons": [{"Code": "ConditionalCheckFailed"}]}, "TransactWriteItems")
        for action in TransactItems:
            if "Put" in action:
                self.put_item(action["Put"]["Item"])


@pytest.fixture
def prepared():
    table = Table()
    store = PreparedData(table)
    config = Corridor.model_validate_json(Path("data/samples/delhi-ambala.json").read_text())
    primary = road("r", 9000)
    version = store.publish({"corridor": {"id": config.id}, "logistics": config.logistics(),
        "routes": {"routes": [{"id": "r", "distance_m": primary["distance_m"], "duration_s": primary["duration_s"]}]},
        "segments#r": primary, "intelligence-history": {"stations": []}})
    return table, store, version


def edit(roster):
    return {"expected_revision": roster["revision"], "vehicles": deepcopy(roster["vehicles"]),
            "shipments": deepcopy(roster["shipments"])}


def test_editing_isolated_and_used_by_real_solver(prepared, monkeypatch):
    table, store, version = prepared
    monkeypatch.setattr(data_api, "operations_table", lambda: table)
    monkeypatch.setattr(data_api, "is_local", lambda: True)
    get = {"resource": "/data/logistics", "httpMethod": "GET", "queryStringParameters": {"planning_session": "tester"}}
    roster = json.loads(data_api.data_response(get)["body"])["data"]
    payload = edit(roster)
    payload["vehicles"][0]["capacity_kg"] += 25
    payload["shipments"].append(dict(id="SHP-TEST", weight_kg=25, priority="low", delivery_target_min=360))
    put = get | {"httpMethod": "PUT", "headers": {"Content-Type": "application/json"}, "body": json.dumps(payload)}
    assert data_api.data_response(put)["statusCode"] == 200
    assert data_api.data_response(put)["statusCode"] == 409
    saved = LogisticsStore(table).load("tester", version)
    assert (saved["revision"], saved["total_demand_kg"], saved["total_capacity_kg"]) == (1, 3475, 4025)
    assert LogisticsStore(table).load("other", version)["revision"] == 0
    assert len(store.get(version, "logistics")["shipments"]) == 8
    result = Intelligence(store, version, session="tester").evaluate(PlanningRequest(
        mode="hypothetical", scenario="favorable", planning_start=datetime(2026, 12, 18, tzinfo=UTC)))
    assert result["optimized"]["plan"]["status"] == "OPTIMAL"
    assert result["optimized"]["metrics"]["assigned"] == 9
    assert result["optimized"]["metrics"]["load_kg"] == 3475


def test_validation_and_cloud_guard(prepared, monkeypatch):
    table, _, version = prepared
    monkeypatch.setattr(data_api, "operations_table", lambda: table)
    roster = LogisticsStore(table).load("verify", version)
    payload = edit(roster)
    payload["shipments"][0]["weight_kg"] = -2
    event = {"resource": "/data/logistics", "httpMethod": "PUT",
             "headers": {"content-type": "Application/JSON; charset=utf-8"},
             "queryStringParameters": {"planning_session": "verify"}, "body": json.dumps(payload)}
    monkeypatch.setattr(data_api, "is_local", lambda: False)
    assert data_api.data_response(event)["statusCode"] == 403
    monkeypatch.setattr(data_api, "is_local", lambda: True)
    error = data_api.data_response(event)
    assert error["statusCode"] == 400 and "weight_kg" in error["body"]
    payload["shipments"][0] = payload["shipments"][1]
    event["body"] = json.dumps(payload)
    assert data_api.data_response(event)["statusCode"] == 400


def test_lock_preserves_commitments_and_rejects_racing_edits(prepared):
    table, _, version = prepared
    logistics = LogisticsStore(table)
    plans = PlanStore(table)
    roster = logistics.load("verify", version)
    root = {"id": plans.root_key("verify"), "revision": 2, "locked_shipment_ids": ["SHP-001"], "proposal_id": "p"}
    table.put_item(Item=root)
    table.put_item(Item={"id": plans.proposal_key("p"), "base_revision": 0, "snapshot_version": version,
                         "payload": pack({"logistics_input": roster, "optimized": {"plan": {"trips": [
                             {"vehicle_id": "VEH-001", "shipment_ids": ["SHP-001", "SHP-008"]}]}}})})
    for category, index, key in [("vehicles", 0, "capacity_kg"), ("shipments", 7, "weight_kg")]:
        payload = edit(roster)
        payload[category][index][key] += 10
        with pytest.raises(LogisticsConflict, match="locked trip"):
            logistics.save("verify", version, LogisticsEdit.model_validate(payload))
    payload = edit(roster)
    payload["shipments"].pop(1)
    table.intercept = lambda t: t.put_item(Item=root | {"revision": 3})
    with pytest.raises(LogisticsConflict, match="revision changed"):
        logistics.save("verify", version, LogisticsEdit.model_validate(payload))
    table.intercept = None
    assert logistics.save("verify", version, LogisticsEdit.model_validate(payload))["revision"] == 1
    assert plans.approved("verify")["proposal_id"] == "p"
    assert plans.approved("verify")["locked_shipment_ids"] == ["SHP-001"]
    assert plans.approved("verify")["approved"]["result"]["logistics_input"] == roster


def test_pending_proposal_rejects_new_logistics_revision(prepared):
    table, _, version = prepared
    plans = PlanStore(table)
    proposal = plans.create("verify", plans.root("verify"), {
        "snapshot_version": version, "review_required": False, "logistics_revision": 0,
    }, {})
    LogisticsStore(table).save("verify", version, LogisticsEdit(vehicles=[], shipments=[], expected_revision=0))
    with pytest.raises(PlanConflict, match="Logistics changed"):
        plans.decide(proposal["proposal_id"], "approve", False)
    assert plans.approved("verify")["approved"] is None
    assert plans.proposal(proposal["proposal_id"])["state"] == "pending"
