from datetime import UTC, datetime

from app.services.provider import freshness
from app.services.segmentation import segment_route
from app.services.weather import sampling_id


def route_records(corridor, routes):
    listings, weather_keys, records = [], {}, {}
    provenance = {k: v for k, v in routes.items() if k != "data"}
    for route in routes["data"]["routes"]:
        split = segment_route(route, corridor.segment_length_m)
        route_id = route["id"]
        for segment in split["segments"]:
            weather_id = sampling_id(segment["weather_coordinate"])
            segment["weather_id"] = weather_id
            weather_keys[segment["id"]] = {
                "id": weather_id, "requested_coordinate": segment["weather_coordinate"],
            }
        records[f"route#{route_id}"] = route
        records[f"segments#{route_id}"] = split
        listings.append({key: route[key] for key in ("id", "distance_m", "duration_s")} | {
            "segment_count": len(split["segments"]), "reconciliation": split["reconciliation"],
        })
    return records | {
        "routes": {**provenance, "routes": listings,
                   "alternative_available": routes["data"]["alternative_available"]},
        "weather-index": weather_keys,
    }


def with_freshness(record, *, now=None):
    if not record.get("retrieved_at"):
        return record
    now = now or datetime.now(UTC)
    status = freshness(record["retrieved_at"], record["ttl_s"], record["stale_limit_s"], now)
    if record.get("freshness") == "stale" and status == "fresh":
        status = "stale"
    result = {**record, "freshness": status}
    if "hourly" in result:
        last_valid = datetime.fromisoformat(result["hourly"]["time"][-1])
        if now > last_valid or status == "unavailable":
            return {k: v for k, v in result.items() if k not in ("hourly", "current")} | {
                "freshness": "unavailable", "reason": "snapshot_expired",
                "last_forecast_at": last_valid.isoformat()}
    return result
