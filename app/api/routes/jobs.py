import os
import tempfile
import zipfile
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.responses import FileResponse, StreamingResponse

from app.config_store import default_output_dir
from app.jobs import cancel_job, get_job, submit_subtitle_review
from app.schemas import JobStatusResponse, StartJobRequest, StartJobResponse
from app.schemas.jobs import SubtitleReviewRequest
from app.services.clip_service import inspect_output_dir, start_clip_job
from app.subtitle_ai import normalize_review_srt


router = APIRouter()


def _resolve_safe_output_file(output_dir: str, filename: str) -> Path:
    root = Path(default_output_dir()).resolve()
    base = Path(output_dir).resolve()
    if not base.is_relative_to(root):
        raise HTTPException(status_code=400, detail="Output directory tidak valid.")
    safe_name = os.path.basename(filename)
    if not safe_name or safe_name != filename:
        raise HTTPException(status_code=400, detail="Nama file tidak valid.")
    target = (base / safe_name).resolve()
    if not target.is_relative_to(base):
        raise HTTPException(status_code=400, detail="Path file tidak valid.")
    return target


@router.post("/start", response_model=StartJobResponse)
def start(data: StartJobRequest):
    try:
        return start_clip_job(data.model_dump(exclude_none=True))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/status/{job_id}", response_model=JobStatusResponse)
def status(job_id: str):
    job = get_job(job_id)
    if not job:
        return {"ok": False}
    logs = "".join(job.get("logs", [])[-2500:])

    done = bool(job.get("done", False))
    output_dir = job.get("output_dir")
    out_ok = None
    out_err = None
    review = job.get("subtitle_review")
    if done and output_dir:
        inspected = inspect_output_dir(str(output_dir))
        out_ok = bool(inspected.get("ok"))
        out_err = inspected.get("error")

    return {
        "ok": True,
        "running": bool(job.get("running", False)),
        "done": done,
        "percent": float(job.get("percent", 0.0)),
        "status": str(job.get("status", "")),
        "stage": str(job.get("stage", "")),
        "eta": str(job.get("eta", "")),
        "error": job.get("error"),
        "output_dir": None,
        "output_dir_ok": out_ok,
        "output_dir_error": out_err,
        "success_count": int(job.get("success_count", 0)),
        "logs": logs,
        "files": job.get("files", []),
        "segments": job.get("segments", []),
        "ai_metadata": job.get("ai_metadata", {}),
        "subtitle_review": {
            "review_id": review["id"],
            "clip_index": review["clip_index"],
            "srt": review["srt"],
        } if review and "edited" not in review else None,
    }


@router.get("/subtitle-review/{job_id}/{review_id}/video")
def subtitle_review_video(job_id: str, review_id: str):
    job = get_job(job_id)
    review = job.get("subtitle_review") if job else None
    if not review or review["id"] != review_id or "edited" in review:
        raise HTTPException(status_code=404, detail="Preview caption sudah tidak tersedia.")
    return FileResponse(review["video_path"], media_type="video/mp4", headers={"Cache-Control": "no-store"})


@router.post("/subtitle-review/{job_id}")
def save_subtitle_review(job_id: str, data: SubtitleReviewRequest):
    try:
        srt = normalize_review_srt(data.srt)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not submit_subtitle_review(job_id, data.review_id, srt):
        raise HTTPException(status_code=409, detail="Sesi review caption sudah berakhir.")
    return {"ok": True}


@router.post("/cancel/{job_id}")
def cancel(job_id: str):
    ok = cancel_job(job_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Job tidak ditemukan")
    return {"ok": True, "message": "Job berhasil dibatalkan"}


@router.get("/download/{job_id}/{filename}")
def download_file(job_id: str, filename: str):
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job tidak ditemukan")

    files = job.get("files", [])
    if filename not in files:
        raise HTTPException(status_code=404, detail="File tidak ditemukan atau tidak diizinkan")

    output_dir = job.get("output_dir")
    if not output_dir:
        raise HTTPException(status_code=400, detail="Output directory tidak ada")

    file_path = _resolve_safe_output_file(str(output_dir), filename)
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="File fisik tidak ditemukan di server")

    return FileResponse(path=str(file_path), filename=file_path.name, media_type="video/mp4")


@router.get("/download-zip/{job_id}")
def download_zip(job_id: str, background_tasks: BackgroundTasks):
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job tidak ditemukan")

    output_dir = job.get("output_dir")
    if not output_dir or not os.path.isdir(output_dir):
        raise HTTPException(status_code=404, detail="Output directory tidak ditemukan")

    files = job.get("files", [])
    if not files:
        raise HTTPException(status_code=400, detail="Tidak ada file hasil untuk diunduh")

    spooled = tempfile.SpooledTemporaryFile(max_size=10 * 1024 * 1024, mode="w+b")
    with zipfile.ZipFile(spooled, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            try:
                f_path = _resolve_safe_output_file(str(output_dir), f)
            except HTTPException:
                continue
            if f_path.is_file():
                zf.write(str(f_path), arcname=f_path.name)
                ai_txt = f_path.stem + "_ai.txt"
                try:
                    ai_path = _resolve_safe_output_file(str(output_dir), ai_txt)
                    if ai_path.is_file():
                        zf.write(str(ai_path), arcname=ai_path.name)
                except HTTPException:
                    pass

    spooled.seek(0)
    background_tasks.add_task(spooled.close)

    def _iterfile():
        while True:
            chunk = spooled.read(65536)
            if not chunk:
                break
            yield chunk

    safe_job_prefix = "".join(ch for ch in job_id[:8] if ch.isalnum()) or "clip"
    zip_name = f"ytclips_{safe_job_prefix}.zip"
    return StreamingResponse(
        _iterfile(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_name}"'},
    )
