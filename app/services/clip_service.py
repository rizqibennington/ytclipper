import os
import re
import uuid
from pathlib import Path

from app.clipper import estimate_total_size_bytes
from app.config_store import (
    default_output_dir,
    get_effective_gemini_api_key,
    load_config,
    save_config,
)
from app.core_constants import MAX_DURATION
from app.jobs import append_job_log, create_job, start_job
from app.subtitle_ai import ALLOWED_WHISPER_MODELS, get_whisper_model
from app.yt_utils import extract_youtube_video_id, normalize_youtube_url

_ALLOWED_FONTS = {
    "Arial Black",
    "Montserrat",
    "Impact",
    "Trebuchet MS",
    "Verdana",
    "Comic Sans MS",
    "Segoe UI",
    "Roboto",
}
_HEX_COLOR_RE = re.compile(r"^#([0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})$")


def _get_url(data):
    raw_url = (data or {}).get("url", "")
    video_id = extract_youtube_video_id(raw_url)
    if not video_id:
        raise ValueError("Link YouTube tidak valid.")
    return normalize_youtube_url(raw_url)


def _parse_segments(segments):
    cleaned = []
    enabled_segments = []
    total_sec = 0
    warnings = []

    raw_list = list(segments or [])[:20]
    for raw in raw_list:
        if not isinstance(raw, dict):
            continue
        try:
            enabled = bool(raw.get("enabled", True))
            start = float(raw.get("start", 0) or 0)
            end = float(raw.get("end", 0) or 0)
        except Exception:
            continue
        s = {"enabled": enabled, "start": start, "end": end}
        cleaned.append(s)
        if enabled:
            enabled_segments.append(s)

    if not enabled_segments:
        raise ValueError("Pilih minimal 1 segmen.")

    for s in enabled_segments:
        if s["start"] < 0 or s["end"] < 0:
            raise ValueError("Durasi tidak boleh negatif.")
        if s["end"] <= s["start"]:
            raise ValueError("End harus lebih besar dari Start.")
        dur = float(s["end"] - s["start"])
        if dur > float(MAX_DURATION):
            new_end = float(s["start"]) + float(MAX_DURATION)
            warnings.append(
                {
                    "type": "trim",
                    "start": float(s["start"]),
                    "end_before": float(s["end"]),
                    "end_after": float(new_end),
                    "limit_s": int(MAX_DURATION),
                }
            )
            s["end"] = new_end
            dur = float(s["end"] - s["start"])
        total_sec += int(max(0, dur))

    return cleaned, enabled_segments, total_sec, warnings


def _safe_job_output_dir(job_id: str) -> str:
    root = Path(default_output_dir()).resolve()
    target = (root / job_id).resolve()
    if not target.is_relative_to(root):
        raise ValueError("Folder output tidak valid.")
    return str(target)


def start_clip_job(data):
    data = data or {}

    # Validate URL and segments BEFORE creating any directories or modifying state
    url = _get_url(data)
    cleaned, enabled_segments, total_sec, warnings = _parse_segments(data.get("segments", []))

    crop_mode = str(data.get("crop_mode", "default")).strip() or "default"
    if crop_mode not in ("default", "fit", "split_left", "split_right", "split_podcast", "podcast_speaker"):
        crop_mode = "default"

    use_subtitle = bool(data.get("use_subtitle", False))
    whisper_model = str(data.get("whisper_model", get_whisper_model())).strip() or get_whisper_model()
    if whisper_model not in ALLOWED_WHISPER_MODELS:
        raise ValueError("Model Whisper tidak valid.")

    subtitle_language = data.get("subtitle_language")
    if subtitle_language is None or str(subtitle_language).strip() == "":
        try:
            subtitle_language = str((load_config() or {}).get("subtitle_language") or "id")
        except Exception:
            subtitle_language = "id"
    subtitle_language = str(subtitle_language).strip().lower() or "id"
    if subtitle_language not in ("auto", "id", "en"):
        subtitle_language = "id"

    subtitle_position = str(data.get("subtitle_position", "middle")).strip().lower() or "middle"
    if subtitle_position not in ("bottom", "middle", "top"):
        subtitle_position = "middle"

    raw_font = str(data.get("subtitle_font_name", "Arial Black")).strip() or "Arial Black"
    subtitle_font_name = raw_font if raw_font in _ALLOWED_FONTS else "Arial Black"
    try:
        subtitle_font_size = int(data.get("subtitle_font_size", 22))
        subtitle_font_size = max(12, min(50, subtitle_font_size))
    except Exception:
        subtitle_font_size = 22

    raw_color = str(data.get("subtitle_font_color", "#FFFFFF")).strip().upper() or "#FFFFFF"
    subtitle_font_color = raw_color if _HEX_COLOR_RE.match(raw_color) else "#FFFFFF"

    job_id = uuid.uuid4().hex
    output_dir = _safe_job_output_dir(job_id)
    try:
        os.makedirs(output_dir, exist_ok=True)
    except Exception:
        raise ValueError("Folder output server tidak dapat dibuat.")

    est_bytes = estimate_total_size_bytes(total_sec)
    create_job(job_id, output_dir=output_dir)

    if warnings:
        append_job_log(job_id, "\n⏱️ Standar durasi: maksimal 03:00 (180 detik) per klip.\n")
        for w in warnings[:80]:
            try:
                append_job_log(
                    job_id,
                    f"⚠️ Durasi segmen melebihi batas, auto-trim end {w.get('end_before')} → {w.get('end_after')} (limit {w.get('limit_s')}s)\n",
                )
            except Exception:
                continue

    use_gemini_suggestions = bool(data.get("use_gemini_suggestions", False))
    gemini_api_key = None
    if use_gemini_suggestions:
        gemini_api_key = get_effective_gemini_api_key(data.get("gemini_api_key"))

    payload = {
        "url": url,
        "segments": cleaned,
        "crop_mode": crop_mode,
        "use_subtitle": use_subtitle,
        "review_subtitles": use_subtitle and bool(data.get("review_subtitles")),
        "whisper_model": whisper_model,
        "subtitle_language": subtitle_language,
        "subtitle_position": subtitle_position,
        "subtitle_font_name": subtitle_font_name,
        "subtitle_font_size": subtitle_font_size,
        "subtitle_font_color": subtitle_font_color,
        "output_dir": output_dir,
        "apply_padding": False,
        "total_clips": len(enabled_segments),
        "gemini_api_key": gemini_api_key,
    }

    start_job(job_id, payload)

    cfg = load_config()
    cfg["crop_mode"] = crop_mode
    cfg["use_subtitle"] = use_subtitle
    cfg["whisper_model"] = whisper_model
    cfg["subtitle_language"] = subtitle_language
    cfg["subtitle_position"] = subtitle_position
    cfg["subtitle_font_name"] = subtitle_font_name
    cfg["subtitle_font_size"] = subtitle_font_size
    cfg["subtitle_font_color"] = subtitle_font_color
    cfg["use_gemini_suggestions"] = use_gemini_suggestions
    save_config(cfg)

    return {"ok": True, "job_id": job_id, "estimated_bytes": est_bytes}


def normalize_output_dir(path: str) -> str:
    root = Path(default_output_dir()).resolve()
    raw = str(path or "").strip()
    if not raw:
        return str(root)
    candidate = Path(raw).resolve()
    if candidate.is_relative_to(root):
        return str(candidate)
    return str(root)


def inspect_output_dir(path: str) -> dict:
    root = Path(default_output_dir()).resolve()
    p = Path(normalize_output_dir(path)).resolve()
    if not p.is_relative_to(root) or not p.is_dir():
        return {"ok": False, "path": None, "error": "Folder output tidak ditemukan."}
    return {"ok": True, "path": None, "error": None}


def open_output_folder(job_id):
    raise ValueError("Fitur buka folder lokal dinonaktifkan di mode server.")
