# -*- coding: utf-8 -*-
"""YouTube Data API v3 Client: Resumable Upload có retry backoff, gắn Thumbnail, thêm Playlist & Hẹn giờ."""

from __future__ import annotations

import random
import socket
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

RETRIABLE_STATUS_CODES = {500, 502, 503, 504}
VN_TZ = timezone(timedelta(hours=7))


def compute_next_publish_at_utc(
    schedule_time_vn: str = "19:00",
    existing_publish_isos: Optional[List[str]] = None,
) -> str:
    """
    Tính mốc hẹn giờ tiếp theo (ví dụ 19:00 giờ VN mỗi ngày, chưa bị trùng với video đã lên lịch),
    trả về chuẩn UTC ISO-8601 `YYYY-MM-DDTHH:MM:SSZ` theo yêu cầu của YouTube Data API v3.
    """
    try:
        hh, mm = [int(x) for x in schedule_time_vn.strip().split(":", 1)]
    except Exception:
        hh, mm = 19, 0

    occupied_dates = set()
    for iso_str in existing_publish_isos or []:
        try:
            dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(VN_TZ)
            occupied_dates.add(dt.date())
        except Exception:
            continue

    now_vn = datetime.now(VN_TZ)
    candidate_vn = now_vn.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if candidate_vn <= now_vn + timedelta(minutes=20):
        candidate_vn += timedelta(days=1)

    while candidate_vn.date() in occupied_dates:
        candidate_vn += timedelta(days=1)

    return candidate_vn.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_publish_at_utc(raw_value: Optional[str]) -> Optional[str]:
    """Chuyển chuỗi ngày giờ người dùng nhập (local VN hoặc ISO) về đúng chuẩn UTC `YYYY-MM-DDTHH:MM:SSZ`."""
    if not raw_value or not raw_value.strip():
        return None
    s = raw_value.strip()
    if s.endswith("Z"):
        return s
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=VN_TZ)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class YouTubeClient:
    def __init__(self, youtube_service: Any, settings: Dict[str, Any]) -> None:
        self.service = youtube_service
        self.settings = settings

    def upload_video_resumable(
        self,
        video_path: Path,
        title: str,
        description: str,
        tags: List[str],
        privacy_status: str = "unlisted",
        publish_at_utc: Optional[str] = None,
        category_id: Optional[str] = None,
        progress_cb: Optional[Callable[[int], None]] = None,
    ) -> Dict[str, Any]:
        """Upload video bằng Resumable Upload kèm Exponential Backoff Retry."""
        if not video_path.exists():
            raise FileNotFoundError(f"Không tìm thấy file video: {video_path}")

        norm_publish_at = normalize_publish_at_utc(publish_at_utc)
        # Quy tắc bắt buộc của YouTube API: Nếu dùng publishAt thì privacyStatus phải là "private"
        effective_privacy = "private" if norm_publish_at else (privacy_status or "unlisted").lower()
        if effective_privacy not in ("public", "unlisted", "private"):
            effective_privacy = "unlisted"

        status_body: Dict[str, Any] = {
            "privacyStatus": effective_privacy,
            "selfDeclaredMadeForKids": False,
        }
        if norm_publish_at:
            status_body["publishAt"] = norm_publish_at

        lang = self.settings.get("default_language", "vi")
        body = {
            "snippet": {
                "title": title[:100],
                "description": description[:4950],
                "tags": tags,
                "categoryId": str(category_id or self.settings.get("default_category_id", "27")),
                "defaultLanguage": lang,
                "defaultAudioLanguage": lang,
            },
            "status": status_body,
        }

        chunk_bytes = max(1, int(self.settings.get("chunk_size_mb", 8))) * 1024 * 1024
        media = MediaFileUpload(str(video_path), chunksize=chunk_bytes, resumable=True)
        request = self.service.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
        )

        response = None
        retry = 0
        max_retries = 7
        while response is None:
            try:
                status, response = request.next_chunk()
                retry = 0
                if status and progress_cb:
                    progress_cb(int(status.progress() * 100))
            except HttpError as exc:
                if exc.resp.status in RETRIABLE_STATUS_CODES and retry < max_retries:
                    retry += 1
                    sleep_s = min(60.0, (2 ** retry) + random.uniform(0.2, 1.2))
                    time.sleep(sleep_s)
                    continue
                raise
            except (socket.timeout, TimeoutError, ConnectionError, OSError) as exc:
                if retry < max_retries:
                    retry += 1
                    sleep_s = min(60.0, (2 ** retry) + random.uniform(0.2, 1.2))
                    time.sleep(sleep_s)
                    continue
                raise RuntimeError(f"Mất kết nối quá {max_retries} lần khi đang upload YouTube: {exc}") from exc

        if progress_cb:
            progress_cb(100)

        video_id = response["id"]
        return {
            "video_id": video_id,
            "youtube_url": f"https://youtu.be/{video_id}",
            "watch_url": f"https://www.youtube.com/watch?v={video_id}",
            "privacy_status": effective_privacy,
            "publish_at": norm_publish_at,
        }

    def set_thumbnail_safe(self, video_id: str, thumbnail_path: Path) -> Tuple[bool, Optional[str]]:
        """
        Gắn ảnh bìa lên video vừa đăng.
        Nếu kênh chưa xác minh SĐT (403), trả về cảnh báo nhẹ nhàng thay vì đánh hỏng cả video đã upload!
        """
        if not thumbnail_path.exists():
            return False, f"Không tìm thấy file ảnh bìa: {thumbnail_path}"
        try:
            media = MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg", resumable=False)
            self.service.thumbnails().set(videoId=video_id, media_body=media).execute()
            return True, None
        except HttpError as exc:
            if exc.resp.status == 403:
                return (
                    False,
                    "Kênh YouTube chưa bật tính năng xác minh SĐT (Intermediate features) nên YouTube từ chối gắn ảnh bìa qua API. "
                    f"Ảnh bìa đã được lưu sẵn tại '{thumbnail_path}' để bạn gắn tay hoặc xác minh kênh 1 lần tại YouTube Studio -> Cài đặt -> Kênh.",
                )
            return False, f"Không gắn được ảnh bìa qua API ({exc.resp.status}): {exc}"
        except Exception as exc:
            return False, f"Lỗi khi gắn ảnh bìa: {exc}"

    def add_to_playlist_safe(self, video_id: str, playlist_id: str) -> Tuple[bool, Optional[str]]:
        """Thêm video vào danh sách phát tương ứng của Nhóm."""
        pid = (playlist_id or "").strip()
        if not pid:
            return True, None
        try:
            self.service.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": pid,
                        "resourceId": {
                            "kind": "youtube#video",
                            "videoId": video_id,
                        },
                    }
                },
            ).execute()
            return True, None
        except Exception as exc:
            return False, f"Đã đăng video nhưng chưa thêm được vào Playlist '{pid}': {exc}"

    def list_my_playlists(self, max_results: int = 50) -> List[Dict[str, str]]:
        """Lấy danh sách Playlist của kênh để chọn nhanh trên giao diện Web Studio."""
        resp = (
            self.service.playlists()
            .list(part="snippet,contentDetails", mine=True, maxResults=max_results)
            .execute()
        )
        out: List[Dict[str, str]] = []
        for item in resp.get("items", []):
            pid = item.get("id", "")
            title = item.get("snippet", {}).get("title", pid)
            count = item.get("contentDetails", {}).get("itemCount", 0)
            out.append(
                {
                    "id": pid,
                    "title": title,
                    "item_count": count,
                    "url": f"https://www.youtube.com/playlist?list={pid}",
                }
            )
        return out
