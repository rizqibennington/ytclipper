from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.ai import AllowedFontName, AllowedWhisperModel


class ConfigResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    output_dir: str | None = None
    output_mode: str | None = None
    crop_mode: str | None = None
    use_subtitle: bool | None = None
    whisper_model: str | None = None
    subtitle_language: str | None = None
    subtitle_position: str | None = None
    subtitle_font_name: str | None = None
    subtitle_font_size: int | None = None
    subtitle_font_color: str | None = None
    preview_seconds: int | None = None
    deps_verbose: bool | None = None
    has_gemini_key: bool | None = None
    use_gemini_suggestions: bool | None = None


class ConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    output_mode: Literal["default"] | None = None
    crop_mode: Literal["default", "fit", "split_left", "split_right", "split_podcast", "podcast_speaker"] | None = None
    crop_preview: bool | None = None
    use_subtitle: bool | None = None
    whisper_model: AllowedWhisperModel | None = None
    subtitle_language: Literal["auto", "id", "en"] | None = None
    subtitle_position: Literal["bottom", "middle", "top"] | None = None
    subtitle_font_name: AllowedFontName | None = None
    subtitle_font_size: int | None = Field(default=None, ge=12, le=50)
    subtitle_font_color: str | None = Field(default=None, pattern=r"^#([0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})$")
    preview_seconds: int | None = Field(default=None, ge=5, le=180)
    deps_verbose: bool | None = None
    use_gemini_suggestions: bool | None = None
    gemini_api_key: str | None = Field(default=None, max_length=256)
