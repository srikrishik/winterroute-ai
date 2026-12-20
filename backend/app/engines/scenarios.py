"""Build weather lookups and optional in-memory disruptions."""

from copy import deepcopy
from datetime import datetime, timedelta
from functools import cache

from app.engines.historical import REPLAY_RADIUS_KM, REPLAY_MAX_AGE_HOURS, distance_km
from app.services.corridor_data import with_freshness


def live_weather(records, now):
    index = {}

    @cache
    def hour_offsets(stamps):
        return {datetime.fromisoformat(stamp): offset for offset, stamp in enumerate(stamps)}

    for key, raw in records.items():
        item = with_freshness(raw, now=now)
        hourly = item.get("hourly")
        if not hourly:
            continue
        values = {name: series for name, series in hourly.items() if name not in ("time", "data_type")}
        provenance = {k: item.get(k) for k in ("source", "freshness", "retrieved_at", "grid_coordinate",
                                               "requested_coordinate", "attribution")}
        retrieved = datetime.fromisoformat(item["retrieved_at"])
        provenance["fresh_until"] = (retrieved + timedelta(seconds=item["ttl_s"])).isoformat()
        provenance["expires_at"] = min(
            retrieved + timedelta(seconds=item["stale_limit_s"]), datetime.fromisoformat(hourly["time"][-1]),
        ).isoformat()
        index[key] = (hour_offsets(tuple(hourly["time"])), provenance, values)

    @cache
    def sample(key, hour):
        record = index.get(key)
        if record is not None:
            offsets, provenance, values = record
            if hour in offsets:
                offset = offsets[hour]
                return {**provenance, "data_type": "forecast", **{name: series[offset] for name, series in values.items()}}
        return {"data_type": "unavailable", "freshness": "unavailable"}

    def lookup(segment, hour):
        return sample(segment["weather_id"], hour)

    return lookup


def historical_weather(bundle):
    observations = bundle["replay_observations"]
    stations = {s["id"]: s["coordinate"] for s in bundle["stations"]}

    def lookup(segment, hour):
        if hour.date().isoformat() != bundle["replay_day"]:
            return {"data_type": "unavailable", "reason": "outside_replay_day"}
        eligible = []
        for station, coord in stations.items():
            km = distance_km(segment["weather_coordinate"], coord)
            if km > REPLAY_RADIUS_KM:
                continue
            for lag in range(REPLAY_MAX_AGE_HOURS + 1):
                if hour.hour < lag:
                    break
                entry = observations[station].get(str(hour.hour - lag))
                if entry and entry["visibility"] is not None:
                    eligible.append((lag, km, station, entry))
                    break
        if not eligible:
            return {"data_type": "unavailable", "reason": "no_nearby_station_hour"}
        lag, km, station, entry = min(eligible, key=lambda item: item[:3])
        vis = entry["visibility"]

        def wind(name):
            raw = vis.get(name) or {}
            return raw.get("value") if raw.get("status") == "accepted" else None

        fog = any(w["status"] == "accepted" and w["class"] == "fog_at_station" for w in entry["present_weather"])
        return {
            "data_type": "modeled_historical", "source": "NOAA GHCNh",
            "station_id": station, "distance_km": round(km, 2),
            "source_hour_utc": (hour - timedelta(hours=lag)).isoformat(), "age_hours": lag,
            "observed_at": vis["reported_at"], "visibility": vis["visibility_m"],
            "weather_code": 45 if fog else None, "wind_speed_10m": wind("wind_speed"),
            "wind_gusts_10m": wind("wind_gust"), "precipitation": None,
            "reported_station_fog": fog, "source_uri": vis["source_uri"],
        }

    return lookup


def hypothetical(request, routes, logistics):
    mode = request.scenario
    plan = deepcopy(logistics)
    blocked = set()
    if mode == "primary_route_disruption":
        primary = min(routes, key=lambda r: (r["duration_s"], r["route_id"]))
        blocked.add(primary["route_id"])
    if mode == "unavailable_vehicle" and plan["vehicles"]:
        plan["vehicles"].pop()
    if mode == "insufficient_capacity":
        for vehicle in plan["vehicles"]:
            vehicle["capacity_kg"] = max(1, vehicle["capacity_kg"] // 2)
    if mode == "missed_targets":
        for shipment in plan["shipments"]:
            shipment["delivery_target_min"] = 60

    def lookup(segment, hour):
        if mode == "missing_forecasts":
            return {"data_type": "hypothetical", "scenario": mode}
        deteriorated = mode == "deterioration" and hour >= request.planning_start + timedelta(hours=1)
        # The same corridor-wide rule applies to overlapping sections.
        return {
            "visibility": 125 if deteriorated else 3500, "weather_code": 45 if deteriorated else 0,
            "precipitation": 0, "wind_speed_10m": 12, "wind_gusts_10m": 18,
            "data_type": "hypothetical", "scenario": mode,
        }

    return lookup, blocked, plan
