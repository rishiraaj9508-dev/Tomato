from datetime import UTC, datetime
from pydantic import BaseModel, Field, field_validator


class RiderLocationUpdateRequest(BaseModel):
    lat: float = Field(ge=-90.0, le=90.0)
    lng: float = Field(ge=-180.0, le=180.0)
    timestamp: datetime | None = None

    @field_validator("timestamp")
    @classmethod
    def _ensure_tz_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class RiderLocationResponse(BaseModel):
    rider_id: int
    lat: float
    lng: float
    timestamp: datetime
    online: bool = True
