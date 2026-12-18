"""Consume baseline-equivalent travel across hourly weather intervals."""

from datetime import timedelta
from math import isfinite

from app.engines.risk import assess


def adjusted_duration(baseline, reduction):
    if not isfinite(baseline) or baseline < 0 or not isfinite(reduction) or not 0 <= reduction < 1:
        raise ValueError("Invalid duration or reduction")
    return baseline / (1 - reduction)


def hour_floor(timestamp):
    return timestamp.replace(minute=0, second=0, microsecond=0)


def evaluate_route(route, depart, weather_at, rules, *, historical_context=None, detail=False):
    current = depart
    high, severe, unknown_elapsed, adverse = 0., 0., 0., 0.
    incomplete, blocked, review = False, False, False
    traversed_baseline = 0.
    rows = []
    hazards, missing_inputs = set(), set()
    for segment in route["segments"]:
        remaining = segment["duration_s"]
        if blocked:
            break
        entry = current
        intervals = []
        while remaining > 1e-6:
            hour = hour_floor(current)
            sample = weather_at(segment, hour)
            risk = assess(sample, rules)
            hazards.update(risk["hazards"])
            missing_inputs.update(risk["missing"])
            incomplete |= risk["incomplete_data"]
            review |= risk["review"]
            factor = risk["reduction"]
            explanation = {}
            if detail:
                explanation = {
                    **risk, "entry_utc": current.isoformat(), "weather_hour_utc": hour.isoformat(),
                    "weather_source": {k: v for k, v in sample.items() if k not in risk["inputs"]},
                    "history": historical_context(segment, hour) if historical_context else None,
                }
            if factor is None:
                blocked = True
                if detail:
                    intervals.append(explanation | {"exit_utc": None, "elapsed_s": None})
                break
            boundary = hour + timedelta(hours=1)
            available = (boundary - current).total_seconds()
            elapsed = min(adjusted_duration(remaining, factor), available)
            consumed = elapsed * (1 - factor)
            current = min(boundary, current + timedelta(seconds=elapsed))
            remaining -= consumed
            traversed_baseline += consumed
            high += elapsed if risk["risk"] == "High" else 0
            severe += elapsed if risk["risk"] == "Severe" else 0
            unknown_elapsed += elapsed if risk["risk"] == "Unknown" or risk["inputs"]["visibility"] is None else 0
            adverse += elapsed if risk["risk"] in {"Moderate", "High", "Severe"} else 0
            if detail:
                intervals.append(explanation | {"exit_utc": current.isoformat(), "elapsed_s": elapsed})
        if detail:
            rows.append({
                "segment_id": segment["id"], "geometry": segment["geometry"],
                "baseline_s": segment["duration_s"], "distance_m": segment["distance_m"],
                "entry_utc": entry.isoformat(), "exit_utc": None if blocked else current.isoformat(),
                "intervals": intervals,
            })
    travel = None if blocked else (current - depart).total_seconds()
    result = {
        "route_id": route["route_id"], "distance_m": route["distance_m"], "baseline_s": route["duration_s"],
        "departure_utc": depart.isoformat(), "arrival_utc": None if blocked else current.isoformat(),
        "travel_s": travel, "weather_delay_s": None if blocked else travel - route["duration_s"],
        "eta_status": "incomplete" if blocked else "conditional" if review or incomplete else "estimated",
        "review_required": review, "incomplete_data": incomplete,
        "hazards": sorted(hazards), "missing_inputs": sorted(missing_inputs),
        "exposure": {"high_s": high, "severe_s": severe, "adverse_s": adverse,
                     "unknown_traversal_s": unknown_elapsed,
                     "unknown_untraversed_baseline_s": max(0, route["duration_s"] - traversed_baseline) if blocked else 0},
    }
    if detail:
        result["segments"] = rows + [
            {
                "segment_id": segment["id"], "geometry": segment["geometry"],
                "baseline_s": segment["duration_s"], "distance_m": segment["distance_m"],
                "entry_utc": None, "exit_utc": None, "intervals": [],
                "assessment": "Unknown", "reason": "unresolved_upstream_eta",
            }
            for segment in route["segments"][len(rows):]
        ]
    return result
