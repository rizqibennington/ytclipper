from collections import defaultdict, deque
import json
import os
import threading
import time
import traceback
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.cors import CORSMiddleware

from app.api.router import router as api_router
from app.web.routes import router as pages_router
from app.api.routes.config import do_clean
from app.yt_utils import get_cookies_path

_RATE_LOCK = threading.Lock()
_CLEANUP_STARTED = False
_DAILY_GEMINI_COUNT = [0, ""]  # [count, YYYY-MM-DD]
_DAILY_GEMINI_LIMIT = int(os.environ.get("YTCLIP_GEMINI_DAILY_LIMIT", "200"))
_RATE_BUCKETS: dict[tuple[str, str], deque[float]] = defaultdict(deque)
_RATE_LIMITS: dict[str, tuple[int, int]] = {
    "/api/gemini_suggestions": (8, 60),
    "/api/ai_segments": (6, 60),
    "/api/start": (6, 60),
    "/api/cookies": (10, 60),
}


def _get_allowed_origins() -> list[str]:
    raw = os.environ.get(
        "CORS_ORIGINS",
        "https://ytclip.rizqibennington.com,http://localhost:5000,http://127.0.0.1:5000",
    )
    return [o.strip() for o in raw.split(",") if o.strip() and o.strip() != "*"]


def create_app():
    debug = os.environ.get("DEBUG", "0") == "1"
    app = FastAPI(
        title="YTClipper",
        root_path=os.environ.get("YTCLIPPER_ROOT_PATH", ""),
        docs_url="/docs" if debug else None,
        redoc_url="/redoc" if debug else None,
        openapi_url="/openapi.json" if debug else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_get_allowed_origins(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Admin-Token"],
    )

    @app.middleware("http")
    async def _security_and_rate_limit(request: Request, call_next):
        path = request.url.path
        if request.method in ("POST", "DELETE") and path in _RATE_LIMITS:
            max_req, window_s = _RATE_LIMITS[path]
            forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
            client_ip = forwarded or (request.client.host if request.client else "unknown")
            now = time.monotonic()
            key = (client_ip, path)
            with _RATE_LOCK:
                bucket = _RATE_BUCKETS[key]
                while bucket and now - bucket[0] > window_s:
                    bucket.popleft()
                if len(bucket) >= max_req:
                    return JSONResponse(
                        status_code=429,
                        content={"ok": False, "error": "Terlalu banyak permintaan. Coba lagi sebentar."},
                    )
                bucket.append(now)
                if path == "/api/gemini_suggestions":
                    today = time.strftime("%Y-%m-%d")
                    if _DAILY_GEMINI_COUNT[1] != today:
                        _DAILY_GEMINI_COUNT[0] = 0
                        _DAILY_GEMINI_COUNT[1] = today
                    if _DAILY_GEMINI_COUNT[0] >= _DAILY_GEMINI_LIMIT:
                        return JSONResponse(
                            status_code=429,
                            content={"ok": False, "error": "Kuota harian AI server tercapai. Coba lagi besok atau gunakan API key sendiri."},
                        )
                    _DAILY_GEMINI_COUNT[0] += 1

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    base_dir = Path(__file__).resolve().parent.parent
    static_dir = base_dir / "static"
    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    cookies_path = get_cookies_path()
    if cookies_path:
        print("INFO: Cookies file configured.")
    else:
        print("WARNING: Cookies file NOT found! YouTube requests may fail.")

    @app.exception_handler(StarletteHTTPException)
    async def _http_exc_handler(request, exc):
        msg = str(exc.detail) if exc.detail is not None else "Error"
        return JSONResponse(status_code=int(exc.status_code), content={"ok": False, "error": msg})

    @app.exception_handler(RequestValidationError)
    async def _validation_exc_handler(request, exc):
        return JSONResponse(status_code=422, content={"ok": False, "error": "Request body tidak valid."})

    @app.exception_handler(Exception)
    async def _unhandled_exc_handler(request, exc):
        err_id = uuid.uuid4().hex[:10]
        try:
            log_path = os.environ.get("YTCLIPPER_SERVER_ERROR_LOG") or str(base_dir / "logs" / "server_errors.jsonl")
            log_dir = os.path.dirname(log_path)
            if log_dir:
                os.makedirs(log_dir, exist_ok=True)
            rec = {
                "ts": float(time.time()),
                "id": err_id,
                "method": getattr(request, "method", None),
                "path": str(getattr(getattr(request, "url", None), "path", "")),
                "client": str(getattr(getattr(request, "client", None), "host", "")),
                "err_type": type(exc).__name__,
                "err": str(exc),
                "traceback": traceback.format_exc(limit=30),
            }
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
        except Exception:
            pass
        return JSONResponse(status_code=500, content={"ok": False, "error": f"Internal server error. (ref: {err_id})"})

    global _CLEANUP_STARTED
    if not _CLEANUP_STARTED:
        _CLEANUP_STARTED = True
        def _ttl_cleanup_loop():
            while True:
                time.sleep(900)
                try:
                    do_clean(max_age_seconds=3600)
                except Exception:
                    pass
        threading.Thread(target=_ttl_cleanup_loop, daemon=True).start()

    app.include_router(pages_router)
    app.include_router(api_router)
    return app
