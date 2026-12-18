"""Local operator decisions with atomic approval and optimistic revision checks."""

from datetime import UTC, datetime
import base64
import json
from uuid import uuid4
import zlib

from botocore.exceptions import ReadTimeoutError

from app.repositories.phase2 import ACTIVE, MissingData, PreparedData
from app.repositories.logistics import LogisticsStore, transaction_conflict


class PlanConflict(RuntimeError):
    pass


def now_iso():
    return datetime.now(UTC).isoformat()


def pack(result):
    raw = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    value = base64.b64encode(zlib.compress(raw)).decode("ascii")
    if len(value) > 250_000:
        raise ValueError("Plan exceeds local storage size budget")
    return value


def unpack(value):
    return json.loads(zlib.decompress(base64.b64decode(value, validate=True)))


class PlanStore:
    def __init__(self, table):
        self.table = table
        self.data = PreparedData(table)

    @staticmethod
    def root_key(session):
        return f"phase3#plan#{session}"

    @staticmethod
    def proposal_key(proposal_id):
        return f"phase3#proposal#{proposal_id}"

    def root(self, session):
        return self.data.item(self.root_key(session)) or {
            "id": self.root_key(session), "revision": 0, "locked_shipment_ids": [],
        }

    def proposal(self, proposal_id):
        item = self.data.item(self.proposal_key(proposal_id))
        if item is None:
            raise MissingData("Proposal not found")
        return {**{k: (int(v) if k == "base_revision" else v) for k, v in item.items() if k not in ("id", "payload")},
                "result": unpack(item["payload"])}

    def approved(self, session):
        root = self.root(session)
        return {
            **{k: int(v) if k == "revision" else v for k, v in root.items() if k != "id"},
            "approved": self.proposal(root["proposal_id"]) if "proposal_id" in root else None,
        }

    def create(self, session, base, result, request):
        proposal_id = uuid4().hex
        self.table.put_item(Item={
            "id": self.proposal_key(proposal_id), "proposal_id": proposal_id,
            "session": session, "base_revision": int(base["revision"]), "snapshot_version": result["snapshot_version"],
            "state": "pending", "created_at": now_iso(),
            "review_required": result["review_required"],
            "payload": pack(result | {"request": request}),
        }, ConditionExpression="attribute_not_exists(id)")
        return self.proposal(proposal_id)

    def decide(self, proposal_id, decision, acknowledge_review):
        proposal = self.proposal(proposal_id)
        if proposal["state"] != "pending":
            raise PlanConflict("Proposal already decided")
        timestamp = now_iso()
        key = self.proposal_key(proposal_id)
        if decision == "reject":
            try:
                self.table.update_item(
                    Key={"id": key}, UpdateExpression="SET #state = :rejected, decided_at = :now",
                    ConditionExpression="#state = :pending", ExpressionAttributeNames={"#state": "state"},
                    ExpressionAttributeValues={":rejected": "rejected", ":pending": "pending", ":now": timestamp},
                )
            except self.table.meta.client.exceptions.ConditionalCheckFailedException as exc:
                raise PlanConflict("Proposal already decided") from exc
            return self.proposal(proposal_id)

        root = self.root(proposal["session"])
        if int(root["revision"]) != proposal["base_revision"]:
            raise PlanConflict("Proposal is stale relative to the approved plan or its locks")
        if self.data.version() != proposal["snapshot_version"]:
            raise PlanConflict("A newer corridor snapshot is active")
        revisions = []
        logistics_revision = proposal.get("result", {}).get("logistics_revision")
        if logistics_revision is not None:
            logistics = LogisticsStore(self.table)
            if logistics.revision(proposal["session"]) != logistics_revision:
                raise PlanConflict("Logistics changed after this proposal. Generate a new proposal.")
            revisions.append(logistics.condition(proposal["session"], logistics_revision))
        review_vehicles = self.approval_weather(proposal, root)
        if (proposal["review_required"] or review_vehicles) and not acknowledge_review:
            raise PlanConflict("Modeled review requirements at approval must be acknowledged")
        timestamp = now_iso()
        revision = int(root["revision"])
        root_check = "revision = :old" if revision else "attribute_not_exists(id)"
        put = {
            "TableName": self.table.name,
            "Item": root | {"revision": revision + 1, "proposal_id": proposal_id, "approved_at": timestamp},
            "ConditionExpression": root_check,
        }
        if revision:
            put["ExpressionAttributeValues"] = {":old": revision}
        try:
            self.table.meta.client.transact_write_items(TransactItems=[
                {"ConditionCheck": {"TableName": self.table.name, "Key": {"id": ACTIVE},
                                    "ConditionExpression": "#v = :version",
                                    "ExpressionAttributeNames": {"#v": "version"},
                                    "ExpressionAttributeValues": {":version": proposal["snapshot_version"]}}},
                *revisions,
                {"Put": put},
                {"Update": {
                    "TableName": self.table.name, "Key": {"id": key},
                    "UpdateExpression": (
                        "SET #state = :approved, decided_at = :now, review_acknowledged = :ack, "
                        "review_vehicles_at_approval = :review_vehicles"
                    ),
                    "ConditionExpression": "#state = :pending", "ExpressionAttributeNames": {"#state": "state"},
                    "ExpressionAttributeValues": {":approved": "approved", ":pending": "pending",
                                                  ":now": timestamp, ":ack": acknowledge_review,
                                                  ":review_vehicles": review_vehicles},
                }},
            ])
        except self.table.meta.client.exceptions.TransactionCanceledException as exc:
            if any(reason.get("Code") == "ConditionalCheckFailed"
                   for reason in exc.response.get("CancellationReasons", [])):
                raise PlanConflict("Plan, snapshot or proposal changed during approval") from exc
            raise
        return self.proposal(proposal_id)

    def approval_weather(self, proposal, root):
        from app.models.planning import ProposalRequest
        from app.services.intelligence import Intelligence

        result = proposal["result"]
        request = ProposalRequest.model_validate(result["request"])
        intelligence = Intelligence(self.data, version=proposal["snapshot_version"])
        if result.get("logistics_input"):
            intelligence.logistics = result["logistics_input"]
        try:
            return intelligence.approval_review(
                request, result["optimized"]["plan"]["trips"], set(root["locked_shipment_ids"]),
            )
        except ValueError as exc:
            raise PlanConflict(str(exc)) from exc

    def lock(self, session, expected_revision, shipment_ids):
        approved = self.approved(session)
        requested = set(shipment_ids)
        if approved["revision"] == expected_revision + 1 and requested <= set(approved["locked_shipment_ids"]):
            return approved
        if approved["revision"] != expected_revision or approved["approved"] is None:
            raise PlanConflict("Approved plan revision changed")
        trips = approved["approved"]["result"]["optimized"]["plan"]["trips"]
        assigned = {sid for trip in trips for sid in trip["shipment_ids"]}
        if not requested <= assigned:
            raise ValueError("Only assigned shipments may be locked")
        combined = sorted(set(approved["locked_shipment_ids"]) | requested)
        update = {
            "Key": {"id": self.root_key(session)}, "ConditionExpression": "revision = :old",
            "UpdateExpression": "SET revision = :new, locked_shipment_ids = :locked, locked_at = :now",
            "ExpressionAttributeValues": {":old": expected_revision, ":new": expected_revision + 1,
                                           ":locked": combined, ":now": now_iso()},
        }
        revision = approved["approved"]["result"].get("logistics_revision")
        try:
            if revision is None:
                self.table.update_item(**update)
            else:
                logistics = LogisticsStore(self.table)
                if logistics.revision(session) != revision:
                    raise PlanConflict("Replan and approve the edited logistics before locking this trip")
                self.table.meta.client.transact_write_items(TransactItems=[
                    logistics.condition(session, revision),
                    {"Update": {"TableName": self.table.name, **update}},
                ])
        except ReadTimeoutError:
            # A write may have succeeded even when the response was lost.
            recovered = self.approved(session)
            if (recovered["revision"] == expected_revision + 1
                    and recovered["proposal_id"] == approved["proposal_id"]
                    and requested <= set(recovered["locked_shipment_ids"])):
                return recovered
            raise
        except self.table.meta.client.exceptions.TransactionCanceledException as exc:
            if transaction_conflict(exc):
                raise PlanConflict("Plan or logistics changed while recording dispatched shipments") from exc
            raise
        except self.table.meta.client.exceptions.ConditionalCheckFailedException as exc:
            raise PlanConflict("Plan changed while recording dispatched shipments") from exc
        return self.approved(session)
