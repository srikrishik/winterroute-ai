from datetime import timedelta
import logging
import re
import zlib

from botocore.exceptions import BotoCoreError, ClientError
from pydantic import ValidationError

from app.handlers.data_api import error, json_content_type, respond
from app.models.planning import Decision, LockRequest, PlanningRequest, ProposalRequest
from app.repositories.database import operations_table
from app.repositories.phase2 import MissingData, PreparedData
from app.repositories.logistics import LogisticsConflict
from app.repositories.plans import PlanConflict, PlanStore
from app.services.intelligence import Intelligence
from app.utils.runtime import is_local

HISTORY = "/intelligence/history"
HOTSPOTS = "/intelligence/hotspots"
ETA = "/intelligence/routes/{route_id}/eta"
OPTIONS = "/intelligence/options"
SIMULATE = "/intelligence/simulate"
PROPOSALS = "/intelligence/proposals"
PROPOSAL = "/intelligence/proposals/{proposal_id}"
DECISION = "/intelligence/proposals/{proposal_id}/decision"
APPROVED = "/intelligence/plans/{session}"
LOCK = "/intelligence/plans/{session}/locks"
STATEFUL = {PROPOSALS, PROPOSAL, DECISION, APPROVED, LOCK}
METHODS = dict.fromkeys((HISTORY, HOTSPOTS, PROPOSAL, APPROVED), "GET") | dict.fromkeys(
    (ETA, OPTIONS, SIMULATE, PROPOSALS, DECISION, LOCK), "POST"
)


def body(event, model):
    raw = event.get("body")
    if not isinstance(raw, str) or len(raw) > 16384 or event.get("isBase64Encoded"):
        raise ValueError("Expected a small JSON request")
    return model.model_validate_json(raw)


def path(event, name, pattern):
    value = (event.get("pathParameters") or {}).get(name, "")
    if not re.fullmatch(pattern, value):
        raise ValueError("Invalid path identifier")
    return value


def data_response(event):
    resource = event.get("resource")
    if resource not in METHODS or event.get("httpMethod") != METHODS[resource]:
        return error(404, "not_found", "Endpoint not found")
    if resource in STATEFUL and not is_local():
        return error(403, "local_only", "Operator state is available only in local SAM")
    if resource in (PROPOSALS, DECISION, LOCK) and not json_content_type(event):
        return error(415, "unsupported_media_type", "Send a JSON request with Content-Type: application/json")
    try:
        table = operations_table()
        if resource in STATEFUL:
            return state_response(PlanStore(table), event, resource)
        if resource in (HISTORY, HOTSPOTS):
            intelligence = Intelligence(PreparedData(table))
        if resource == HISTORY:
            return respond(200, intelligence.history | {"snapshot_version": intelligence.version})
        if resource == HOTSPOTS:
            query = event.get("queryStringParameters") or {}
            hour = int(query.get("hour_utc", "3"))
            winter = query.get("winter")
            if not 0 <= hour < 24 or (winter and winter not in intelligence.history["stations"][0]["winters"]):
                raise ValueError("Invalid UTC hour or winter")
            return respond(200, intelligence.hotspots(hour, winter) | {"snapshot_version": intelligence.version})
        request = body(event, PlanningRequest)
        if request.planning_session and not is_local():
            return error(403, "local_only", "Editable logistics is available only in local SAM")
        intelligence = Intelligence(PreparedData(table), session=request.planning_session)
        if resource == ETA:
            return respond(200, intelligence.route_risk(request, path(event, "route_id", r"route-[0-9a-f]{20}")))
        return respond(200, intelligence.evaluate(request, run_solver=resource == SIMULATE))
    except ValidationError:
        return error(400, "invalid_input", "Invalid intelligence request. Check request fields and timestamp offset.")
    except MissingData:
        return error(404, "missing_prepared_data", "Requested route, snapshot, historical bundle or plan is unavailable")
    except (PlanConflict, LogisticsConflict) as exc:
        return error(409, "plan_conflict", str(exc))
    except ValueError as exc:
        return error(400, "invalid_input", str(exc))
    except (BotoCoreError, ClientError, RuntimeError, KeyError, TypeError, zlib.error) as exc:
        logging.warning("Intelligence request failed (%s)", type(exc).__name__)
        return error(503, "intelligence_unavailable", "Intelligence is temporarily unavailable")


def state_response(plans, event, resource):
    if resource in (PROPOSAL, DECISION):
        proposal_id = path(event, "proposal_id", r"[0-9a-f]{32}")
        if resource == PROPOSAL:
            return respond(200, plans.proposal(proposal_id))
        action = body(event, Decision)
        return respond(200, plans.decide(proposal_id, action.decision, action.acknowledge_review))
    if resource in (APPROVED, LOCK):
        session = path(event, "session", r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")
        if resource == APPROVED:
            return respond(200, plans.approved(session))
        request = body(event, LockRequest)
        return respond(200, plans.lock(session, request.expected_revision, request.shipment_ids))

    request = body(event, ProposalRequest)
    current = plans.approved(request.planning_session)
    previous = current["approved"]["result"] if current["approved"] else None
    locked_ids = set(current["locked_shipment_ids"])
    locked = [t for t in previous["optimized"]["plan"]["trips"] if locked_ids & set(t["shipment_ids"])] if previous else []
    if previous and previous["planning_start_utc"] != request.planning_start.isoformat():
        raise PlanConflict("Replanning must retain the approved planning start and relative shipment targets")
    if previous and previous["request"]["rules"] != request.rules.model_dump(mode="json"):
        raise PlanConflict("Replanning must use the approved risk parameters")
    intelligence = Intelligence(plans.data, session=request.planning_session)
    # Reserve time for human review even when the original planning start has passed.
    not_before = intelligence.now + timedelta(minutes=request.review_lead_minutes)
    result = intelligence.evaluate(request, locked=locked, previous=previous, not_before=not_before)
    if previous:
        new = result["forecast_retrieved_at"]
        old = previous["forecast_retrieved_at"]
        newer = bool(new) and (not old or max(new) > max(old))
        logistics_changed = result["logistics_revision"] != previous.get("logistics_revision", 0)
        restrictions_changed = any(request.model_dump()[key] != previous["request"].get(key, [])
                                   for key in ("blocked_route_ids", "unavailable_vehicle_ids"))
        if not (newer or logistics_changed or restrictions_changed):
            raise PlanConflict("Replanning needs a newer forecast, revised logistics, or changed route or vehicle restrictions")
    proposed = result["optimized"]["plan"]
    if proposed["status"] not in ("FEASIBLE", "OPTIMAL") or not proposed["trips"] or (
        previous is not None and len(proposed["trips"]) == len(locked) and result["optimized"]["metrics"]["unassigned"]
    ):
        return respond(422, {"error": {"code": "no_acceptable_plan", "message": "No eligible revised allocation"},
                             "comparison": result})
    return respond(201, plans.create(request.planning_session, current, result, request.model_dump(mode="json")))
