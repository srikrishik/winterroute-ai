from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.corridor import Shipment, Vehicle


class EditableVehicle(Vehicle):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    type: str = Field(min_length=1, max_length=80)
    capacity_kg: int = Field(gt=0, le=100000, strict=True)
    available_after_min: int = Field(ge=0, le=10080, strict=True)


class EditableShipment(Shipment):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    weight_kg: int = Field(gt=0, le=100000, strict=True)
    delivery_target_min: int = Field(gt=0, le=10080, strict=True)


class LogisticsEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expected_revision: int = Field(ge=0, strict=True)
    vehicles: list[EditableVehicle] = Field(max_length=12)
    shipments: list[EditableShipment] = Field(max_length=32)

    @model_validator(mode="after")
    def distinct_ids(self):
        keys = [row.id for row in [*self.vehicles, *self.shipments]]
        if len(keys) != len(set(keys)):
            raise ValueError("Vehicle and shipment IDs must be unique")
        return self
