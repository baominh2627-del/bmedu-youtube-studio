# -*- coding: utf-8 -*-
"""FastAPI Backend cho BM Education Local Web Studio (chạy mặc định tại http://127.0.0.1:8787)."""

from __future__ import annotations

import os
import shutil
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from core.ai_helper import generate_lesson_copy_with_ai, is_ai_configured
from core.config_manager import BASE_DIR, save_env_key
from core.drive_client import DriveClient
from core.metadata_builder import build_metadata_package
from core.parser import parse_video_filename
from core.pipeline import UploadPipeline
from core.thumbnail_generator import render_thumbnail_html
from core.youtube_client import YouTubeClient

app = FastAPI(title="BM Education YouTube Studio & Auto Uploader", version="2.0.0")
pipeline = UploadPipeline(BASE_DIR)

WEB_UI_DIR = BASE_DIR / "web_ui"
OUTPUTS_DIR = BASE_DIR / "outputs"
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=str(WEB_UI_DIR)), name="static")
app.mount("/outputs", StaticFiles(directory=str(OUTPUTS_DIR)), name="outputs")

# Trạng thái tiến trình upload chạy nền để giao diện poll mượt mà
JOB_LOCK = threading.Lock()
JOB_STATE: Dict[str, Any] = {
    "status": "idle",  # idle | running | done | error
    "message": "Sẵn sàng",
    "percent": 0,
    "current_index": 0,
    "total_items": 0,
    "result": None,
    "error": None,
}


def _update_job(**kwargs: Any) -> None:
    with JOB_LOCK:
        JOB_STATE.update(kwargs)


class ParseFilenameRequest(BaseModel):
    filename: str
    subfolder_name: Optional[str] = None


class PreviewRequest(BaseModel):
    title: str = "Ôn tập Giữa Học Kì I"
    group_id: Optional[str] = None
    session_badge: str = ""
    lesson_notes: str = ""
    hook_tag: str = ""
    layout_override: Optional[str] = None
    privacy_override: Optional[str] = None
    publish_at: Optional[str] = None
    youtube_url: str = ""
    visual_data_uri: str = ""


class AISuggestRequest(BaseModel):
    title: str
    group_id: Optional[str] = None
    session_badge: str = ""
    lesson_notes: str = ""


class ExportPackageRequest(PreviewRequest):
    use_ai: bool = False


class LocalUploadByPathRequest(PreviewRequest):
    video_path: str
    use_ai: bool = False
    custom_thumbnail_path: Optional[str] = None


class DriveBatchSelectedRequest(BaseModel):
    items: List[Dict[str, Any]] = Field(default_factory=list)
    generate_only: bool = False


class SaveSettingsPayload(BaseModel):
    settings: Dict[str, Any]
    gemini_api_key: Optional[str] = None


@app.get("/", response_class=HTMLResponse)
def serve_index() -> HTMLResponse:
    index_file = WEB_UI_DIR / "index.html"
    return HTMLResponse(index_file.read_text(encoding="utf-8"))


@app.get("/api/bootstrap")
def api_bootstrap() -> Dict[str, Any]:
    cfg = pipeline.cfg
    return {
        "brand": cfg.get_brand(),
        "groups": cfg.get_groups(),
        "settings": cfg.get_settings(),
        "auth": pipeline.get_auth_manager().get_status(),
        "ai_configured": is_ai_configured(),
        "outputs_dir": str(OUTPUTS_DIR),
    }


@app.post("/api/parse-filename")
def api_parse_filename(req: ParseFilenameRequest) -> Dict[str, Any]:
    groups = pipeline.cfg.get_groups()
    return parse_video_filename(
        filename=req.filename,
        groups=groups,
        subfolder_name=req.subfolder_name,
    )


@app.post("/api/preview")
def api_preview(req: PreviewRequest) -> Dict[str, Any]:
    brand = pipeline.cfg.get_brand()
    group = pipeline.cfg.get_group_by_id(req.group_id)
    meta = build_metadata_package(
        title=req.title,
        group=group,
        brand_config=brand,
        session_badge=req.session_badge,
        lesson_notes=req.lesson_notes,
        youtube_url=req.youtube_url,
        privacy_override=req.privacy_override,
        publish_at=req.publish_at,
    )
    html = render_thumbnail_html(
        title=meta["clean_title"],
        group=group,
        brand_config=brand,
        logo_path=pipeline.cfg.get_logo_path(),
        session_badge=req.session_badge,
        hook_tag=req.hook_tag,
        sub_highlight=req.lesson_notes,
        layout_override=req.layout_override,
        visual_data_uri=req.visual_data_uri,
    )
    return {
        "thumbnail_html": html,
        "metadata": meta,
    }


@app.post("/api/ai-suggest")
def api_ai_suggest(req: AISuggestRequest) -> Dict[str, Any]:
    group = pipeline.cfg.get_group_by_id(req.group_id)
    settings = pipeline.cfg.get_settings()
    data, err = generate_lesson_copy_with_ai(
        title=req.title,
        group_label=group.get("label", "BM Education"),
        subject=group.get("subject", "Vật Lý"),
        session_badge=req.session_badge,
        lesson_notes=req.lesson_notes,
        model_name=settings.get("ai_model", "gemini-2.5-flash"),
    )
    if err:
        return {"ok": False, "error": err, "data": None}
    return {"ok": True, "error": None, "data": data}


@app.post("/api/export-package")
def api_export_package(req: ExportPackageRequest) -> Dict[str, Any]:
    pkg = pipeline.generate_package(
        title=req.title,
        group_id=req.group_id,
        session_badge=req.session_badge,
        lesson_notes=req.lesson_notes,
        hook_tag=req.hook_tag,
        layout_override=req.layout_override,
        privacy_override=req.privacy_override,
        publish_at=req.publish_at,
        use_ai=req.use_ai,
        visual_data_uri=req.visual_data_uri,
        save_files=True,
    )
    thumb_path = Path(pkg["thumbnail_path"])
    return {
        **pkg,
        "thumbnail_url": f"/outputs/{thumb_path.name}",
        "download_filename": thumb_path.name,
    }


@app.get("/api/download-output/{filename}")
def api_download_output(filename: str) -> FileResponse:
    safe_name = Path(filename).name
    target = OUTPUTS_DIR / safe_name
    if not target.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy file.")
    return FileResponse(str(target), filename=safe_name)


@app.post("/api/open-outputs-folder")
def api_open_outputs_folder() -> Dict[str, Any]:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(str(OUTPUTS_DIR))
    return {"ok": True, "path": str(OUTPUTS_DIR)}


@app.post("/api/auth/connect")
def api_auth_connect() -> Dict[str, Any]:
    auth_mgr = pipeline.get_auth_manager()
    if not auth_mgr.has_credentials_file():
        raise HTTPException(
            status_code=400,
            detail=(
                f"Chưa tìm thấy file credentials.json tại '{auth_mgr.credentials_path}'. "
                f"Hãy tải OAuth Client ID (loại Desktop App) từ Google Cloud Console và đặt vào thư mục youtube_uploader."
            ),
        )
    try:
        auth_mgr.load_valid_credentials(allow_interactive=True)
        return auth_mgr.get_status()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Xác thực Google thất bại: {exc}") from exc


@app.get("/api/youtube/playlists")
def api_youtube_playlists() -> Dict[str, Any]:
    try:
        _, yt_service = pipeline.get_auth_manager().build_services(allow_interactive=False)
        yt_client = YouTubeClient(yt_service, pipeline.cfg.get_settings())
        return {"ok": True, "playlists": yt_client.list_my_playlists()}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/drive/scan")
def api_drive_scan(retry_failed: bool = False, folder: Optional[str] = None) -> Dict[str, Any]:
    try:
        items = pipeline.scan_drive_pending(
            auto_only=False,
            only_folder_filter=folder,
            retry_failed=retry_failed,
        )
        return {"ok": True, "count": len(items), "items": items}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/drive/init-queue-folders")
def api_drive_init_queue_folders() -> Dict[str, Any]:
    """Tạo sẵn thư mục sạch YouTube_Auto_Queue_BMEducation + các thư mục con theo Nhóm trên Google Drive."""
    try:
        drive_service, _ = pipeline.get_auth_manager().build_services(allow_interactive=False)
        settings = pipeline.cfg.get_settings()
        groups = pipeline.cfg.get_groups()
        d_client = DriveClient(drive_service, settings, groups)
        info = d_client.ensure_auto_queue_folders_on_drive()
        settings["auto_queue_root_folder_id"] = info["auto_queue_root_folder_id"]
        pipeline.cfg.save_settings(settings)
        return {"ok": True, **info}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/job-status")
def api_job_status() -> Dict[str, Any]:
    with JOB_LOCK:
        return dict(JOB_STATE)


@app.post("/api/upload-local-path")
def api_upload_local_path(req: LocalUploadByPathRequest) -> Dict[str, Any]:
    with JOB_LOCK:
        if JOB_STATE["status"] == "running":
            raise HTTPException(status_code=409, detail="Đang có tiến trình upload khác chạy, vui lòng đợi hoàn tất.")

    vpath = Path(req.video_path.strip().strip('"'))
    if not vpath.exists():
        raise HTTPException(status_code=400, detail=f"Không tìm thấy đường dẫn file video: {vpath}")

    custom_thumb = Path(req.custom_thumbnail_path.strip().strip('"')) if req.custom_thumbnail_path else None

    def _worker() -> None:
        _update_job(status="running", message=f"Bắt đầu upload: {vpath.name}", percent=2, error=None, result=None)
        try:
            rec = pipeline.upload_local_video_with_package(
                video_path=vpath,
                title=req.title,
                group_id=req.group_id,
                session_badge=req.session_badge,
                lesson_notes=req.lesson_notes,
                hook_tag=req.hook_tag,
                layout_override=req.layout_override,
                privacy_override=req.privacy_override,
                publish_at=req.publish_at,
                use_ai=req.use_ai,
                custom_thumbnail_path=custom_thumb,
                progress_cb=lambda msg, pct: _update_job(message=msg, percent=pct),
            )
            _update_job(status="done", message="Đã upload thành công lên YouTube!", percent=100, result=rec)
        except Exception as exc:
            _update_job(status="error", message=f"Lỗi upload: {exc}", error=str(exc))

    threading.Thread(target=_worker, daemon=True).start()
    return {"ok": True, "started": True}


@app.post("/api/upload-local-file")
def api_upload_local_file(
    video_file: UploadFile = File(...),
    title: str = Form(...),
    group_id: str = Form(""),
    session_badge: str = Form(""),
    lesson_notes: str = Form(""),
    hook_tag: str = Form(""),
    layout_override: str = Form(""),
    privacy_override: str = Form(""),
    publish_at: str = Form(""),
    use_ai: bool = Form(False),
) -> Dict[str, Any]:
    """Nhận file video kéo thả trực tiếp từ trình duyệt, lưu tạm vào temp_downloads/ rồi upload lên YouTube."""
    with JOB_LOCK:
        if JOB_STATE["status"] == "running":
            raise HTTPException(status_code=409, detail="Đang có tiến trình upload khác chạy.")

    settings = pipeline.cfg.get_settings()
    temp_dir = pipeline.cfg.resolve_path(settings.get("temp_dir", "temp_downloads"))
    temp_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(video_file.filename or "local_upload.mp4").name
    staged_path = temp_dir / f"staged_{safe_name}"
    with open(staged_path, "wb") as out_f:
        shutil.copyfileobj(video_file.file, out_f)

    def _worker() -> None:
        _update_job(status="running", message=f"Đang đăng YouTube: {safe_name}", percent=3, error=None, result=None)
        try:
            rec = pipeline.upload_local_video_with_package(
                video_path=staged_path,
                title=title,
                group_id=group_id or None,
                session_badge=session_badge,
                lesson_notes=lesson_notes,
                hook_tag=hook_tag,
                layout_override=layout_override or None,
                privacy_override=privacy_override or None,
                publish_at=publish_at or None,
                use_ai=use_ai,
                progress_cb=lambda msg, pct: _update_job(message=msg, percent=pct),
            )
            _update_job(status="done", message="Đã upload thành công lên YouTube!", percent=100, result=rec)
        except Exception as exc:
            _update_job(status="error", message=f"Lỗi upload: {exc}", error=str(exc))
        finally:
            if staged_path.exists():
                try:
                    staged_path.unlink()
                except OSError:
                    pass

    threading.Thread(target=_worker, daemon=True).start()
    return {"ok": True, "started": True}


@app.post("/api/drive/upload-selected")
def api_drive_upload_selected(req: DriveBatchSelectedRequest) -> Dict[str, Any]:
    if not req.items:
        raise HTTPException(status_code=400, detail="Chưa chọn video nào để xử lý.")
    with JOB_LOCK:
        if JOB_STATE["status"] == "running":
            raise HTTPException(status_code=409, detail="Đang có tiến trình upload khác chạy.")

    def _worker() -> None:
        _update_job(
            status="running",
            message=f"Đang xử lý {len(req.items)} video từ Google Drive...",
            percent=2,
            current_index=0,
            total_items=len(req.items),
            error=None,
            result=None,
        )
        try:
            res = pipeline.run_drive_batch(
                selected_items_override=req.items,
                generate_only=req.generate_only,
                limit=len(req.items),
                progress_cb=lambda msg, pct, idx, tot: _update_job(
                    message=msg, percent=pct, current_index=idx, total_items=tot
                ),
            )
            _update_job(status="done", message="Hoàn tất xử lý hàng đợi Drive!", percent=100, result=res)
        except Exception as exc:
            _update_job(status="error", message=f"Lỗi xử lý hàng đợi Drive: {exc}", error=str(exc))

    threading.Thread(target=_worker, daemon=True).start()
    return {"ok": True, "started": True}


@app.get("/api/history")
def api_history() -> Dict[str, Any]:
    return {"items": pipeline.get_tracker().list_history(limit=100)}


@app.post("/api/config/group")
def api_upsert_group(group_obj: Dict[str, Any]) -> Dict[str, Any]:
    try:
        saved = pipeline.cfg.upsert_group(group_obj)
        return {"ok": True, "group": saved, "groups": pipeline.cfg.get_groups()}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/config/group/{group_id}")
def api_delete_group(group_id: str) -> Dict[str, Any]:
    ok = pipeline.cfg.delete_group(group_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Không tìm thấy nhóm.")
    return {"ok": True, "groups": pipeline.cfg.get_groups()}


@app.post("/api/config/brand")
def api_save_brand(brand_obj: Dict[str, Any]) -> Dict[str, Any]:
    saved = pipeline.cfg.save_brand(brand_obj)
    return {"ok": True, "brand": saved}


@app.post("/api/config/settings")
def api_save_settings(payload: SaveSettingsPayload) -> Dict[str, Any]:
    saved = pipeline.cfg.save_settings(payload.settings)
    if payload.gemini_api_key is not None:
        # Chỉ ghi đè nếu người dùng nhập mới (không phải chuỗi ẩn ***)
        val = payload.gemini_api_key.strip()
        if val != "***":
            save_env_key("GEMINI_API_KEY", val)
    return {"ok": True, "settings": saved, "ai_configured": is_ai_configured()}
