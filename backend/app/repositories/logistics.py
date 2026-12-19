"""Session-local editable inputs. Prepared snapshots remain immutable."""

import json
from datetime import UTC, datetime

from app.repositories.phase2 import ACTIVE, PreparedData


class LogisticsConflict(RuntimeError):
    pass


def revision_at(revision):
    return ({"ConditionExpression": "revision = :revision", "ExpressionAttributeValues": {":revision": revision}}
            if revision else {"ConditionExpression": "attribute_not_exists(id)"})


def transaction_conflict(exc):
    return any(reason.get("Code") in {"ConditionalCheckFailed", "TransactionConflict"}
               for reason in exc.response.get("CancellationReasons", []))


class LogisticsStore:
    def __init__(self, table):
        self.table = table
        self.data = PreparedData(table)

    @staticmethod
    def key(session):
        return f"phase4#logistics#{session}"

    def revision(self, session):
        item = self.data.item(self.key(session))
        return int(item["revision"]) if item else 0

    def condition(self, session, revision):
        return {"ConditionCheck": {"TableName": self.table.name, "Key": {"id": self.key(session)},
                                   **revision_at(revision)}}

    def load(self, session, version):
        base = self.data.get(version, "logistics")
        item = self.data.item(self.key(session))
        if item:
            if item["corridor"] != self.data.get(version, "corridor")["id"]:
                raise LogisticsConflict("This session belongs to a different corridor")
            base.update(json.loads(item["payload"]))
        return {**base, "revision": int(item["revision"]) if item else 0,
                "total_capacity_kg": sum(v["capacity_kg"] for v in base["vehicles"]),
                "total_demand_kg": sum(s["weight_kg"] for s in base["shipments"])}

    def save(self, session, version, edit):
        from app.repositories.plans import PlanStore

        current = self.load(session, version)
        if current["revision"] != edit.expected_revision:
            raise LogisticsConflict("Logistics changed. Reload before saving.")
        next_rows = edit.model_dump(exclude={"expected_revision"}, exclude_none=True)
        if current["hub"]["id"] in {row["id"] for rows in next_rows.values() for row in rows}:
            raise ValueError("Vehicle and shipment IDs cannot duplicate the hub ID")
        plan = PlanStore(self.table).approved(session)
        lockers = set(plan["locked_shipment_ids"])
        if lockers:
            approved = plan["approved"]["result"]
            frozen_input = approved.get("logistics_input") or self.data.get(approved["snapshot_version"], "logistics")
            locked_trips = [t for t in approved["optimized"]["plan"]["trips"] if lockers & set(t["shipment_ids"])]
            protected = {"vehicles": {t["vehicle_id"] for t in locked_trips},
                         "shipments": {sid for t in locked_trips for sid in t["shipment_ids"]}}
            for category, ids in protected.items():
                frozen = {r["id"]: r for r in frozen_input[category]}
                updated = {r["id"]: r for r in next_rows[category]}
                if any(frozen.get(i) != updated.get(i) for i in ids):
                    raise LogisticsConflict("A vehicle or shipment on a locked trip cannot be changed or removed.")
        revision = edit.expected_revision + 1
        try:
            self.table.meta.client.transact_write_items(TransactItems=[
                {"ConditionCheck": {"TableName": self.table.name, "Key": {"id": ACTIVE},
                                    "ConditionExpression": "#v = :version",
                                    "ExpressionAttributeNames": {"#v": "version"},
                                    "ExpressionAttributeValues": {":version": version}}},
                {"ConditionCheck": {"TableName": self.table.name, "Key": {"id": PlanStore.root_key(session)},
                                    **revision_at(plan["revision"])}},
                {"Put": {"TableName": self.table.name, **revision_at(edit.expected_revision),
                         "Item": {"id": self.key(session), "revision": revision,
                                  "corridor": self.data.get(version, "corridor")["id"],
                                  "updated_at": datetime.now(UTC).isoformat(),
                                  "payload": json.dumps(next_rows, separators=(",", ":"))}}},
            ])
        except self.table.meta.client.exceptions.TransactionCanceledException as exc:
            if transaction_conflict(exc):
                raise LogisticsConflict("Snapshot, logistics or plan revision changed. Reload before saving.") from exc
            raise
        return current | next_rows | {"revision": revision,
                                     "total_capacity_kg": sum(v["capacity_kg"] for v in next_rows["vehicles"]),
                                     "total_demand_kg": sum(s["weight_kg"] for s in next_rows["shipments"])}
