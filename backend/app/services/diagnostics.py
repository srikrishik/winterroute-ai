"""Direct SAM invocation only. Never mapped to an HTTP route."""

import os
from uuid import uuid4

from botocore.exceptions import ReadTimeoutError

from app.engines.solver_check import solve_probe
from app.repositories.database import local_table
from app.utils.runtime import is_local


def check_storage(table):
    record = {"id": f"probe-{uuid4().hex}", "value": uuid4().hex}
    key = {"id": record["id"]}
    try:
        table.put_item(Item=record, ConditionExpression="attribute_not_exists(id)")
    except ReadTimeoutError:
        # A lost response does not establish whether the write took effect.
        # Confirm the exact item below before reporting success.
        pass
    try:
        if table.get_item(Key=key, ConsistentRead=True).get("Item") != record:
            raise RuntimeError("DynamoDB round trip mismatch")
    finally:
        table.delete_item(
            Key=key,
            ConditionExpression="attribute_not_exists(id) OR #v = :v",
            ExpressionAttributeNames={"#v": "value"},
            ExpressionAttributeValues={":v": record["value"]},
        )
    if "Item" in table.get_item(Key=key, ConsistentRead=True):
        raise RuntimeError("DynamoDB probe cleanup failed")
    return {**key, "matched": True, "removed": True}


def run(check):
    if not is_local():
        raise PermissionError("Local invocation required")
    if check == "database":
        table = local_table(os.environ["LOCAL_DATABASE_ENDPOINT"], read_timeout=20)
        return check_storage(table)

    import platform

    import boto3
    import httpx
    import numpy
    import ortools
    import pandas
    import pydantic
    import pydantic_core
    from google import protobuf

    libraries = (boto3, httpx, numpy, ortools, pandas, pydantic, pydantic_core, protobuf)
    return {
        "python": platform.python_version(),
        "architecture": platform.machine(),
        "versions": {lib.__name__: lib.__version__ for lib in libraries},
        "solver": solve_probe(),
    }
