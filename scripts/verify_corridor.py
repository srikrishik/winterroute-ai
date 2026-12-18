"""Smoke-test the published corridor through the real SAM HTTP API."""

import argparse
from math import fsum, isclose
from time import perf_counter
from urllib.parse import urlencode, urlsplit

import httpx


def verify(base_url, *, require_forecast=False):
    with httpx.Client(base_url=base_url, timeout=30, trust_env=False) as client:
        def get(path):
            start = perf_counter()
            response = client.get(path)
            print(f"{response.status_code} {path} {perf_counter() - start:.3f}s {len(response.content)} bytes")
            response.raise_for_status()
            return response.json()

        assert get("/health")["status"] == "ok"
        corridor_response = get("/data/corridor")
        version = corridor_response["snapshot_version"]

        def read(path):
            response = get(path)
            assert response["snapshot_version"] == version
            return response["data"]

        corridor = corridor_response["data"]
        routes = read("/data/routes")
        print("corridor:", corridor["id"], "routes:", len(routes["routes"]), "source:", routes["source"])
        assert routes["alternative_available"] == (len(routes["routes"]) > 1)
        for listing in routes["routes"]:
            key = listing["id"]
            route = read(f"/data/routes/{key}")
            split = read(f"/data/routes/{key}/segments")
            segments = split["segments"]
            assert len(segments) == listing["segment_count"]
            assert len(route["geometry"]["coordinates"]) == len(route["raw_edge_distances_m"]) + 1
            assert isclose(fsum(s["distance_m"] for s in segments), route["distance_m"], rel_tol=0, abs_tol=1e-6)
            assert isclose(fsum(s["duration_s"] for s in segments), route["duration_s"], rel_tol=0, abs_tol=1e-6)
            assert all(a["end"] == b["start"] for a, b in zip(segments, segments[1:]))
            segment_id = segments[0]["id"]
            weather = read(f"/data/weather/{segment_id}")
            assert weather["segment_id"] == segment_id
            if weather["freshness"] == "unavailable":
                print("forecast unavailable:", weather.get("reason"))
                assert not require_forecast, "Live forecast was required"
            else:
                hourly = weather["hourly"]
                assert len(hourly["time"]) == len(hourly["visibility"])
                assert weather["current"]["data_type"] == "modelled_current"
                print("forecast samples:", len(hourly["time"]), "freshness:", weather["freshness"])
        history = read("/data/history")
        assert len(history["stations"]) == len(corridor["stations"])
        for station in history["stations"]:
            coverage = station["coverage"]
            assert coverage["observed_hours"] + coverage["missing_hours"] == coverage["expected_hours"]
        print("historical station-hours:", sum(station["coverage"]["observed_hours"] for station in history["stations"]))
        logistics = read("/data/logistics?" + urlencode({"planning_start": "2026-12-18T08:00:00+05:30"}))
        assert logistics["data_type"] == "simulated"
        assert len(logistics["vehicles"]) > 0 and len(logistics["shipments"]) > 0
        assert logistics["planning_start"] == "2026-12-18T02:30:00+00:00"
        assert client.get("/data/logistics", params={"planning_start": "2026-12-18T08:00"}).status_code == 400
        assert client.get("/data/routes/invalid").status_code == 400
        print("snapshot:", version)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:3000")
    parser.add_argument("--require-forecast", action="store_true")
    args = parser.parse_args()
    if urlsplit(args.base_url).hostname not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("This smoke test targets a loopback API")
    verify(args.base_url, require_forecast=args.require_forecast)


if __name__ == "__main__":
    main()
