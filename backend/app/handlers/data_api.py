import json
import logging
import re
import zlib

from botocore.exceptions import BotoCoreError, ClientError
from pydantic import TypeAdapter, ValidationError

from app.models.corridor import Identifier, PlanningStart, schedule_logistics
from app.models.logistics import LogisticsEdit
from app.repositories.logistics import LogisticsConflict, LogisticsStore
from app.repositories.database import operations_table
from app.repositories.phase2 import MissingData, PreparedData
from app.services.corridor_data import with_freshness
from app.utils.runtime import is_local

ID_FORMAT = {
    "route_id": re.compile(r"route-[0-9a-f]{20}"),
    "segment_id": re.compile(r"segment-[0-9a-f]{20}"),
}
planning_start = TypeAdapter(PlanningStart)
session_id = TypeAdapter(Identifier)
RESOURCES = {
    "/data/corridor": "corridor",
    "/data/routes": "routes",
    "/data/routes/{route_id}": "route",
    "/data/routes/{route_id}/segments": "segments",
    "/data/weather/{segment_id}": "forecast",
    "/data/weather-capture": "weather-capture",
    "/data/history": "history",
    "/data/logistics": "logistics",
}


def respond(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(body, separators=(",", ":"), ensure_ascii=False, allow_nan=False),
    }


def error(status, code, message):
    return respond(status, {"error": {"code": code, "message": message}})


def json_content_type(event):
    headers = event.get("headers") or {}
    return any(name.lower() == "content-type" and value.partition(";")[0].strip().lower() == "application/json"
               for name, value in headers.items() if isinstance(value, str))


def query_start(event):
    query = event.get("queryStringParameters") or {}
    raw = query.get("planning_start")
    if raw is None:
        return None
    # Reject epoch-style numeric input and reserve room for relative target times.
    if not isinstance(raw, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT.{5,35}", raw):
        raise ValueError("Invalid planning start")
    start = planning_start.validate_python(raw)
    if not 1900 <= start.year <= 9998:
        raise ValueError("Invalid planning start range")
    return start


def data_response(event):
    resource = RESOURCES.get(event.get("resource"))
    editing = resource == "logistics" and event.get("httpMethod") == "PUT"
    if resource is None or (event.get("httpMethod") != "GET" and not editing):
        return error(404, "not_found", "Endpoint not found")
    params = event.get("pathParameters") or {}
    for name, value in params.items():
        if name not in ID_FORMAT or not isinstance(value, str) or not ID_FORMAT[name].fullmatch(value):
            return error(400, "invalid_identifier", "Invalid route or segment identifier")
    start, session, edit = None, None, None
    if resource == "logistics":
        session = (event.get("queryStringParameters") or {}).get("planning_session")
        if editing and session is None:
            return error(404, "not_found", "Supply a planning session to edit logistics")
        if session is not None and not is_local():
            return error(403, "local_only", "Editable logistics is available only in local SAM")
        if editing and not json_content_type(event):
            return error(415, "unsupported_media_type", "Send a JSON request with Content-Type: application/json")
        try:
            if session is not None or editing:
                session = session_id.validate_python(session)
            if editing:
                raw = event.get("body")
                if not isinstance(raw, str) or len(raw) > 16000 or event.get("isBase64Encoded"):
                    raise ValueError("Expected a bounded JSON logistics payload")
                edit = LogisticsEdit.model_validate_json(raw)
        except ValidationError as exc:
            issues = [{"field": ".".join(map(str, issue["loc"])), "message": issue["msg"]}
                      for issue in exc.errors(include_input=False, include_context=False, include_url=False)]
            return respond(400, {"error": {"code": "invalid_logistics", "message": "Check the logistics fields", "issues": issues}})
        except ValueError as exc:
            return error(400, "invalid_logistics", str(exc))
    if resource == "logistics":
        try:
            start = query_start(event)
        except (ValueError, ValidationError, OverflowError):
            return error(400, "invalid_planning_start", "Use an ISO 8601 timestamp with a UTC offset")
    try:
        store = PreparedData(operations_table())
        try:
            version = store.version()
        except MissingData:
            return error(503, "not_prepared", "Publish a corridor snapshot first")
        if resource == "logistics" and session is not None:
            roster = LogisticsStore(store.table)
            data = roster.save(session, version, edit) if edit else roster.load(session, version)
            data = schedule_logistics(data, start)
        elif resource == "forecast":
            data = load_forecast(store, version, params["segment_id"])
        elif resource in ("route", "segments"):
            data = store.get(version, f"{resource}#{params['route_id']}")
            provenance = store.get(version, "routes")
            data = {**data, "provenance": with_freshness({
                key: value for key, value in provenance.items() if key != "routes"
            })}
        else:
            data = store.get(version, resource)
            if resource == "routes":
                data = with_freshness(data)
            if resource == "logistics":
                data = schedule_logistics(data, start)
        return respond(200, {"snapshot_version": version, "data": data})
    except LogisticsConflict as exc:
        return error(409, "logistics_conflict", str(exc))
    except MissingData:
        return error(404, "record_unavailable", "Record is unavailable for this corridor snapshot")
    except ValueError as exc:
        return error(400, "invalid_logistics", str(exc))
    except (BotoCoreError, ClientError, RuntimeError, zlib.error, KeyError) as exc:
        logging.warning("Prepared data lookup failed (%s)", type(exc).__name__)
        return error(503, "storage_unavailable", "Prepared data is temporarily unavailable")


def load_forecast(store, version, segment_id):
    entry = store.get(version, "weather-index").get(segment_id)
    if entry is None:
        raise MissingData("Segment is not part of the published snapshot")
    try:
        record = with_freshness(store.get(version, f"forecast#{entry['id']}"))
    except MissingData:
        record = {"freshness": "unavailable", "reason": "forecast_not_prepared"}
    return {**record, "segment_id": segment_id, "segment_coordinate": entry["requested_coordinate"]}
