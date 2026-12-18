"""Configurable decision-support heuristics for hourly weather."""

from math import isfinite
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

Reduction = Annotated[float, Field(ge=0, lt=1, allow_inf_nan=False)]
Threshold = Annotated[float, Field(ge=0, allow_inf_nan=False)]
LEVELS = ("Low", "Moderate", "High", "Severe")
FIELDS = ("visibility", "weather_code", "precipitation", "wind_speed_10m", "wind_gusts_10m")


class RiskRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    visibility_reductions: tuple[Reduction, Reduction, Reduction, Reduction, Reduction] = (0, .1, .2, .35, .5)
    fog_code_reduction: Reduction = .1
    strong_weather_reduction: Reduction = .2
    extreme_weather_reduction: Reduction = .35
    precipitation_moderate_mm: Threshold = 5
    precipitation_high_mm: Threshold = 15
    wind_moderate_kmh: Threshold = 45
    wind_high_kmh: Threshold = 65
    gust_moderate_kmh: Threshold = 60
    gust_high_kmh: Threshold = 85

    @model_validator(mode="after")
    def check_order(self):
        for lower, upper in (
            (self.precipitation_moderate_mm, self.precipitation_high_mm),
            (self.wind_moderate_kmh, self.wind_high_kmh), (self.gust_moderate_kmh, self.gust_high_kmh),
        ):
            if not 0 < lower < upper:
                raise ValueError("Weather thresholds must be positive and increasing")
        if tuple(sorted(self.visibility_reductions)) != self.visibility_reductions:
            raise ValueError("Visibility reductions must be non-decreasing")
        if self.visibility_reductions[0] != 0:
            raise ValueError("Visibility at or above 1000 m must have no visibility reduction")
        return self


WMO_CODES = {0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77,
             80, 81, 82, 85, 86, 95, 96, 99}


def valid_value(name, value):
    if type(value) not in (int, float) or not isfinite(value) or value < 0:
        return None
    if name == "weather_code" and value not in WMO_CODES:
        return None
    return value


def assess(weather, rules):
    sample = {key: valid_value(key, weather.get(key)) for key in FIELDS}
    evidence = []
    visibility = sample["visibility"]
    visibility_category = "unknown"
    if visibility is not None:
        band = 0 if visibility >= 1000 else 1 if visibility >= 500 else 2 if visibility >= 200 else 3 if visibility >= 50 else 4
        visibility_category = ("at_least_1000_m", "500_to_999_m", "200_to_499_m",
                               "50_to_199_m", "below_50_m")[band]
        evidence.append((min(band, 3), rules.visibility_reductions[band], "visibility"))

    code = sample["weather_code"]
    if code in (45, 48):
        evidence.append((1, rules.fog_code_reduction, "forecast_fog_code"))
    if code in (56, 57, 66, 67, 96, 99):
        evidence.append((3, rules.extreme_weather_reduction, "freezing_precipitation_or_hail_thunderstorm"))
    if code in (65, 75, 82, 86, 95):
        evidence.append((2, rules.strong_weather_reduction, "heavy_precipitation_or_thunderstorm"))

    for key, moderate, high in (
        ("precipitation", rules.precipitation_moderate_mm, rules.precipitation_high_mm),
        ("wind_speed_10m", rules.wind_moderate_kmh, rules.wind_high_kmh),
        ("wind_gusts_10m", rules.gust_moderate_kmh, rules.gust_high_kmh),
    ):
        value = sample[key]
        if value is not None and value >= moderate:
            evidence.append((2, rules.strong_weather_reduction, key) if value >= high else (1, rules.fog_code_reduction, key))

    missing = [key for key, value in sample.items() if value is None]
    rank = max((rank for rank, _, _ in evidence), default=0)
    # A known hazard can still be shown without visibility. Its reduction is
    # conditional and requires review before any operational adoption.
    risk = "Unknown" if rank == 0 and missing else LEVELS[rank]
    visibility_only = risk == "Unknown" and visibility is not None and weather.get("data_type") == "modeled_historical"
    return {
        "risk": risk, "visibility_category": visibility_category, "inputs": sample, "missing": missing,
        "incomplete_data": bool(missing),
        "reduction": max(rate for _, rate, _ in evidence) if risk != "Unknown" or visibility_only else None,
        "conditional_assumption": "Visibility-only historical simulation" if visibility_only else None,
        "hazards": [name for rank, _, name in evidence if rank > 0],
        "review": risk in {"Unknown", "Severe"} or visibility is None or weather.get("freshness") == "stale",
    }
