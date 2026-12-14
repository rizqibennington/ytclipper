import json
import os
from pathlib import Path


def default_output_dir() -> str:
    base = Path(os.path.expanduser("~")).resolve() / "Videos" / "ClipAI"
    return str(base)


def config_path() -> str:
    return os.path.join(os.path.expanduser("~"), ".ytclipper_web.json")


def get_effective_gemini_api_key(explicit_key: str | None = None) -> str | None:
    if explicit_key and str(explicit_key).strip():
        return str(explicit_key).strip()
    stored = load_stored_config()
    stored_key = str(stored.get("gemini_api_key") or "").strip()
    if stored_key:
        return stored_key
    env_key = str(os.environ.get("GEMINI_API_KEY") or "").strip()
    return env_key or None


def load_stored_config() -> dict:
    try:
        with open(config_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def load_config() -> dict:
    data = load_stored_config()
    # Never expose or force-save arbitrary output_dir; always pin to server output root
    data["output_dir"] = default_output_dir()
    data["output_mode"] = "default"
    return data


def save_config(data: dict) -> None:
    if not isinstance(data, dict):
        return
    sanitized = dict(data)
    # Never persist environment GEMINI_API_KEY to disk
    env_key = os.environ.get("GEMINI_API_KEY")
    if env_key and sanitized.get("gemini_api_key") == env_key:
        sanitized.pop("gemini_api_key", None)
    # Always pin output_dir to server-controlled default_output_dir
    sanitized["output_dir"] = default_output_dir()
    sanitized["output_mode"] = "default"
    path = config_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(sanitized, f, ensure_ascii=False, indent=2)
    except Exception:
        return
