"""Split road edges at cumulative network distances."""

from bisect import bisect_right
from itertools import accumulate
from math import ceil, fsum, isfinite

from app.services.provider import json_key


def interpolate(a, b, fraction):
    # Follow the shorter longitude direction for edges crossing the date line.
    lon_delta = (b[0] - a[0] + 180) % 360 - 180
    lon = (a[0] + fraction * lon_delta + 180) % 360 - 180
    return [lon, a[1] + fraction * (b[1] - a[1])]


def segment_route(route, length_m=10000):
    if not isfinite(length_m) or length_m <= 0:
        raise ValueError("Segment length must be positive")
    points = route["geometry"]["coordinates"]
    raw_distances = route["raw_edge_distances_m"]
    raw_durations = route["raw_edge_durations_s"]
    distance, duration = route["distance_m"], route["duration_s"]
    distance_scale = distance / fsum(raw_distances)
    duration_scale = duration / fsum(raw_durations)
    distances = [d * distance_scale for d in raw_distances]
    offsets = list(accumulate(distances, initial=0.0))
    offsets[-1] = distance
    segments = []
    count = ceil(distance / length_m)
    duration_so_far = 0.0

    def point_at(offset):
        if offset <= 0:
            return points[0]
        if offset >= distance:
            return points[-1]
        idx = bisect_right(offsets, offset) - 1
        return interpolate(points[idx], points[idx + 1], (offset - offsets[idx]) / distances[idx])

    for index in range(count):
        start = index * length_m
        end = min(distance, (index + 1) * length_m)
        a, b = point_at(start), point_at(end)
        midpoint = point_at((start + end) / 2)
        vertices = [a, *(point for offset, point in zip(offsets, points) if start < offset < end), b]
        seconds = []
        for left, right, raw_d, raw_t in zip(offsets[:-1], offsets[1:], distances, raw_durations, strict=True):
            if raw_d:
                overlap = max(0.0, min(end, right) - max(start, left))
                seconds.append(raw_t * duration_scale * overlap / raw_d)
            elif start <= left < end or left == end == distance:
                seconds.append(raw_t * duration_scale)
        segment_duration = duration - duration_so_far if index == count - 1 else fsum(seconds)
        segment_id = json_key([route["id"], length_m, index])[:20]
        segments.append({
            "id": f"segment-{segment_id}", "route_id": route["id"], "index": index,
            "start": a, "midpoint": midpoint, "end": b,
            "geometry": {"type": "LineString", "coordinates": vertices},
            "distance_m": end - start, "duration_s": segment_duration,
            "cumulative_distance_m": end, "cumulative_duration_s": duration_so_far + segment_duration,
            "weather_coordinate": midpoint,
        })
        duration_so_far += segment_duration
    return {
        "route_id": route["id"], "segments": segments,
        "reconciliation": {
            "raw_distance_m": fsum(raw_distances), "raw_duration_s": fsum(raw_durations),
            "distance_scale": distance_scale, "duration_scale": duration_scale,
        },
    }
