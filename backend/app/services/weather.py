from datetime import UTC, datetime, timedelta
from math import isfinite

from pydantic import TypeAdapter, ValidationError

from app.models.corridor import Coordinate
from app.services.provider import ProviderError, json_key, public_endpoint

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
UNITS = {
    "temperature_2m": "°C", "relative_humidity_2m": "%", "dew_point_2m": "°C",
    "visibility": "m", "weather_code": "wmo code", "precipitation": "mm",
    "wind_speed_10m": "km/h", "wind_gusts_10m": "km/h",
}
ATTRIBUTION = {"provider": "Open-Meteo", "attribution": "Weather data by Open-Meteo",
               "licence": "https://creativecommons.org/licenses/by/4.0/"}
coordinates = TypeAdapter(Coordinate)


def sampling_point(coord):
    lon, lat = coordinates.validate_python(coord)
    return round(lon, 5) or 0.0, round(lat, 5) or 0.0


def sampling_id(point):
    return f"weather-{json_key(sampling_point(point))[:20]}"


def utc_time(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() not in (None, timedelta(0)):
        raise ValueError("Expected UTC timestamp")
    return parsed.replace(tzinfo=UTC)


def measurement(key, value):
    if value is None:
        return None
    if type(value) not in (float, int) or not isfinite(value):
        raise ValueError("Expected a finite number or null")
    if key not in ("temperature_2m", "dew_point_2m") and value < 0:
        raise ValueError("Negative unsigned weather measurement")
    if key == "relative_humidity_2m" and value > 100:
        raise ValueError("Humidity outside valid range")
    if key == "weather_code" and (value != int(value) or value > 99):
        raise ValueError("Invalid weather code")
    return value


def parse_location(body, point, hours, *, capture=False):
    if body["utc_offset_seconds"] != 0 or body.get("error"):
        raise ValueError("Open-Meteo must return UTC")
    grid = coordinates.validate_python((body["longitude"], body["latitude"]))
    if max(abs(a - b) for a, b in zip(grid, point)) > 0.25:
        raise ValueError("Weather grid is inconsistent with the requested location")
    hourly = body["hourly"]
    timestamps = [utc_time(t) for t in hourly["time"]]
    if len(timestamps) != hours or any(
        time.minute or time.second or time.microsecond for time in timestamps
    ) or any(b - a != timedelta(hours=1) for a, b in zip(timestamps, timestamps[1:])):
        raise ValueError("Unexpected hourly time axis")
    current = body["current"]
    current_time = utc_time(current["time"])
    if body["hourly_units"]["time"] != "iso8601" or body["current_units"]["time"] != "iso8601":
        raise ValueError("Unexpected timestamp format")
    if not timestamps[0] - timedelta(hours=1) <= current_time <= timestamps[-1] + timedelta(hours=1):
        raise ValueError("Current conditions timestamp is outside the forecast range")
    hourly_values, current_values, missing = {}, {}, {}
    for key, unit in UNITS.items():
        values = hourly[key]
        if body["hourly_units"].get(key) != unit or not isinstance(values, list) or len(values) != hours:
            raise ValueError("Unexpected hourly unit or array length")
        hourly_values[key] = [measurement(key, value) for value in values]
        if capture and key not in current:
            current_values[key] = None
        else:
            if body["current_units"].get(key) != unit:
                raise ValueError("Unexpected current unit")
            current_values[key] = measurement(key, current[key])
        missing[key] = sum(value is None for value in hourly_values[key])
    return {
        "id": sampling_id(point), "requested_coordinate": point, "grid_coordinate": grid,
        "units": UNITS, "hourly": {"data_type": "forecast", "time": [t.isoformat() for t in timestamps],
                                  **hourly_values},
        "current": {"data_type": "modelled_current", "time": current_time.isoformat(), **current_values},
        "hourly_missing_counts": missing,
    }


def parse_forecast(payload, points, hours, *, capture=False):
    bodies = payload if isinstance(payload, list) else [payload]
    if len(bodies) != len(points):
        raise ProviderError("Open-Meteo location count mismatch")
    try:
        return [parse_location(body, point, hours, capture=capture)
                for point, body in zip(points, bodies, strict=True)]
    except (ValueError, KeyError, TypeError, ValidationError, OverflowError) as exc:
        raise ProviderError("Malformed Open-Meteo response") from exc


def get_forecasts(provider, points, *, days=3, endpoint=WEATHER_URL, ttl=1800, stale_limit=21600):
    if not 1 <= days <= 7:
        raise ValueError("Forecast horizon must be 1–7 days")
    points = sorted({sampling_point(point) for point in points})
    outcomes = {}
    for index in range(0, len(points), 50):
        group = points[index:index + 50]
        fields = ",".join(UNITS)
        params = {
            "latitude": ",".join(f"{p[1]:.5f}" for p in group),
            "longitude": ",".join(f"{p[0]:.5f}" for p in group),
            "current": fields, "hourly": fields, "forecast_days": days,
            "timezone": "GMT", "temperature_unit": "celsius",
            "wind_speed_unit": "kmh", "precipitation_unit": "mm",
        }
        try:
            record = provider.fetch(public_endpoint(endpoint), params,
                                    lambda body: parse_forecast(body, group, days * 24),
                                    ttl=ttl, stale_limit=stale_limit)
        except ProviderError:
            for point in group:
                outcomes[sampling_id(point)] = {"requested_coordinate": point,
                                                "freshness": "unavailable", "reason": "provider_unavailable"}
            continue
        for item in record["data"]:
            outcomes[item["id"]] = {
                **item, "retrieved_at": record["retrieved_at"], "source": record["source"],
                "freshness": record["freshness"], "ttl_s": ttl, "stale_limit_s": stale_limit,
                "attribution": ATTRIBUTION | {"endpoint": endpoint},
            }
    return outcomes
