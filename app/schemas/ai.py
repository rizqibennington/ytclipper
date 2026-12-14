from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.base import OkResponse
from app.schemas.heatmap import ScoredSegment, Segment

AllowedFontName = Literal[
    "Arial Black",
    "Montserrat",
    "Impact",
    "Trebuchet MS",
    "Verdana",
    "Comic Sans MS",
    "Segoe UI",
    "Roboto",
]

AllowedWhisperModel = Literal["tiny", "base", "small", "medium", "large-v3"]


class AiSegmentsRequest(BaseModel):
    url: str = Field(min_length=1, max_length=500)
    duration_seconds: int | None = Field(default=None, ge=0, le=86400)
    language: Literal["auto", "id", "en"] = "id"
    whisper_model: AllowedWhisperModel | None = None
    limit: int = Field(default=10, ge=1, le=20)


class AiSegmentsResponse(OkResponse):
    segments: list[ScoredSegment]


class StartJobRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    url: str = Field(min_length=1, max_length=500)
    segments: list[Segment] = Field(min_length=1, max_length=20)
    crop_mode: Literal["default", "fit", "split_left", "split_right", "split_podcast", "podcast_speaker"] = "default"
    use_subtitle: bool = False
    review_subtitles: bool = False
    whisper_model: AllowedWhisperModel | None = None
    subtitle_language: Literal["auto", "id", "en"] | None = None
    subtitle_position: Literal["bottom", "middle", "top"] = "middle"
    subtitle_font_name: AllowedFontName | None = "Arial Black"
    subtitle_font_size: int | None = Field(default=22, ge=12, le=50)
    subtitle_font_color: str | None = Field(default="#FFFFFF", pattern=r"^#([0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})$")
    output_dir: str | None = None
    use_gemini_suggestions: bool = False
    gemini_api_key: str | None = Field(default=None, max_length=256)


class StartJobResponse(OkResponse):
    job_id: str
    estimated_bytes: int


class GeminiSuggestionRequest(BaseModel):
    text: str = Field(min_length=1, max_length=15_000)
    gemini_api_key: str | None = Field(default=None, max_length=256)


class ClipMetadata(BaseModel):
    model_config = ConfigDict(extra="allow")


class GeminiSuggestionResponse(OkResponse):
    data: ClipMetadata
