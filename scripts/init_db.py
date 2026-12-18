"""Initialize only the loopback DynamoDB Local instance."""

import time

from botocore.exceptions import ConnectionClosedError, EndpointConnectionError, ReadTimeoutError

from app.repositories.database import HOST_URL, LOCAL_TABLE, local_table

KEY = [{"AttributeName": "id", "KeyType": "HASH"}]


def ensure_table(client):
    try:
        table = client.describe_table(TableName=LOCAL_TABLE)["Table"]
    except client.exceptions.ResourceNotFoundException:
        try:
            client.create_table(
                TableName=LOCAL_TABLE,
                AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
                KeySchema=KEY,
                BillingMode="PAY_PER_REQUEST",
            )
        except client.exceptions.ResourceInUseException:
            pass
        return False
    if table["KeySchema"] != KEY or table["AttributeDefinitions"] != [
        {"AttributeName": "id", "AttributeType": "S"}
    ]:
        raise RuntimeError("Unexpected local table key")
    return table["TableStatus"] == "ACTIVE"


def initialize():
    client = local_table(HOST_URL).meta.client
    for attempt in range(30):
        try:
            if ensure_table(client):
                print(f"{LOCAL_TABLE} ready at {HOST_URL}")
                return
        except (ConnectionClosedError, EndpointConnectionError, ReadTimeoutError):
            # Creation may have succeeded even if the response timed out.
            if attempt == 29:
                raise
        time.sleep(1)
    raise TimeoutError("DynamoDB Local did not become ready")


if __name__ == "__main__":
    initialize()
