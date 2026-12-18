"""Bounded requests and a local snapshot cache for the operator refresh command."""

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import time
from urllib.parse import urlsplit

import httpx


class ProviderError(RuntimeError):
    pass


def public_endpoint(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Provider endpoint must use HTTPS without credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("Provider endpoint must not contain a query or fragment")
    return url.rstrip("/")


def json_key(value) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(payload.encode()).hexdigest()


def age_seconds(timestamp: str, now: datetime) -> float:
    return max(0.0, (now - datetime.fromisoformat(timestamp)).total_seconds())


def freshness(timestamp, ttl, stale_limit, now):
    age = age_seconds(timestamp, now)
    return "fresh" if age <= ttl else "stale" if age <= stale_limit else "unavailable"


def retry_delay(value, now):
    if not value:
        return 0.0
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            return max(0.0, (parsedate_to_datetime(value) - now).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return 0.0


class ProviderClient:
    def __init__(self, client, cache: Path, *, min_interval=1.05, attempts=2, max_wait=8,
                 clock=lambda: datetime.now(UTC), monotonic=time.monotonic, sleep=time.sleep):
        self.client, self.cache = client, cache
        self.clock, self.monotonic, self.sleep = clock, monotonic, sleep
        self.min_interval, self.attempts, self.max_wait = min_interval, attempts, max_wait
        self.next_request = {}

    def fetch(self, url, params, parse, *, ttl, stale_limit, offline=False):
        key = json_key([url, params])
        path = self.cache / f"{key}.json"
        saved = None
        if path.exists():
            try:
                saved = json.loads(path.read_text())
                saved["data"] = parse(saved["raw"])
                saved["freshness"] = freshness(saved["retrieved_at"], ttl, stale_limit, self.clock())
            except (OSError, KeyError, TypeError, ValueError, ProviderError):
                saved = None
        if saved and saved["freshness"] == "fresh":
            return self.result(saved, "cache")
        if not offline:
            try:
                raw = self.request(url, params)
                result = {"raw": raw, "retrieved_at": self.clock().isoformat(), "data": parse(raw)}
            except (ProviderError, ValueError) as exc:
                if not saved or saved["freshness"] != "stale":
                    raise ProviderError("Provider response unavailable") from exc
            else:
                self.cache.mkdir(parents=True, exist_ok=True)
                with NamedTemporaryFile(mode="w", dir=self.cache, delete=False) as temp:
                    json.dump({k: result[k] for k in ("raw", "retrieved_at")}, temp, allow_nan=False)
                Path(temp.name).replace(path)
                return self.result({**result, "freshness": "fresh"}, "live")
        if saved and saved["freshness"] == "stale":
            return self.result(saved, "cache")
        raise ProviderError("No usable snapshot")

    @staticmethod
    def result(record, source):
        return {key: record[key] for key in ("data", "retrieved_at", "freshness")} | {"source": source}

    def request(self, url, params):
        origin = urlsplit(url).netloc
        for attempt in range(self.attempts):
            wait = self.next_request.get(origin, 0) - self.monotonic()
            if wait > self.max_wait:
                raise ProviderError("Provider requested a longer cooldown")
            if wait > 0:
                self.sleep(wait)
            self.next_request[origin] = self.monotonic() + self.min_interval
            backoff = 0.5 * 2**attempt
            try:
                response = self.client.get(url, params=params)
                if response.is_success:
                    return response.json()
                if response.status_code not in (429, 500, 502, 503, 504):
                    raise ProviderError(f"Provider HTTP {response.status_code}")
                backoff = max(backoff, retry_delay(response.headers.get("Retry-After"), self.clock()))
            except httpx.TransportError:
                pass
            self.next_request[origin] = max(self.next_request[origin], self.monotonic() + backoff)
        raise ProviderError("Provider request retries exhausted")
