import json
import logging
import re
import zlib

from botocore.exceptions import BotoCoreError, ClientError
from pydantic import TypeAdapter, ValidationError

from app.models.corridor import PlanningStart, schedule_logistics
from app.repositories.database import operations_table
from app.repositories.phase2 import MissingData, PreparedData
from app.services.corridor_data import with_freshness

ID_FORMAT = {
    "route_id": re.compile(r"route-[0-9a-f]{20}"),
    "segment_id": re.compile(r"segment-[0-9a-f]{20}"),
}
planning_start = TypeAdapter(PlanningStart)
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
    if resource is None or event.get("httpMethod") != "GET":
        return error(404, "not_found", "Endpoint not found")
    params = event.get("pathParameters") or {}
    for name, value in params.items():
        if name not in ID_FORMAT or not isinstance(value, str) or not ID_FORMAT[name].fullmatch(value):
            return error(400, "invalid_identifier", "Invalid route or segment identifier")
    start = None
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
        if resource == "forecast":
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
    except MissingData:
        return error(404, "record_unavailable", "Record is unavailable for this corridor snapshot")
    except (BotoCoreError, ClientError, ValueError, RuntimeError, zlib.error, KeyError) as exc:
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
