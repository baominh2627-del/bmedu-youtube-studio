# -*- coding: utf-8 -*-
"""Google Drive Client: Quét thư mục hàng đợi, lọc file rác, đọc sidecar, tải chunk an toàn & move file sau upload."""

from __future__ import annotations

import io
import json
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload

from core.parser import parse_video_filename, should_skip_video


class DriveClient:
    def __init__(self, drive_service: Any, settings: Dict[str, Any], groups: List[Dict[str, Any]]) -> None:
        self.service = drive_service
        self.settings = settings
        self.groups = groups

    def _list_folder_children(self, folder_id: str, extra_q: str = "") -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        page_token: Optional[str] = None
        q = f"'{folder_id}' in parents and trashed = false"
        if extra_q:
            q = f"{q} and ({extra_q})"

        while True:
            resp = (
                self.service.files()
                .list(
                    q=q,
                    fields="nextPageToken, files(id, name, mimeType, size, md5Checksum, createdTime, modifiedTime, parents)",
                    pageSize=100,
                    orderBy="createdTime asc",
                    pageToken=page_token,
                )
                .execute()
            )
            items.extend(resp.get("files", []))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return items

    def _download_small_bytes(self, file_id: str) -> bytes:
        req = self.service.files().get_media(fileId=file_id)
        buf = io.BytesIO()
        downloader = MediaIoBaseDownload(buf, req)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        return buf.getvalue()

    def scan_single_folder(
        self,
        folder_id: str,
        folder_display_name: str,
        subfolder_hint: Optional[str] = None,
        fallback_group_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Quét 1 thư mục cụ thể trên Drive, ghép kèm sidecar .json / ảnh bìa đi kèm nếu có."""
        all_files = self._list_folder_children(folder_id)
        by_name_lower: Dict[str, Dict[str, Any]] = {f["name"].lower(): f for f in all_files}

        candidates: List[Dict[str, Any]] = []
        for f in all_files:
            mime = f.get("mimeType", "")
            if mime == "application/vnd.google-apps.folder":
                continue
            fname = f.get("name", "")
            size_bytes = int(f["size"]) if f.get("size") is not None else None

            # Bỏ qua các file sidecar (.json, .jpg, .png) ở vòng lặp chính
            ext = Path(fname).suffix.lower()
            if ext in (".json", ".jpg", ".jpeg", ".png", ".txt", ".srt"):
                continue

            if not mime.startswith("video/") and ext not in (".mp4", ".mov", ".mkv", ".webm"):
                continue

            skip, _ = should_skip_video(fname, size_bytes, self.settings)
            if skip:
                continue

            stem_lower = Path(fname).stem.lower()
            sidecar_data = None
            sidecar_json_file = by_name_lower.get(f"{stem_lower}.json")
            if sidecar_json_file:
                try:
                    raw = self._download_small_bytes(sidecar_json_file["id"])
                    sidecar_data = json.loads(raw.decode("utf-8"))
                except Exception:
                    sidecar_data = None

            custom_thumb_drive_id = None
            for img_ext in (".jpg", ".jpeg", ".png"):
                if f"{stem_lower}{img_ext}" in by_name_lower:
                    custom_thumb_drive_id = by_name_lower[f"{stem_lower}{img_ext}"]["id"]
                    break

            parsed = parse_video_filename(
                filename=fname,
                groups=self.groups,
                subfolder_name=subfolder_hint,
                fallback_group_id=fallback_group_id,
                sidecar_data=sidecar_data,
            )

            candidates.append(
                {
                    "drive_file_id": f["id"],
                    "drive_folder_id": folder_id,
                    "drive_folder_name": folder_display_name,
                    "filename": fname,
                    "size_bytes": size_bytes or 0,
                    "size_mb": round((size_bytes or 0) / (1024 * 1024), 2),
                    "md5_checksum": f.get("md5Checksum", ""),
                    "created_time": f.get("createdTime", ""),
                    "custom_thumb_drive_id": custom_thumb_drive_id,
                    **parsed,
                }
            )
        return candidates

    def scan_candidates(
        self,
        auto_only: bool = False,
        only_folder_filter: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Quét toàn bộ nguồn Drive theo cấu hình:
          1. Thư mục gốc hàng đợi `auto_queue_root_folder_id` (tự động quét các thư mục con theo Nhóm!)
          2. `drive_folder_id` khai báo riêng trên từng Nhóm
          3. `scan_extra_drive_folders` trong settings.json (chỉ quét khi duyệt tay trừ khi bật auto_upload)
        """
        seen_ids = set()
        results: List[Dict[str, Any]] = []
        archive_name = self.settings.get("uploaded_archive_subfolder_name", "Da_Dang_YouTube").lower()

        def _append_items(items: List[Dict[str, Any]]) -> None:
            for it in items:
                fid = it["drive_file_id"]
                if fid not in seen_ids:
                    seen_ids.add(fid)
                    results.append(it)

        # 1. Quét cây thư mục sạch YouTube_Auto_Queue (nếu đã cấu hình)
        queue_root = self.settings.get("auto_queue_root_folder_id", "").strip()
        if queue_root:
            if not only_folder_filter or only_folder_filter.lower() in ("auto_queue", queue_root.lower()):
                children = self._list_folder_children(queue_root)
                # Quét cả file nằm thẳng ở root của YouTube_Auto_Queue
                _append_items(self.scan_single_folder(queue_root, "YouTube_Auto_Queue"))
                # Quét các thư mục con tương ứng từng Nhóm
                for ch in children:
                    if ch.get("mimeType") == "application/vnd.google-apps.folder":
                        sub_name = ch.get("name", "")
                        if sub_name.lower() == archive_name:
                            continue
                        _append_items(
                            self.scan_single_folder(
                                folder_id=ch["id"],
                                folder_display_name=f"YouTube_Auto_Queue/{sub_name}",
                                subfolder_hint=sub_name,
                            )
                        )

        # 2. Quét folder riêng của từng nhóm
        scanned_folder_ids = {queue_root} if queue_root else set()
        for g in self.groups:
            fid = (g.get("drive_folder_id") or "").strip()
            if not fid or fid in scanned_folder_ids:
                continue
            if auto_only and not g.get("auto_upload", False):
                continue
            if only_folder_filter and only_folder_filter.lower() not in (
                fid.lower(),
                g.get("id", "").lower(),
                g.get("label", "").lower(),
            ):
                continue
            scanned_folder_ids.add(fid)
            _append_items(
                self.scan_single_folder(
                    folder_id=fid,
                    folder_display_name=g.get("label", fid),
                    fallback_group_id=g.get("id"),
                )
            )

        # 3. Quét các thư mục lưu trữ mở rộng (VD: 03_Day_Hoc_Va_Gia_Su, 06_Du_An_Video_Giao_Duc)
        for extra in self.settings.get("scan_extra_drive_folders", []):
            fid = (extra.get("drive_folder_id") or "").strip()
            name = extra.get("name", fid)
            if not fid or fid in scanned_folder_ids:
                continue
            if auto_only and not extra.get("auto_upload", False):
                continue
            if only_folder_filter and only_folder_filter.lower() not in (fid.lower(), name.lower()):
                continue
            scanned_folder_ids.add(fid)
            _append_items(
                self.scan_single_folder(
                    folder_id=fid,
                    folder_display_name=name,
                    fallback_group_id=extra.get("default_group_id"),
                )
            )

        return results

    def ensure_auto_queue_folders_on_drive(self, parent_root_id: Optional[str] = None) -> Dict[str, Any]:
        """Tạo sẵn thư mục `YouTube_Auto_Queue` + các thư mục con theo Nhóm + `Da_Dang_YouTube` trên Drive chỉ bằng 1 chạm."""
        queue_root_id = (self.settings.get("auto_queue_root_folder_id") or "").strip()
        if not queue_root_id:
            body: Dict[str, Any] = {
                "name": "YouTube_Auto_Queue_BMEducation",
                "mimeType": "application/vnd.google-apps.folder",
            }
            if parent_root_id:
                body["parents"] = [parent_root_id]
            created = self.service.files().create(body=body, fields="id, name, webViewLink").execute()
            queue_root_id = created["id"]

        existing_children = self._list_folder_children(
            queue_root_id, extra_q="mimeType = 'application/vnd.google-apps.folder'"
        )
        existing_map = {c["name"].upper(): c["id"] for c in existing_children}

        subfolders_to_ensure = [
            g.get("drive_subfolder_name") or g.get("id", "").upper()
            for g in self.groups
            if g.get("drive_subfolder_name") or g.get("id")
        ]
        archive_name = self.settings.get("uploaded_archive_subfolder_name", "Da_Dang_YouTube")
        subfolders_to_ensure.append(archive_name)

        created_subs: Dict[str, str] = {}
        for sf in subfolders_to_ensure:
            if not sf:
                continue
            if sf.upper() in existing_map:
                created_subs[sf] = existing_map[sf.upper()]
            else:
                res = (
                    self.service.files()
                    .create(
                        body={
                            "name": sf,
                            "mimeType": "application/vnd.google-apps.folder",
                            "parents": [queue_root_id],
                        },
                        fields="id, name",
                    )
                    .execute()
                )
                created_subs[sf] = res["id"]

        return {
            "auto_queue_root_folder_id": queue_root_id,
            "folder_url": f"https://drive.google.com/drive/folders/{queue_root_id}",
            "subfolders": created_subs,
        }

    def download_video_to_temp(
        self,
        file_id: str,
        dest_path: Path,
        expected_size_bytes: int = 0,
        progress_cb: Optional[Callable[[int], None]] = None,
    ) -> Path:
        """Kiểm tra dung lượng ổ cứng trống >= 1.5x và tải video theo chunk 8MB."""
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        multiplier = float(self.settings.get("min_free_space_multiplier", 1.5))
        if expected_size_bytes > 0:
            free_bytes = shutil.disk_usage(str(dest_path.parent)).free
            required = int(expected_size_bytes * multiplier)
            if free_bytes < required:
                raise RuntimeError(
                    f"Ổ đĩa không đủ dung lượng trống: cần {required / (1024**3):.2f} GB, "
                    f"hiện còn {free_bytes / (1024**3):.2f} GB."
                )

        chunk_bytes = max(1, int(self.settings.get("chunk_size_mb", 8))) * 1024 * 1024
        request = self.service.files().get_media(fileId=file_id)

        with open(dest_path, "wb") as fh:
            downloader = MediaIoBaseDownload(fh, request, chunksize=chunk_bytes)
            done = False
            retries = 0
            while not done:
                try:
                    status, done = downloader.next_chunk()
                    retries = 0
                    if status and progress_cb:
                        progress_cb(int(status.progress() * 100))
                except (HttpError, ConnectionError, TimeoutError, OSError) as exc:
                    retries += 1
                    if retries > 5:
                        raise RuntimeError(f"Tải file Drive thất bại sau 5 lần thử lại: {exc}") from exc
                    time.sleep(min(30, 2 ** retries))

        if progress_cb:
            progress_cb(100)
        return dest_path

    def download_sidecar_thumbnail(self, thumb_file_id: str, dest_path: Path) -> Path:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(self._download_small_bytes(thumb_file_id))
        return dest_path

    def move_file_to_archive(self, file_id: str, current_parent_id: str) -> Optional[str]:
        """Di chuyển file trên Drive vào thư mục con `Da_Dang_YouTube` sau khi upload thành công."""
        archive_name = self.settings.get("uploaded_archive_subfolder_name", "Da_Dang_YouTube")
        # Ưu tiên đặt Da_Dang_YouTube trong auto_queue_root nếu file đang nằm trong cây hàng đợi
        target_root = self.settings.get("auto_queue_root_folder_id", "").strip() or current_parent_id
        folders = self._list_folder_children(
            target_root, extra_q="mimeType = 'application/vnd.google-apps.folder'"
        )
        archive_id = None
        for fd in folders:
            if fd.get("name", "").lower() == archive_name.lower():
                archive_id = fd["id"]
                break

        if not archive_id:
            created = (
                self.service.files()
                .create(
                    body={
                        "name": archive_name,
                        "mimeType": "application/vnd.google-apps.folder",
                        "parents": [target_root],
                    },
                    fields="id",
                )
                .execute()
            )
            archive_id = created["id"]

        self.service.files().update(
            fileId=file_id,
            addParents=archive_id,
            removeParents=current_parent_id,
            fields="id, parents",
        ).execute()
        return archive_id
