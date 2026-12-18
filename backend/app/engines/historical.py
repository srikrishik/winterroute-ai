"""Station-hour summaries and support-aware geographic context."""

from collections import Counter, defaultdict
from datetime import datetime
from math import hypot, cos, radians

REPLAY_DAY = "2022-12-24"
REPLAY_MAX_AGE_HOURS = 2
HOTSPOT_RADIUS_KM = 35
REPLAY_RADIUS_KM = 45


def support(observed, expected, *, high=.8, moderate=.4, minimum=30):
    if not observed:
        return "Unknown"
    if observed >= minimum and expected:
        if observed / expected >= high:
            return "High"
        if observed / expected >= moderate:
            return "Moderate"
    return "Low"


def station_hour_bins(reports):
    bins = {}
    for record in reports:
        timestamp = datetime.fromisoformat(record["time"])
        hour = timestamp.replace(minute=0, second=0, microsecond=0)
        entry = bins.setdefault(hour, {"visibility": None, "weather": {}})
        visibility = record["measurements"]["visibility"]
        if visibility["status"] == "accepted":
            candidate = {
                "visibility_m": visibility["value"], "codes": visibility, "reported_at": record["time"],
                "source_uri": record["source_uri"],
                "wind_speed": record["measurements"].get("wind_speed"),
                "wind_gust": record["measurements"].get("wind_gust"),
            }
            rank = (visibility["value"], timestamp, record["source_uri"])
            if entry["visibility"] is None or rank < entry["rank"]:
                entry.update(visibility=candidate, rank=rank)
        for weather in record["present_weather"]:
            key = (weather["field"], weather["code"], weather["status"], weather["class"], weather["source"])
            entry["weather"].setdefault(key, weather)
    return bins


def statistics(bins, expected):
    visibility, fog_count, interpretable = [], 0, 0
    for interval in bins:
        if interval["visibility"] is not None:
            visibility.append(interval["visibility"]["visibility_m"])
        accepted = {w["class"] for w in interval["weather"].values()
                    if w["status"] == "accepted" and w["class"] != "unknown"}
        interpretable += bool(accepted)
        fog_count += "fog_at_station" in accepted
    low, very_low = sum(v < 1000 for v in visibility), sum(v < 200 for v in visibility)
    observed = len(visibility)
    return {
        "expected_hours": expected, "observed_hours": observed, "missing_hours": expected - observed,
        "coverage": observed / expected if expected else 0,
        "support": support(observed, expected),
        "below_1000_count": low, "below_200_count": very_low,
        "below_1000_frequency": low / observed if observed else None,
        "below_200_frequency": very_low / observed if observed else None,
        "interpretable_weather_hours": interpretable, "fog_hours": fog_count,
        "fog_frequency": fog_count / interpretable if interpretable else None,
        "fog_support": support(interpretable, expected),
    }


def season_key(hour):
    year = hour.year if hour.month == 12 else hour.year - 1
    return f"{year}–{(year + 1) % 100:02d}"


def summarize_station(bins, expected_hours):
    hourly, monthly, seasonal, season_hours = (defaultdict(list) for _ in range(4))
    expected_hour, expected_month, expected_season, expected_season_hours = (Counter() for _ in range(4))
    for hour in expected_hours:
        expected_hour[hour.hour] += 1
        expected_month[hour.strftime("%Y-%m")] += 1
        expected_season[season_key(hour)] += 1
        expected_season_hours[(season_key(hour), hour.hour)] += 1
        if hour in bins:
            row = bins[hour]
            hourly[hour.hour].append(row)
            monthly[hour.strftime("%Y-%m")].append(row)
            seasonal[season_key(hour)].append(row)
            season_hours[(season_key(hour), hour.hour)].append(row)
    return {
        "overall": statistics(bins.values(), len(expected_hours)),
        "utc_hours": {str(h): statistics(hourly[h], n) for h, n in sorted(expected_hour.items())},
        "months": {m: statistics(monthly[m], n) for m, n in sorted(expected_month.items())},
        "winters": {s: statistics(seasonal[s], n) for s, n in sorted(expected_season.items())},
        "winter_utc_hours": {
            season: {str(h): statistics(season_hours[(season, h)], expected_season_hours[(season, h)])
                     for h in range(24)}
            for season in sorted(expected_season)
        },
    }


def distance_km(a, b):
    # Regional station-to-point approximation, sufficient for the documented radii.
    lon_delta = (a[0] - b[0] + 180) % 360 - 180
    return 6371.0088 * hypot(radians(lon_delta) * cos(radians((a[1] + b[1]) / 2)),
                             radians(a[1] - b[1]))


def nearby_history(coordinate, stations, hour, winter=None, radius_km=HOTSPOT_RADIUS_KM):
    candidates = []
    for station in stations:
        km = distance_km(coordinate, station["coordinate"])
        bins = station["utc_hours"] if winter is None else station["winter_utc_hours"].get(winter, {})
        entry = bins.get(str(hour), {})
        if km <= radius_km and entry.get("support") in {"High", "Moderate"}:
            candidates.append((km, station["id"], entry))
    if not candidates:
        return {"support": "Unknown", "below_1000_frequency": None}
    km, station_id, values = min(candidates)
    return {**values, "station_id": station_id, "distance_km": round(km, 2),
            "data_type": "inferred_from_nearby_station"}
