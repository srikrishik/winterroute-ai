from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class Health(BaseModel):
    service: Literal["WinterRoute AI"] = "WinterRoute AI"
    status: Literal["ok", "degraded"]
    environment: Literal["local", "cloud"]
    database: Literal["reachable", "unavailable"]
    checked_at: datetime
