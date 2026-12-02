# -*- coding: utf-8 -*-
"""Điều phối luồng xử lý End-to-End dùng chung cho cả Local Web Studio, CLI và Task Scheduler."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core.ai_helper import generate_lesson_copy_with_ai, is_ai_configured
from core.auth import GoogleAuthManager
from core.config_manager import BASE_DIR, ConfigManager
from core.drive_client import DriveClient
from core.metadata_builder import build_metadata_package
from core.thumbnail_generator import generate_thumbnail_file, safe_slug
from core.tracker import ProcessFileLock, UploadTracker
from core.youtube_client import YouTubeClient, compute_next_publish_at_utc

logger = logging.getLogger("youtube_uploader")


def send_windows_toast(title: str, msg: str, url: Optional[str] = None, enabled: bool = True) -> None:
    """Hiển thị thông báo góc màn hình Windows khi tự động đăng xong video (không báo lỗi nếu thiếu thư viện)."""
    if not enabled:
        return
    try:
        from winotify import Notification

        toast = Notification(
            app_id="BM Education YouTube Studio",
            title=title,
            msg=msg[:200],
            duration="short",
        )
        if url:
            toast.add_actions(label="Mở video YouTube", launch=url)
        toast.show()
    except Exception:
        pass


class UploadPipeline:
    def __init__(self, base_dir: Path = BASE_DIR) -> None:
        self.base_dir = base_dir
        self.cfg = ConfigManager(base_dir)

    def get_auth_manager(self) -> GoogleAuthManager:
        settings = self.cfg.get_settings()
        cred_path = self.cfg.resolve_path(settings.get("credentials_file", "credentials.json"))
        tok_path = self.cfg.resolve_path(settings.get("token_file", "token.json"))
        return GoogleAuthManager(cred_path, tok_path)

    def get_tracker(self) -> UploadTracker:
        settings = self.cfg.get_settings()
        tracker_path = self.cfg.resolve_path(settings.get("tracker_file", "youtube_tracker.json"))
        return UploadTracker(tracker_path)

    def generate_package(
        self,
        *,
        title: str,
        group_id: Optional[str] = None,
        session_badge: str = "",
        lesson_notes: str = "",
        hook_tag: str = "",
        layout_override: Optional[str] = None,
        privacy_override: Optional[str] = None,
        publish_at: Optional[str] = None,
        use_ai: bool = False,
        visual_image_path: Optional[Path] = None,
        visual_data_uri: str = "",
        save_files: bool = True,
        output_stem_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Tạo trọn bộ Gói Upload (Ảnh bìa 1280x720 + Tiêu đề + Mô tả 4 khối + Tags + Tin nhắn Zalo).
        Hoạt động 100% độc lập ngay cả khi chưa có Google OAuth.
        """
        brand = self.cfg.get_brand()
        settings = self.cfg.get_settings()
        group = self.cfg.get_group_by_id(group_id)

        ai_data = None
        ai_warning = None
        if use_ai:
            ai_data, ai_warning = generate_lesson_copy_with_ai(
                title=title,
                group_label=group.get("label", "BM Education"),
                subject=group.get("subject", "Vật Lý"),
                session_badge=session_badge,
                lesson_notes=lesson_notes,
                model_name=settings.get("ai_model", "gemini-2.5-flash"),
            )

        effective_hook = hook_tag.strip() or (ai_data.get("hook_tag", "") if ai_data else "")

        meta = build_metadata_package(
            title=title,
            group=group,
            brand_config=brand,
            session_badge=session_badge,
            lesson_notes=lesson_notes,
            ai_data=ai_data,
            privacy_override=privacy_override,
            publish_at=publish_at,
        )

        thumb_path_str = None
        meta_txt_str = None
        if save_files:
            outputs_dir = self.cfg.resolve_path(settings.get("outputs_dir", "outputs"))
            outputs_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            stem = output_stem_override or f"{safe_slug(group.get('id', 'bm'), 20)}_{safe_slug(title, 45)}_{ts}"
            thumb_file = outputs_dir / f"{stem}.jpg"
            generate_thumbnail_file(
                title=meta["clean_title"],
                group=group,
                brand_config=brand,
                output_path=thumb_file,
                logo_path=self.cfg.get_logo_path(),
                session_badge=session_badge,
                hook_tag=effective_hook,
                sub_highlight=lesson_notes,
                layout_override=layout_override,
                visual_image_path=visual_image_path,
                visual_data_uri=visual_data_uri,
            )
            thumb_path_str = str(thumb_file)

            txt_file = outputs_dir / f"{stem}_metadata.txt"
            txt_content = (
                f"=== TIÊU ĐỀ YOUTUBE ===\n{meta['youtube_title']}\n\n"
                f"=== CHẾ ĐỘ HIỂN THỊ ===\n{meta['privacy_status']}\n\n"
                f"=== MÔ TẢ YOUTUBE ===\n{meta['description']}\n\n"
                f"=== TAGS (COPY DÁN VÀO YOUTUBE STUDIO) ===\n{meta['tags_csv']}\n\n"
                f"=== TIN NHẮN GỬI NHÓM ZALO ===\n{meta['zalo_message']}\n"
            )
            txt_file.write_text(txt_content, encoding="utf-8")
            meta_txt_str = str(txt_file)

        return {
            **meta,
            "hook_tag": effective_hook,
            "thumbnail_path": thumb_path_str,
            "metadata_txt_path": meta_txt_str,
            "ai_used": bool(ai_data),
            "ai_warning": ai_warning,
        }

    def upload_local_video_with_package(
        self,
        *,
        video_path: Path,
        title: str,
        group_id: Optional[str] = None,
        session_badge: str = "",
        lesson_notes: str = "",
        hook_tag: str = "",
        layout_override: Optional[str] = None,
        privacy_override: Optional[str] = None,
        publish_at: Optional[str] = None,
        use_ai: bool = False,
        custom_thumbnail_path: Optional[Path] = None,
        progress_cb: Optional[Callable[[str, int], None]] = None,
    ) -> Dict[str, Any]:
        """Upload trực tiếp 1 file video từ máy tính kèm tự động tạo & gắn ảnh bìa + mô tả + playlist."""
        if not video_path.exists():
            raise FileNotFoundError(f"Không tìm thấy file video: {video_path}")

        _, yt_service = self.get_auth_manager().build_services(allow_interactive=False)
        settings = self.cfg.get_settings()
        yt_client = YouTubeClient(yt_service, settings)
        tracker = self.get_tracker()

        pkg = self.generate_package(
            title=title,
            group_id=group_id,
            session_badge=session_badge,
            lesson_notes=lesson_notes,
            hook_tag=hook_tag,
            layout_override=layout_override,
            privacy_override=privacy_override,
            publish_at=publish_at,
            use_ai=use_ai,
            visual_image_path=custom_thumbnail_path or video_path,
            save_files=True,
        )

        thumb_to_use = custom_thumbnail_path if (custom_thumbnail_path and custom_thumbnail_path.exists()) else Path(pkg["thumbnail_path"])
        stat = video_path.stat()
        local_key = "local:" + hashlib.sha1(f"{video_path.resolve()}|{stat.st_size}".encode("utf-8")).hexdigest()[:16]

        if progress_cb:
            progress_cb("Đang tải video lên YouTube...", 5)

        up_res = yt_client.upload_video_resumable(
            video_path=video_path,
            title=pkg["youtube_title"],
            description=pkg["description"],
            tags=pkg["tags"],
            privacy_status=pkg["privacy_status"],
            publish_at_utc=pkg["publish_at"],
            progress_cb=(lambda pct: progress_cb("Đang tải video lên YouTube...", pct)) if progress_cb else None,
        )

        warnings: List[str] = []
        if progress_cb:
            progress_cb("Đang gắn ảnh bìa & danh sách phát...", 98)

        ok_thumb, warn_thumb = yt_client.set_thumbnail_safe(up_res["video_id"], thumb_to_use)
        if not ok_thumb and warn_thumb:
            warnings.append(warn_thumb)

        ok_pl, warn_pl = yt_client.add_to_playlist_safe(up_res["video_id"], pkg.get("playlist_id", ""))
        if not ok_pl and warn_pl:
            warnings.append(warn_pl)

        # Cập nhật lại tin nhắn Zalo với link thật vừa đăng
        brand = self.cfg.get_brand()
        group = self.cfg.get_group_by_id(group_id)
        final_meta = build_metadata_package(
            title=pkg["clean_title"],
            group=group,
            brand_config=brand,
            session_badge=session_badge,
            lesson_notes=lesson_notes,
            youtube_url=up_res["youtube_url"],
        )

        record = tracker.record_result(
            local_key,
            source_type="local",
            filename=video_path.name,
            title=pkg["youtube_title"],
            group_id=pkg["group_id"],
            group_label=pkg["group_label"],
            status="UPLOADED",
            size_bytes=stat.st_size,
            youtube_video_id=up_res["video_id"],
            youtube_url=up_res["youtube_url"],
            privacy_status=up_res["privacy_status"],
            publish_at=up_res["publish_at"],
            thumbnail_path=str(thumb_to_use),
            zalo_message=final_meta["zalo_message"],
            warnings=warnings,
        )

        send_windows_toast(
            "Đã đăng YouTube thành công!",
            f"{pkg['youtube_title']}\nLink: {up_res['youtube_url']}",
            url=up_res["youtube_url"],
            enabled=bool(settings.get("enable_toast_notifications", True)),
        )
        return record

    def scan_drive_pending(
        self,
        *,
        auto_only: bool = False,
        only_folder_filter: Optional[str] = None,
        retry_failed: bool = False,
    ) -> List[Dict[str, Any]]:
        """Quét Drive và trả về danh sách các video CHƯA đăng kèm dự kiến Metadata."""
        drive_service, _ = self.get_auth_manager().build_services(allow_interactive=False)
        settings = self.cfg.get_settings()
        groups = self.cfg.get_groups()
        brand = self.cfg.get_brand()
        tracker = self.get_tracker()

        d_client = DriveClient(drive_service, settings, groups)
        raw_candidates = d_client.scan_candidates(auto_only=auto_only, only_folder_filter=only_folder_filter)

        pending: List[Dict[str, Any]] = []
        for item in raw_candidates:
            fid = item["drive_file_id"]
            if not tracker.should_process(fid, item.get("md5_checksum"), retry_failed=retry_failed):
                continue
            grp = self.cfg.get_group_by_id(item.get("group_id"))
            preview_meta = build_metadata_package(
                title=item["title"],
                group=grp,
                brand_config=brand,
                session_badge=item.get("session_badge", ""),
                lesson_notes=item.get("lesson_notes", ""),
                custom_tags=item.get("custom_tags"),
                privacy_override=item.get("privacy_status"),
                publish_at=item.get("publish_at"),
            )
            pending.append(
                {
                    **item,
                    "youtube_title": preview_meta["youtube_title"],
                    "description_preview": preview_meta["description"],
                    "tags": preview_meta["tags"],
                }
            )
        return pending

    def run_drive_batch(
        self,
        *,
        auto_only: bool = False,
        dry_run: bool = False,
        generate_only: bool = False,
        limit: Optional[int] = None,
        only_folder_filter: Optional[str] = None,
        retry_failed: bool = False,
        selected_items_override: Optional[List[Dict[str, Any]]] = None,
        allow_interactive_auth: bool = False,
        progress_cb: Optional[Callable[[str, int, int, int], None]] = None,
    ) -> Dict[str, Any]:
        """
        Chạy batch xử lý hàng đợi từ Google Drive:
          - dry_run=True: chỉ in / trả danh sách dự kiến, không tải và không đăng.
          - generate_only=True: chỉ sinh sẵn Ảnh bìa + file .txt mô tả ra outputs/ để user tự up tay.
          - Mặc định: tải chunk -> vẽ ảnh bìa -> upload YouTube -> set thumbnail & playlist -> dọn file tạm -> move Drive.
        """
        lock_path = self.base_dir / "run.lock"
        with ProcessFileLock(lock_path):
            drive_service, yt_service = self.get_auth_manager().build_services(allow_interactive=allow_interactive_auth)
            settings = self.cfg.get_settings()
            groups = self.cfg.get_groups()
            brand = self.cfg.get_brand()
            tracker = self.get_tracker()

            d_client = DriveClient(drive_service, settings, groups)
            yt_client = YouTubeClient(yt_service, settings)

            if selected_items_override is not None:
                candidates = selected_items_override
            else:
                candidates = self.scan_drive_pending(
                    auto_only=auto_only,
                    only_folder_filter=only_folder_filter,
                    retry_failed=retry_failed,
                )

            max_limit = limit if (limit is not None and limit > 0) else int(settings.get("max_uploads_per_run", 5))
            batch = candidates[:max_limit]

            if dry_run:
                return {
                    "mode": "dry_run",
                    "total_found": len(candidates),
                    "selected_count": len(batch),
                    "items": batch,
                }

            temp_dir = self.cfg.resolve_path(settings.get("temp_dir", "temp_downloads"))
            temp_dir.mkdir(parents=True, exist_ok=True)

            use_ai_auto = bool(settings.get("ai_enabled", False)) and is_ai_configured()
            scheduled_isos = tracker.list_scheduled_publish_times()

            processed_results: List[Dict[str, Any]] = []
            total = len(batch)

            for idx, item in enumerate(batch, start=1):
                fid = item["drive_file_id"]
                fname = item["filename"]
                group = self.cfg.get_group_by_id(item.get("group_id"))
                title_clean = item.get("title") or fname
                session_badge = item.get("session_badge", "")
                lesson_notes = item.get("lesson_notes", "")
                privacy = item.get("privacy_status") or group.get("privacy_status", "unlisted")
                publish_at = item.get("publish_at")

                if not publish_at and group.get("schedule_publish", False):
                    publish_at = compute_next_publish_at_utc(
                        schedule_time_vn=settings.get("schedule_time_vn", "19:00"),
                        existing_publish_isos=scheduled_isos,
                    )
                    scheduled_isos.append(publish_at)

                if generate_only:
                    pkg = self.generate_package(
                        title=title_clean,
                        group_id=group.get("id"),
                        session_badge=session_badge,
                        lesson_notes=lesson_notes,
                        hook_tag=item.get("hook_tag", ""),
                        layout_override=item.get("thumbnail_layout"),
                        privacy_override=privacy,
                        publish_at=publish_at,
                        use_ai=use_ai_auto,
                        save_files=True,
                    )
                    processed_results.append({"drive_file_id": fid, "status": "GENERATED_ONLY", **pkg})
                    continue

                temp_video_path = temp_dir / f"{fid}_{safe_slug(Path(fname).stem, 40)}{Path(fname).suffix.lower()}"
                temp_sidecar_thumb: Optional[Path] = None

                try:
                    logger.info("[%d/%d] Đang tải từ Drive: %s (%s MB)", idx, total, fname, item.get("size_mb", "?"))
                    if progress_cb:
                        progress_cb(f"[{idx}/{total}] Đang tải Drive: {fname}", 5, idx, total)

                    d_client.download_video_to_temp(
                        file_id=fid,
                        dest_path=temp_video_path,
                        expected_size_bytes=int(item.get("size_bytes", 0)),
                        progress_cb=(
                            lambda pct: progress_cb(f"[{idx}/{total}] Đang tải Drive: {fname}", int(pct * 0.45), idx, total)
                        )
                        if progress_cb
                        else None,
                    )

                    if item.get("custom_thumb_drive_id"):
                        temp_sidecar_thumb = temp_dir / f"{fid}_sidecar_thumb.jpg"
                        d_client.download_sidecar_thumbnail(item["custom_thumb_drive_id"], temp_sidecar_thumb)

                    pkg = self.generate_package(
                        title=title_clean,
                        group_id=group.get("id"),
                        session_badge=session_badge,
                        lesson_notes=lesson_notes,
                        hook_tag=item.get("hook_tag", ""),
                        layout_override=item.get("thumbnail_layout"),
                        privacy_override=privacy,
                        publish_at=publish_at,
                        use_ai=use_ai_auto,
                        visual_image_path=temp_sidecar_thumb or temp_video_path,
                        save_files=True,
                    )

                    thumb_to_upload = temp_sidecar_thumb if (temp_sidecar_thumb and temp_sidecar_thumb.exists()) else Path(pkg["thumbnail_path"])

                    logger.info("[%d/%d] Đang upload YouTube: %s", idx, total, pkg["youtube_title"])
                    up_res = yt_client.upload_video_resumable(
                        video_path=temp_video_path,
                        title=pkg["youtube_title"],
                        description=pkg["description"],
                        tags=pkg["tags"],
                        privacy_status=pkg["privacy_status"],
                        publish_at_utc=pkg["publish_at"],
                        progress_cb=(
                            lambda pct: progress_cb(
                                f"[{idx}/{total}] Đang đăng YouTube: {pkg['youtube_title']}",
                                45 + int(pct * 0.50),
                                idx,
                                total,
                            )
                        )
                        if progress_cb
                        else None,
                    )

                    warnings: List[str] = []
                    ok_t, warn_t = yt_client.set_thumbnail_safe(up_res["video_id"], thumb_to_upload)
                    if not ok_t and warn_t:
                        warnings.append(warn_t)

                    ok_p, warn_p = yt_client.add_to_playlist_safe(up_res["video_id"], pkg.get("playlist_id", ""))
                    if not ok_p and warn_p:
                        warnings.append(warn_p)

                    # Nếu bật move_after_upload và file nằm trong hàng đợi tự động (hoặc cấu hình cho phép), chuyển vào Da_Dang_YouTube
                    if settings.get("move_after_upload", True) and item.get("drive_folder_id"):
                        try:
                            d_client.move_file_to_archive(fid, item["drive_folder_id"])
                        except Exception as move_exc:
                            warnings.append(f"Chưa chuyển được file sang Da_Dang_YouTube trên Drive: {move_exc}")

                    final_meta = build_metadata_package(
                        title=pkg["clean_title"],
                        group=group,
                        brand_config=brand,
                        session_badge=session_badge,
                        lesson_notes=lesson_notes,
                        youtube_url=up_res["youtube_url"],
                    )

                    rec = tracker.record_result(
                        fid,
                        source_type="drive",
                        drive_file_id=fid,
                        drive_folder_id=item.get("drive_folder_id"),
                        filename=fname,
                        title=pkg["youtube_title"],
                        group_id=pkg["group_id"],
                        group_label=pkg["group_label"],
                        md5_checksum=item.get("md5_checksum"),
                        size_bytes=item.get("size_bytes"),
                        status="UPLOADED",
                        youtube_video_id=up_res["video_id"],
                        youtube_url=up_res["youtube_url"],
                        privacy_status=up_res["privacy_status"],
                        publish_at=up_res["publish_at"],
                        thumbnail_path=pkg["thumbnail_path"],
                        zalo_message=final_meta["zalo_message"],
                        warnings=warnings,
                    )
                    processed_results.append(rec)
                    logger.info("-> XONG [%d/%d]: %s", idx, total, up_res["youtube_url"])

                    send_windows_toast(
                        f"Đã đăng YouTube ({idx}/{total})",
                        f"{pkg['youtube_title']}\n{up_res['youtube_url']}",
                        url=up_res["youtube_url"],
                        enabled=bool(settings.get("enable_toast_notifications", True)),
                    )

                except Exception as exc:
                    logger.exception("Lỗi xử lý file %s: %s", fname, exc)
                    rec_err = tracker.record_result(
                        fid,
                        source_type="drive",
                        drive_file_id=fid,
                        drive_folder_id=item.get("drive_folder_id"),
                        filename=fname,
                        title=title_clean,
                        group_id=group.get("id", ""),
                        group_label=group.get("label", ""),
                        md5_checksum=item.get("md5_checksum"),
                        size_bytes=item.get("size_bytes"),
                        status="FAILED",
                        privacy_status=privacy,
                        error=str(exc),
                    )
                    processed_results.append(rec_err)
                finally:
                    # Luôn xóa sạch file tạm sau mỗi video để không đầy ổ đĩa
                    for tmp_f in (temp_video_path, temp_sidecar_thumb):
                        if tmp_f and tmp_f.exists():
                            try:
                                tmp_f.unlink()
                            except OSError:
                                pass

            if progress_cb:
                progress_cb("Hoàn tất hàng đợi!", 100, total, total)

            return {
                "mode": "generate_only" if generate_only else "upload",
                "total_found": len(candidates),
                "processed_count": len(processed_results),
                "uploaded_count": sum(1 for r in processed_results if r.get("status") == "UPLOADED"),
                "failed_count": sum(1 for r in processed_results if r.get("status") == "FAILED"),
                "results": processed_results,
            }
