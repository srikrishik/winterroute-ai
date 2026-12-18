import logging
from datetime import UTC, datetime

from botocore.exceptions import BotoCoreError, ClientError

from app.models.health import Health
from app.repositories.database import operations_table
from app.utils.runtime import is_local


def handler(event, context):
    if is_local() and event in ({"check": "runtime"}, {"check": "database"}):
        from app.services.diagnostics import run

        return run(event["check"])
    if (event.get("resource") or "").startswith("/intelligence/"):
        from app.handlers.intelligence_api import data_response

        return data_response(event)
    if (event.get("resource") or "").startswith("/data/"):
        from app.handlers.data_api import data_response

        return data_response(event)
    if event.get("httpMethod") != "GET" or event.get("resource") != "/health":
        return {"statusCode": 404, "body": "Not found"}

    try:
        # A read is sufficient, even when the table is empty.
        operations_table().get_item(Key={"id": "health"})
        healthy = True
    except (BotoCoreError, ClientError, KeyError, ValueError, RuntimeError) as exc:
        logging.warning("Database health check failed (%s)", type(exc).__name__)
        healthy = False

    report = Health(
        status="ok" if healthy else "degraded",
        environment="local" if is_local() else "cloud",
        database="reachable" if healthy else "unavailable",
        checked_at=datetime.now(UTC),
    )
    return {
        "statusCode": 200 if healthy else 503,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": report.model_dump_json(),
    }
