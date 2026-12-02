# -*- coding: utf-8 -*-
"""Quản lý lịch sử youtube_tracker.json (atomic write) và khóa tiến trình PID chống chạy chồng."""

from __future__ import annotations

import ctypes
import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.config_manager import atomic_write_json, read_json

VN_TZ = timezone(timedelta(hours=7))


def now_vn_iso() -> str:
    return datetime.now(VN_TZ).isoformat(timespec="seconds")


def _is_pid_running_windows(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        exit_code = ctypes.c_ulong()
        if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return exit_code.value == STILL_ACTIVE
        return True
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


class ProcessFileLock:
    """Context manager tạo file run.lock chứa PID để tránh 2 tiến trình Task Scheduler chạy chồng nhau."""

    def __init__(self, lock_path: Path) -> None:
        self.lock_path = lock_path
        self.acquired = False

    def __enter__(self) -> "ProcessFileLock":
        if self.lock_path.exists():
            try:
                info = json.loads(self.lock_path.read_text(encoding="utf-8"))
                old_pid = int(info.get("pid", 0))
                if old_pid and old_pid != os.getpid() and _is_pid_running_windows(old_pid):
                    raise RuntimeError(
                        f"Đang có tiến trình upload khác chạy (PID {old_pid}, bắt đầu lúc {info.get('started_at')})."
                    )
            except (ValueError, json.JSONDecodeError, OSError):
                pass

        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(
            self.lock_path,
            {"pid": os.getpid(), "started_at": now_vn_iso()},
        )
        self.acquired = True
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self.acquired and self.lock_path.exists():
            try:
                self.lock_path.unlink()
            except OSError:
                pass


class UploadTracker:
    """Theo dõi trạng thái video đã xử lý trong youtube_tracker.json."""

    def __init__(self, tracker_path: Path) -> None:
        self.tracker_path = tracker_path

    def load(self) -> Dict[str, Any]:
        data = read_json(self.tracker_path, {"items": {}})
        if "items" not in data or not isinstance(data["items"], dict):
            data = {"items": {}}
        return data

    def save(self, data: Dict[str, Any]) -> None:
        atomic_write_json(self.tracker_path, data)

    def get_item(self, item_key: str) -> Optional[Dict[str, Any]]:
        return self.load()["items"].get(item_key)

    def should_process(
        self,
        item_key: str,
        md5_checksum: Optional[str] = None,
        retry_failed: bool = False,
    ) -> bool:
        existing = self.get_item(item_key)
        if not existing:
            return True
        status = existing.get("status", "")
        if status == "UPLOADED":
            # Nếu file trên Drive bị thay nội dung mới hoàn toàn (khác md5) thì vẫn cho phép nếu cần, mặc định giữ an toàn không đăng trùng ID
            if md5_checksum and existing.get("md5_checksum") and existing["md5_checksum"] != md5_checksum:
                return True
            return False
        if status == "FAILED":
            return retry_failed
        return True

    def record_result(
        self,
        item_key: str,
        *,
        source_type: str,
        filename: str,
        title: str,
        group_id: str,
        group_label: str,
        status: str,
        drive_file_id: Optional[str] = None,
        drive_folder_id: Optional[str] = None,
        md5_checksum: Optional[str] = None,
        size_bytes: Optional[int] = None,
        youtube_video_id: Optional[str] = None,
        youtube_url: Optional[str] = None,
        privacy_status: str = "unlisted",
        publish_at: Optional[str] = None,
        thumbnail_path: Optional[str] = None,
        zalo_message: Optional[str] = None,
        warnings: Optional[List[str]] = None,
        error: Optional[str] = None,
    ) -> Dict[str, Any]:
        data = self.load()
        prev = data["items"].get(item_key, {})
        attempts = int(prev.get("attempts", 0)) + 1

        entry = {
            "key": item_key,
            "source_type": source_type,
            "drive_file_id": drive_file_id,
            "drive_folder_id": drive_folder_id,
            "filename": filename,
            "title": title,
            "group_id": group_id,
            "group_label": group_label,
            "md5_checksum": md5_checksum,
            "size_bytes": size_bytes,
            "status": status,
            "youtube_video_id": youtube_video_id,
            "youtube_url": youtube_url,
            "privacy_status": privacy_status,
            "publish_at": publish_at,
            "thumbnail_path": thumbnail_path,
            "zalo_message": zalo_message,
            "warnings": warnings or [],
            "attempts": attempts,
            "last_error": error,
            "updated_at": now_vn_iso(),
        }
        data["items"][item_key] = entry
        self.save(data)
        return entry

    def list_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        items = list(self.load()["items"].values())
        items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
        return items[:limit]

    def list_scheduled_publish_times(self) -> List[str]:
        items = self.load()["items"].values()
        return [
            it["publish_at"]
            for it in items
            if it.get("status") == "UPLOADED" and it.get("publish_at")
        ]
