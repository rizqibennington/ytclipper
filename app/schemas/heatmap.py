from typing import Any

from pydantic import BaseModel, Field

from app.schemas.base import OkResponse


class HeatmapRequest(BaseModel):
    url: str = Field(min_length=1, max_length=500)
    duration_seconds: int | None = Field(default=None, ge=0, le=86400)
    debug: bool = False


class Segment(BaseModel):
    enabled: bool = True
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(ge=0, allow_inf_nan=False)


class ScoredSegment(Segment):
    score: float | None = Field(default=None, allow_inf_nan=False)


class HeatmapResponse(OkResponse):
    segments: list[ScoredSegment]
    _meta: dict[str, Any] | None = None
