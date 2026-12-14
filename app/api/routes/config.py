import hmac
import os
import shutil
import time
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Header

from app.config_store import (
    default_output_dir,
    get_effective_gemini_api_key,
    load_config,
    save_config,
)
from app.schemas import ConfigResponse, ConfigUpdateRequest, OkResponse


router = APIRouter()


def _is_valid_admin(x_admin_token: str | None) -> bool:
    expected = str(os.environ.get("YTCLIP_ADMIN_TOKEN") or "").strip()
    provided = str(x_admin_token or "").strip()
    return bool(expected and provided and hmac.compare_digest(provided, expected))


@router.get("/config", response_model=ConfigResponse)
def get_config():
    cfg = load_config()
    cfg["output_dir"] = ""
    cfg["output_mode"] = "default"
    cfg.setdefault("preview_seconds", 30)
    cfg.setdefault("subtitle_position", "middle")
    cfg.setdefault("subtitle_language", "id")
    cfg.setdefault("deps_verbose", False)
    cfg.setdefault("use_gemini_suggestions", False)

    cfg["has_gemini_key"] = bool(get_effective_gemini_api_key())
    cfg.pop("gemini_api_key", None)
    return cfg


@router.post("/config", response_model=OkResponse)
def set_config(
    data: ConfigUpdateRequest,
    x_admin_token: str | None = Header(default=None),
):
    # Public visitors store preferences in browser localStorage; only admin may mutate global server config
    if not _is_valid_admin(x_admin_token):
        return {"ok": True}

    cfg = load_config()
    patch = data.model_dump(exclude_unset=True)
    if "gemini_api_key" in patch and not patch.get("gemini_api_key"):
        patch.pop("gemini_api_key", None)
    patch.pop("output_dir", None)
    for k, v in patch.items():
        cfg[k] = v
    save_config(cfg)
    return {"ok": True}


def do_clean(max_age_seconds: int = 3600):
    root = Path(default_output_dir()).resolve()
    if not root.is_dir():
        return
    now = time.time()
    for entry in root.iterdir():
        try:
            resolved = entry.resolve()
            if not resolved.is_relative_to(root):
                continue
            mtime = resolved.stat().st_mtime
            if now - mtime < max_age_seconds:
                continue
            if resolved.is_dir():
                shutil.rmtree(resolved, ignore_errors=True)
            elif resolved.is_file() and resolved.suffix.lower() in (".mp4", ".srt", ".txt"):
                resolved.unlink(missing_ok=True)
        except Exception:
            pass


@router.post("/clean", response_model=OkResponse)
def clean_outputs(background_tasks: BackgroundTasks):
    background_tasks.add_task(do_clean)
    return {"ok": True}
