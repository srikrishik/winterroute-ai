import json
from datetime import datetime
from unittest.mock import Mock

import pytest
from botocore.exceptions import EndpointConnectionError

from app.engines.solver_check import solve_probe
from app.handlers import api
from app.repositories import database
from app.services import diagnostics

GET = {"httpMethod": "GET", "resource": "/health"}


def test_cp_sat():
    assert solve_probe() == {"status": "OPTIMAL", "x": 4, "y": 1, "objective": 14}


def test_health_is_read_only(monkeypatch):
    monkeypatch.setenv("AWS_SAM_LOCAL", "true")
    table = Mock()
    monkeypatch.setattr(api, "operations_table", lambda: table)
    response = api.handler({**GET, "body": '{"check":"database"}'}, None)
    assert response["statusCode"] == 200
    report = json.loads(response["body"])
    assert report["status"] == "ok" and report["environment"] == "local"
    assert report["database"] == "reachable"
    assert datetime.fromisoformat(report["checked_at"]).tzinfo
    table.get_item.assert_called_once_with(Key={"id": "health"})
    table.put_item.assert_not_called()


def test_unavailable_database(monkeypatch):
    table = Mock()
    table.get_item.side_effect = EndpointConnectionError(endpoint_url="private-detail")
    monkeypatch.setattr(api, "operations_table", lambda: table)
    response = api.handler(GET, None)
    assert response["statusCode"] == 503
    assert json.loads(response["body"])["database"] == "unavailable"
    assert "private-detail" not in response["body"]


@pytest.mark.parametrize("check", ["runtime", "database"])
def test_diagnostics_never_exposed(monkeypatch, check):
    monkeypatch.delenv("AWS_SAM_LOCAL", raising=False)
    assert api.handler({"check": check}, None)["statusCode"] == 404
    with pytest.raises(PermissionError):
        diagnostics.run(check)
    monkeypatch.setenv("AWS_SAM_LOCAL", "true")
    assert api.handler({"httpMethod": "POST", "check": check}, None)["statusCode"] == 404


def test_local_guardrails(monkeypatch):
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    monkeypatch.delenv("AWS_SAM_LOCAL", raising=False)
    with pytest.raises(RuntimeError):
        database.operations_table()
    with pytest.raises(ValueError):
        database.local_table("https://dynamodb.us-east-1.amazonaws.com")


def test_mismatched_record_still_cleaned_up():
    table = Mock()
    table.get_item.return_value = {"Item": {"id": "wrong"}}
    with pytest.raises(RuntimeError, match="mismatch"):
        diagnostics.check_storage(table)
    written = table.put_item.call_args.kwargs["Item"]
    assert table.delete_item.call_args.kwargs["Key"] == {"id": written["id"]}


def test_lost_write_response_requires_exact_match_and_cleanup():
    from botocore.exceptions import ReadTimeoutError

    table = Mock()
    table.put_item.side_effect = ReadTimeoutError(endpoint_url=database.CONTAINER_URL)
    table.get_item.side_effect = lambda **kwargs: (
        {} if table.delete_item.called else {"Item": table.put_item.call_args.kwargs["Item"]}
    )
    result = diagnostics.check_storage(table)
    assert result["matched"] and result["removed"]
    table.delete_item.assert_called_once()
    assert table.get_item.call_count == 2
