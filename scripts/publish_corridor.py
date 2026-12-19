"""Prepare and publish one corridor to the localhost DynamoDB table."""

from argparse import ArgumentParser
from datetime import UTC, datetime
import fcntl
import json
from math import cos, hypot, radians
from pathlib import Path

import httpx

from app.engines.risk import FIELDS, valid_value
from app.models.corridor import Corridor
from app.repositories.database import HOST_URL, local_table
from app.repositories.phase2 import MissingData, PreparedData
from app.services.corridor_data import route_records, with_freshness
from app.services.provider import ProviderClient, ProviderError
from app.services.routing import ATTRIBUTION as ROUTING_ATTRIBUTION, OSRM_URL, get_routes, parse_routes
from app.services.weather import ATTRIBUTION as WEATHER_ATTRIBUTION, WEATHER_URL, get_forecasts, parse_forecast

if __package__:
    from .prepare_intelligence import prepare as prepare_intelligence
else:
    from prepare_intelligence import prepare as prepare_intelligence

USER_AGENT = "WinterRoute-AI/0.2 (https://github.com/srikrishik/winterroute-ai)"


class RefreshUnavailable(RuntimeError):
    pass


def capture_time(path):
    # Supplied snapshots preserve the mtime at which the response was saved.
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()


def distance_to_geometry(station, geometry):
    lon, lat = station
    scale = cos(radians(lat))
    offsets = [(radians(x - lon) * scale, radians(y - lat)) for x, y in geometry]
    closest = float("inf")
    for (ax, ay), (bx, by) in zip(offsets, offsets[1:]):
        dx, dy = bx - ax, by - ay
        norm = dx * dx + dy * dy
        fraction = min(1, max(0, -(ax * dx + ay * dy) / norm)) if norm else 0
        closest = min(closest, hypot(ax + fraction * dx, ay + fraction * dy))
    return round(6371008.8 * closest)


def prepare_records(corridor, route_response, history, forecast, weather_capture):
    prepared = route_records(corridor, route_response)
    points = [value["requested_coordinate"] for value in prepared["weather-index"].values()]
    prepared.update({
        "corridor": {
            **corridor.model_dump(mode="json", exclude={"shipments", "vehicles"}),
            "data_type": "demonstration_configuration",
            "coordinate_order": "longitude,latitude", "segment_length_m": corridor.segment_length_m,
        },
        "logistics": corridor.logistics(),
    })
    station_metadata = [station for station in history["stations"] if station["station_id"] in corridor.stations]
    if {s["station_id"] for s in station_metadata} != set(corridor.stations):
        raise ValueError("Historical preparation did not include all configured stations")
    prepared["history"] = {**history, "stations": [
        {
            **station,
            "approximate_route_distances_m": {
                route["id"]: distance_to_geometry(station["station_coordinate"], route["geometry"]["coordinates"])
                for route in route_response["data"]["routes"]
            },
        }
        for station in station_metadata
    ]}
    weather_records = forecast(points)
    prepared.update({f"forecast#{key}": data for key, data in weather_records.items()})
    if weather_capture is not None:
        prepared["weather-capture"] = weather_capture
    return prepared


def read_weather_capture(file, destination):
    raw = json.loads(file.read_text())
    weather = parse_forecast(raw, [destination], len(raw["hourly"]["time"]), capture=True)[0]
    return {**weather, "retrieved_at": capture_time(file), "attribution": WEATHER_ATTRIBUTION,
            "source": "manual_capture", "freshness": "historical_capture"}


def usable_forecast(record, now):
    hourly = with_freshness(record, now=now).get("hourly", {})
    current_hour = now.replace(minute=0, second=0, microsecond=0)
    return any(
        datetime.fromisoformat(stamp) >= current_hour
        and any(valid_value(field, hourly[field][index]) is not None for field in FIELDS if field in hourly)
        for index, stamp in enumerate(hourly.get("time", []))
    )


def publish_snapshot(store, records, history_bundle, *, live, now):
    """Publish a complete version or leave the prior pointer untouched."""
    try:
        active = store.version()
    except MissingData:
        active = None
    locations = {f"forecast#{item['id']}": item["requested_coordinate"]
                 for item in records["weather-index"].values()}
    forecast_records = {key: records.get(key, {"requested_coordinate": point, "freshness": "unavailable",
                                               "reason": "forecast_not_prepared"})
                        for key, point in locations.items()}
    available = {key for key, record in forecast_records.items() if usable_forecast(record, now)}
    if live and not available:
        raise RefreshUnavailable("No usable weather refresh. Existing publication unchanged.")

    if active and (not live or len(available) < len(locations)):
        prior_index = store.get(active, "weather-index")
        prior_keys = {f"forecast#{item['id']}" for item in prior_index.values()}
        keys = prior_keys & (locations.keys() - available) if live else prior_keys
        for key in sorted(keys):
            try:
                cached = with_freshness(store.get(active, key), now=now)
            except MissingData:
                continue
            if not usable_forecast(cached, now):
                continue
            if not live:
                raise RefreshUnavailable("Usable weather is already published. Existing publication unchanged.")
            forecast_records[key] = {**cached, "source": "cache"}

    complete = {**records, **forecast_records, "intelligence-history": history_bundle()}
    return store.publish(complete), complete


def main():
    args_parser = ArgumentParser(description=__doc__)
    args_parser.add_argument("--config", type=Path, default=Path("data/samples/delhi-ambala.json"))
    args_parser.add_argument("--history", type=Path, default=Path("data/processed/historical-coverage.json"))
    args_parser.add_argument("--capture-routes", type=Path)
    args_parser.add_argument("--capture-weather", type=Path)
    args_parser.add_argument("--live", action="store_true", help="Fetch from OSRM and Open-Meteo")
    args_parser.add_argument("--osrm-endpoint", default=OSRM_URL)
    args_parser.add_argument("--weather-endpoint", default=WEATHER_URL)
    args_parser.add_argument("--days", type=int, default=3)
    args_parser.add_argument("--route-ttl", type=int, default=86400)
    args_parser.add_argument("--route-max-age", type=int, default=604800)
    args_parser.add_argument("--weather-ttl", type=int, default=1800)
    args_parser.add_argument("--weather-max-age", type=int, default=21600)
    args = args_parser.parse_args()
    if not args.live and args.capture_routes is None:
        args_parser.error("Pass --live or --capture-routes")
    if not (0 < args.route_ttl <= args.route_max_age and 0 < args.weather_ttl <= args.weather_max_age):
        args_parser.error("TTL must be positive and no larger than the maximum age")
    if not 1 <= args.days <= 7:
        args_parser.error("--days must be 1–7")
    corridor = Corridor.model_validate_json(args.config.read_text())
    origin, destination = corridor.hub.coordinate, corridor.destination.coordinate
    history = json.loads(args.history.read_text())
    archive = read_weather_capture(args.capture_weather, destination) if args.capture_weather else None
    root = Path("data/cache")
    root.mkdir(parents=True, exist_ok=True)
    with (root / "refresh.lock").open("a") as lock, httpx.Client(
        timeout=httpx.Timeout(8, connect=4), headers={"User-Agent": USER_AGENT},
        follow_redirects=False, trust_env=False,
    ) as client:
        fcntl.flock(lock, fcntl.LOCK_EX)
        provider = ProviderClient(client, root / "http")
        route_response = None
        if args.live:
            try:
                route_response = get_routes(provider, origin, destination, endpoint=args.osrm_endpoint,
                                            ttl=args.route_ttl, stale_limit=args.route_max_age)
            except ProviderError:
                if args.capture_routes is None:
                    raise SystemExit("Routes unavailable. Existing publication unchanged.") from None
        if route_response is None:
            route_response = {
                "data": parse_routes(json.loads(args.capture_routes.read_text()), origin, destination),
                "attribution": ROUTING_ATTRIBUTION | {"endpoint": OSRM_URL},
                "retrieved_at": capture_time(args.capture_routes), "source": "manual_capture",
                "freshness": "stale", "ttl_s": args.route_ttl, "stale_limit_s": args.route_max_age,
            }

        def weather(points):
            if not args.live:
                return {}
            return get_forecasts(provider, points, days=args.days, endpoint=args.weather_endpoint,
                                 ttl=args.weather_ttl, stale_limit=args.weather_max_age)

        records = prepare_records(corridor, route_response, history, weather, archive)
        store = PreparedData(local_table(HOST_URL, read_timeout=20))
        try:
            version, records = publish_snapshot(
                store, records,
                lambda: prepare_intelligence(args.history.parent, corridor.stations, metadata=history),
                live=args.live, now=datetime.now(UTC),
            )
        except RefreshUnavailable as exc:
            raise SystemExit(str(exc)) from None
        print(f"Published {corridor.id} ({version}), {len(records)} records")
        for route in records["routes"]["routes"]:
            print(route["id"], route["distance_m"], route["duration_s"], route["segment_count"],
                  route["reconciliation"])
        forecasts = [data for key, data in records.items() if key.startswith("forecast#")]
        now = datetime.now(UTC)
        available = [with_freshness(item, now=now) for item in forecasts if usable_forecast(item, now)]
        print("Routing source:", route_response["source"])
        print(f"Forecast locations: {len(available)}/{len(forecasts)} available, "
              f"{len({tuple(item['grid_coordinate']) for item in available})} distinct returned grid points")
        if available:
            print("Forecast hours per location:", sorted({len(item["hourly"]["time"]) for item in available}))
            print("Forecast sources:", sorted({item["source"] for item in available}))
            print("Forecast missing hourly visibility values:",
                  sum(x["hourly_missing_counts"]["visibility"] for x in available))


if __name__ == "__main__":
    main()
