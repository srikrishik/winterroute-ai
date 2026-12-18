from math import fsum

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from typing import Annotated, Literal

from app.models.corridor import Coordinate
from app.services.provider import ProviderError, json_key, public_endpoint

OSRM_URL = "https://routing.openstreetmap.de/routed-car/route/v1/driving"
ATTRIBUTION = {
    "provider": "FOSSGIS / OSRM",
    "attribution": "© OpenStreetMap contributors",
    "licence": "https://www.openstreetmap.org/copyright",
    "fix_map": "https://www.openstreetmap.org/fixthemap",
    "profile": "general car",
}
Nonnegative = Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True)]
Positive = Annotated[float, Field(gt=0, allow_inf_nan=False, strict=True)]


class EdgeAnnotations(BaseModel):
    distance: list[Nonnegative]
    duration: list[Nonnegative]


class Leg(BaseModel):
    annotation: EdgeAnnotations


class Geometry(BaseModel):
    type: Literal["LineString"]
    coordinates: list[Coordinate] = Field(min_length=2)


class RawRoute(BaseModel):
    geometry: Geometry
    legs: list[Leg] = Field(min_length=1)
    distance: Positive
    duration: Positive


class Waypoint(BaseModel):
    location: Coordinate
    distance: Nonnegative
    name: str


class RoutingResponse(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    code: Literal["Ok"]
    routes: list[RawRoute] = Field(min_length=1)
    waypoints: list[Waypoint] = Field(min_length=2, max_length=2)


def parse_routes(payload, origin, destination):
    try:
        response = RoutingResponse.model_validate(payload)
    except ValidationError as exc:
        raise ProviderError("OSRM returned an unsuccessful or malformed route") from exc
    for requested, snapped in zip((origin, destination), response.waypoints, strict=True):
        if max(abs(a - b) for a, b in zip(requested, snapped.location)) > 0.1:
            raise ProviderError("OSRM waypoint does not match the requested coordinate")
    routes = {}
    for route in response.routes:
        coords = route.geometry.coordinates
        if coords[0] != response.waypoints[0].location or coords[-1] != response.waypoints[-1].location:
            raise ProviderError("OSRM geometry is inconsistent with snapped waypoints")
        distances = [d for leg in route.legs for d in leg.annotation.distance]
        durations = [d for leg in route.legs for d in leg.annotation.duration]
        if len(distances) != len(coords) - 1 or len(durations) != len(distances):
            raise ProviderError("OSRM edge annotations do not align with geometry")
        for measured, total in ((fsum(distances), route.distance), (fsum(durations), route.duration)):
            if not measured or abs(measured - total) > max(1, total * 0.05):
                raise ProviderError("OSRM edge totals are inconsistent with route totals")
        route_id = f"route-{json_key(coords)[:20]}"
        routes.setdefault(route_id, {
            "id": route_id,
            "geometry": route.geometry.model_dump(mode="json"),
            "distance_m": route.distance,
            "duration_s": route.duration,
            "raw_edge_distances_m": distances,
            "raw_edge_durations_s": durations,
            "waypoints": [w.model_dump(mode="json") for w in response.waypoints],
        })
    return {"routes": list(routes.values()), "alternative_available": len(routes) > 1}


def get_routes(provider, origin, destination, *, endpoint=OSRM_URL, ttl=86400, stale_limit=604800, offline=False):
    coordinates = ";".join(f"{lon:.6f},{lat:.6f}" for lon, lat in (origin, destination))
    raw = provider.fetch(
        f"{public_endpoint(endpoint)}/{coordinates}",
        {"alternatives": "true", "steps": "false", "geometries": "geojson", "overview": "full",
         "annotations": "distance,duration", "generate_hints": "false"},
        lambda body: parse_routes(body, origin, destination),
        ttl=ttl, stale_limit=stale_limit, offline=offline,
    )
    return raw | {"attribution": ATTRIBUTION | {"endpoint": endpoint}, "ttl_s": ttl, "stale_limit_s": stale_limit}
