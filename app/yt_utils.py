import http.cookiejar
import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

DEFAULT_COOKIES_PATH = "/data/cookies.txt"
MAX_COOKIES_BYTES = 262_144
_YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_ALLOWED_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}


def extract_youtube_video_id(url: str) -> str | None:
    u = str(url or "").strip()
    if not u:
        return None

    # Allow bare 11-char video ID only if it does not start with '-' (prevents yt-dlp flag injection)
    if _YOUTUBE_ID_RE.match(u) and not u.startswith("-"):
        return u

    try:
        parsed = urlparse(u)
    except Exception:
        return None

    if parsed.scheme not in ("http", "https"):
        return None

    host = (parsed.hostname or "").lower()
    if host not in _ALLOWED_YOUTUBE_HOSTS:
        return None

    video_id = None
    if host in ("youtu.be", "www.youtu.be"):
        parts = [p for p in parsed.path.split("/") if p]
        if parts:
            video_id = parts[0]
    else:
        qs = parse_qs(parsed.query)
        if "v" in qs and qs["v"]:
            video_id = qs["v"][0]
        else:
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live", "v"):
                video_id = parts[1]

    if video_id and _YOUTUBE_ID_RE.match(video_id):
        return video_id
    return None


def normalize_youtube_url(url: str) -> str:
    video_id = extract_youtube_video_id(url)
    if not video_id:
        return ""
    return f"https://youtu.be/{video_id}"


def get_cookies_target_path() -> str:
    """Tentukan lokasi file cookies yang tepat untuk ditulis."""
    env_path = os.environ.get("YTCLIPPER_COOKIES_PATH")
    if env_path:
        return env_path

    if os.path.isdir("/data") and os.access("/data", os.W_OK):
        return DEFAULT_COOKIES_PATH

    base_dir = Path(__file__).resolve().parent.parent
    data_dir = base_dir / "data"
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        return str(data_dir / "cookies.txt")
    except Exception:
        pass

    return str(base_dir / "cookies.txt")


def get_cookies_path():
    env_path = os.environ.get("YTCLIPPER_COOKIES_PATH")
    if env_path and os.path.isfile(env_path):
        return env_path
    if os.path.isfile(DEFAULT_COOKIES_PATH):
        return DEFAULT_COOKIES_PATH

    base_dir = Path(__file__).resolve().parent.parent
    candidate_data = base_dir / "data" / "cookies.txt"
    if candidate_data.is_file():
        return str(candidate_data)

    candidate_root = base_dir / "cookies.txt"
    if candidate_root.is_file():
        return str(candidate_root)

    if os.path.isfile("cookies.txt"):
        return "cookies.txt"
    return None


def get_cookies_status() -> dict:
    path = get_cookies_path()
    if not path or not os.path.isfile(path):
        return {
            "installed": False,
            "path": None,
            "size_bytes": 0,
            "line_count": 0,
            "has_youtube_cookies": False,
            "error": None,
        }
    try:
        size = os.path.getsize(path)
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            lines = [l.strip() for l in f if l.strip() and not l.startswith("#")]
            has_yt = any("youtube.com" in l or ".google.com" in l for l in lines)
        return {
            "installed": True,
            "path": "configured",
            "size_bytes": size,
            "line_count": len(lines),
            "has_youtube_cookies": has_yt,
            "error": None,
        }
    except Exception:
        return {
            "installed": True,
            "path": "configured",
            "size_bytes": 0,
            "line_count": 0,
            "has_youtube_cookies": False,
            "error": "Tidak dapat membaca file cookies.",
        }


def save_cookies(content: str) -> str:
    content = str(content or "").strip()
    if not content:
        raise ValueError("Konten cookies kosong.")
    encoded = (content + "\n").encode("utf-8")
    if len(encoded) > MAX_COOKIES_BYTES:
        raise ValueError("Ukuran file cookies terlalu besar (maksimal 256 KB).")
    target = get_cookies_target_path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(encoded)
    return "configured"


def delete_cookies() -> bool:
    path = get_cookies_path()
    if path and os.path.isfile(path):
        try:
            os.remove(path)
            return True
        except Exception:
            return False
    return False


def get_yt_dlp_cookies_args():
    legacy_tmp = os.path.join(tempfile.gettempdir(), "ytclipper_cookies.txt")
    if os.path.exists(legacy_tmp):
        try:
            os.remove(legacy_tmp)
        except Exception:
            pass

    path = get_cookies_path()
    if path:
        try:
            private_dir = os.path.join(tempfile.gettempdir(), f"ytclipper_cookies_{os.getuid()}")
            os.makedirs(private_dir, mode=0o700, exist_ok=True)
            os.chmod(private_dir, 0o700)
            tmp = os.path.join(private_dir, "cookies.txt")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as dst, open(path, "rb") as src:
                shutil.copyfileobj(src, dst)
            return ["--cookies", tmp]
        except Exception:
            return ["--cookies", path]
    browser = str(os.environ.get("YTCLIPPER_COOKIES_FROM_BROWSER") or "").strip()
    if browser:
        return ["--cookies-from-browser", browser]
    return []


def get_yt_dlp_proxy_args():
    proxy = (
        os.environ.get("YTCLIPPER_PROXY")
        or os.environ.get("HTTPS_PROXY")
        or os.environ.get("HTTP_PROXY")
    )
    if proxy and str(proxy).strip():
        return ["--proxy", str(proxy).strip()]
    return []


def load_cookies_into_session(session):
    path = get_cookies_path()
    if not path:
        return
    try:
        cj = http.cookiejar.MozillaCookieJar(path)
        cj.load(ignore_discard=True, ignore_expires=True)
        session.cookies.update(cj)
    except Exception:
        pass
