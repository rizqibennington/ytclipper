import hmac
import os
from fastapi import APIRouter, Header, HTTPException
from app.schemas.cookies import (
    CookiesStatusResponse,
    UploadCookiesRequest,
    UploadCookiesResponse,
)
from app.schemas.base import OkResponse
from app.yt_utils import delete_cookies, get_cookies_status, save_cookies

router = APIRouter(prefix="/cookies", tags=["Cookies"])


def _require_admin_token(x_admin_token: str | None) -> None:
    expected = str(os.environ.get("YTCLIP_ADMIN_TOKEN") or "").strip()
    if not expected:
        raise HTTPException(
            status_code=403,
            detail="Pengelolaan cookies via web dinonaktifkan untuk keamanan. Atur YTCLIP_ADMIN_TOKEN di server untuk mengaktifkannya.",
        )
    provided = str(x_admin_token or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail="Token admin tidak valid.")


@router.get("", response_model=CookiesStatusResponse)
def get_status():
    status = get_cookies_status()
    return {"ok": True, "status": status}


@router.post("", response_model=UploadCookiesResponse)
def upload_cookies(
    data: UploadCookiesRequest,
    x_admin_token: str | None = Header(default=None),
):
    _require_admin_token(x_admin_token)
    content = str(data.cookies or "").strip()
    if not content:
        raise HTTPException(status_code=400, detail="Isi file cookies tidak boleh kosong.")

    lines = [line.strip() for line in content.splitlines() if line.strip() and not line.strip().startswith("#")]
    if not lines:
        raise HTTPException(
            status_code=400,
            detail="File cookies tidak memiliki baris data cookie yang valid (format Netscape HTTP Cookie File diperlukan).",
        )

    try:
        save_cookies(content)
        status = get_cookies_status()
        return {
            "ok": True,
            "message": f"Cookies berhasil disimpan ({status['line_count']} baris cookie).",
            "status": status,
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        raise HTTPException(status_code=500, detail="Gagal menyimpan cookies.")


@router.delete("", response_model=OkResponse)
def remove_cookies(x_admin_token: str | None = Header(default=None)):
    _require_admin_token(x_admin_token)
    try:
        delete_cookies()
        return {"ok": True}
    except Exception:
        raise HTTPException(status_code=500, detail="Gagal menghapus cookies.")
