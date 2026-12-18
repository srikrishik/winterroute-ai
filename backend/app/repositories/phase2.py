"""Versioned prepared data in DynamoDB. Publish after all records are written."""

import base64
from datetime import UTC, datetime
from hashlib import sha256
import json
import zlib

PREFIX = "phase2#"
ACTIVE = f"{PREFIX}active"
# ASCII payload plus the key and shard metadata stays well under 400 KiB.
PART_SIZE = 240_000
MAX_PARTS = 24


class MissingData(LookupError):
    pass


class PreparedData:
    def __init__(self, table):
        self.table = table

    def item(self, key):
        return self.table.get_item(Key={"id": key}, ConsistentRead=True).get("Item")

    def version(self):
        item = self.item(ACTIVE)
        if item is None:
            raise MissingData("Prepared corridor has not been published")
        return item["version"]

    @staticmethod
    def key(version, name):
        return f"{PREFIX}{version}#{name}"

    def put(self, version, name, payload):
        key = self.key(version, name)
        serialized = json.dumps(payload, allow_nan=False, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        compressed = base64.b64encode(zlib.compress(serialized.encode())).decode("ascii")
        parts = [compressed[i:i + PART_SIZE] for i in range(0, len(compressed), PART_SIZE)]
        if len(parts) > MAX_PARTS:
            raise ValueError(f"Prepared record exceeds shard budget: {name}")
        if len(parts) == 1:
            self.table.put_item(Item={"id": key, "payload": parts[0]})
            return
        for index, part in enumerate(parts):
            self.table.put_item(Item={"id": f"{key}#{index}", "payload": part})
        self.table.put_item(Item={"id": key, "parts": len(parts)})

    def get(self, version, name):
        key = self.key(version, name)
        item = self.item(key)
        if item is None:
            raise MissingData("Prepared record is unavailable")
        if "payload" in item:
            encoded = item["payload"]
        else:
            count = int(item["parts"])
            if not 2 <= count <= MAX_PARTS:
                raise ValueError("Invalid prepared shard count")
            parts = [self.item(f"{key}#{index}") for index in range(count)]
            if any(part is None for part in parts):
                raise MissingData("Incomplete prepared record")
            encoded = "".join(part["payload"] for part in parts)
        return json.loads(zlib.decompress(base64.b64decode(encoded, validate=True)))

    def get_many(self, version, names):
        """Load a bounded set of prepared records with one DynamoDB round trip."""
        by_key = {self.key(version, name): name for name in names}
        if not by_key:
            return {}
        if len(by_key) > 100:
            raise ValueError("Prepared batch has more than 100 keys")
        request = {self.table.name: {"Keys": [{"id": key} for key in by_key], "ConsistentRead": True}}
        result = {}
        for _ in range(3):
            response = self.table.meta.client.batch_get_item(RequestItems=request)
            for item in response["Responses"].get(self.table.name, []):
                name = by_key[item["id"]]
                result[name] = (json.loads(zlib.decompress(base64.b64decode(item["payload"], validate=True)))
                                if "payload" in item else self.get(version, name))
            request = response.get("UnprocessedKeys", {})
            if not request:
                return result
        raise MissingData("Some prepared records could not be read")

    def publish(self, entries):
        source = json.dumps(entries, sort_keys=True, allow_nan=False, separators=(",", ":"))
        version = sha256(source.encode()).hexdigest()[:24]
        for name, payload in sorted(entries.items()):
            self.put(version, name, payload)
        self.table.put_item(Item={"id": ACTIVE, "version": version, "published_at": datetime.now(UTC).isoformat()})
        return version
