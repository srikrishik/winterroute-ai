"""Local clients never use the AWS credential chain or an AWS endpoint."""

import os
from functools import cache

import boto3
from botocore.config import Config

from app.utils.runtime import is_local

HOST_URL = "http://127.0.0.1:8000"
CONTAINER_URL = "http://dynamodb:8000"
LOCAL_TABLE = "WinterRouteLocal"


def local_table(endpoint: str, *, read_timeout: int = 3):
    if endpoint not in (HOST_URL, CONTAINER_URL):
        raise ValueError("Unsupported DynamoDB Local address")
    session = boto3.Session(
        aws_access_key_id="local",
        aws_secret_access_key="local",
        region_name="us-east-1",
    )
    resource = session.resource(
        "dynamodb",
        endpoint_url=endpoint,
        config=Config(connect_timeout=2, read_timeout=read_timeout, retries={"max_attempts": 0}, proxies={}),
    )
    return resource.Table(LOCAL_TABLE)


@cache
def operations_table():
    if is_local():
        return local_table(os.environ["LOCAL_DATABASE_ENDPOINT"], read_timeout=8)
    # Refuse accidental host execution with a default profile.
    if not os.environ.get("AWS_LAMBDA_FUNCTION_NAME") or "AWS_SAM_LOCAL" in os.environ:
        raise RuntimeError("A Lambda runtime is required")
    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
