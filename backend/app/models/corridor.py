from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, model_validator

Longitude = Annotated[float, Field(ge=-180, le=180, strict=True)]
Latitude = Annotated[float, Field(ge=-90, le=90, strict=True)]
Coordinate = tuple[Longitude, Latitude]
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")]


class Place(BaseModel):
    name: str = Field(min_length=1)
    coordinate: Coordinate


class Hub(Place):
    id: Identifier


class Vehicle(BaseModel):
    id: Identifier
    type: str = Field(min_length=1)
    capacity_kg: int = Field(gt=0, strict=True)
    available_after_min: int = Field(ge=0, strict=True)


class Shipment(BaseModel):
    id: Identifier
    weight_kg: int = Field(gt=0, strict=True)
    priority: Literal["low", "medium", "high"]
    delivery_target_min: int = Field(gt=0, strict=True)
    delivery_deadline_min: int | None = Field(default=None, gt=0, le=10080, strict=True)


def as_utc(timestamp: datetime) -> datetime:
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("Planning start must include a UTC offset")
    return timestamp.astimezone(UTC)


PlanningStart = Annotated[datetime, AfterValidator(as_utc)]


class Corridor(BaseModel):
    id: Identifier
    name: str = Field(min_length=1)
    segment_length_m: float = Field(ge=1000, le=50000)
    stations: list[Identifier] = Field(min_length=1)
    hub: Hub
    destination: Place
    vehicles: list[Vehicle] = Field(min_length=1)
    shipments: list[Shipment] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_configuration(self):
        ids = [self.hub.id, *(v.id for v in self.vehicles), *(s.id for s in self.shipments)]
        if len(ids) != len(set(ids)) or len(self.stations) != len(set(self.stations)):
            raise ValueError("Identifiers must be unique")
        if self.hub.coordinate == self.destination.coordinate:
            raise ValueError("Corridor endpoints must differ")
        return self

    def logistics(self) -> dict:
        return {
            "data_type": "simulated",
            "hub": self.hub.model_dump(mode="json"),
            "destination": self.destination.model_dump(mode="json"),
            "vehicles": [v.model_dump(mode="json") for v in self.vehicles],
            "shipments": [s.model_dump(mode="json", exclude_none=True) for s in self.shipments],
            "capacity_constraint": "hard",
            "delivery_target_constraint": "soft",
            "total_capacity_kg": sum(v.capacity_kg for v in self.vehicles),
            "total_demand_kg": sum(s.weight_kg for s in self.shipments),
        }


def schedule_logistics(data: dict, start: datetime | None) -> dict:
    if start is None:
        return data
    return {
        **data,
        "planning_start": start.isoformat(),
        "vehicles": [
            {**item, "available_at": (start + timedelta(minutes=item["available_after_min"])).isoformat()}
            for item in data["vehicles"]
        ],
        "shipments": [
            {**item, "target_at": (start + timedelta(minutes=item["delivery_target_min"])).isoformat(), **(
                {"deadline_at": (start + timedelta(minutes=item["delivery_deadline_min"])).isoformat()}
                if item.get("delivery_deadline_min") is not None else {}
            )}
            for item in data["shipments"]
        ],
    }
