# -*- coding: utf-8 -*-
"""Xử lý xác thực OAuth 2.0 dùng chung cho cả Google Drive API v3 và YouTube Data API v3."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
]


class GoogleAuthManager:
    """Quản lý credentials.json -> token.json an toàn, không crash khi chưa cài đặt OAuth."""

    def __init__(self, credentials_path: Path, token_path: Path) -> None:
        self.credentials_path = credentials_path
        self.token_path = token_path

    def has_credentials_file(self) -> bool:
        return self.credentials_path.exists() and self.credentials_path.stat().st_size > 20

    def load_valid_credentials(self, allow_interactive: bool = False) -> Optional[Credentials]:
        creds: Optional[Credentials] = None
        if self.token_path.exists():
            try:
                creds = Credentials.from_authorized_user_file(str(self.token_path), SCOPES)
            except Exception:
                creds = None

        if creds and creds.valid:
            return creds

        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                self._save_token(creds)
                return creds
            except Exception:
                creds = None

        if not allow_interactive:
            return None

        if not self.has_credentials_file():
            raise FileNotFoundError(
                f"Chưa tìm thấy file '{self.credentials_path.name}' tại {self.credentials_path}. "
                f"Vui lòng tải OAuth Client ID (Desktop App) từ Google Cloud Console và đặt vào thư mục youtube_uploader."
            )

        flow = InstalledAppFlow.from_client_secrets_file(str(self.credentials_path), SCOPES)
        creds = flow.run_local_server(port=0, prompt="consent")
        self._save_token(creds)
        return creds

    def _save_token(self, creds: Credentials) -> None:
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.token_path.with_suffix(".json.tmp")
        tmp.write_text(creds.to_json(), encoding="utf-8")
        os.replace(tmp, self.token_path)

    def get_status(self) -> Dict[str, Any]:
        """Kiểm tra nhanh trạng thái đăng nhập Google để hiển thị trên Web Studio."""
        has_cred = self.has_credentials_file()
        creds = self.load_valid_credentials(allow_interactive=False)
        if not creds:
            return {
                "connected": False,
                "has_credentials_file": has_cred,
                "credentials_path": str(self.credentials_path),
                "channel_title": None,
                "channel_id": None,
                "message": (
                    "Đã có credentials.json — Bấm 'Kết nối tài khoản Google' để cấp quyền."
                    if has_cred
                    else "Chế độ Offline (Chưa có credentials.json — Tạo ảnh bìa & Mô tả thủ công vẫn hoạt động 100%)."
                ),
            }

        channel_title = None
        channel_id = None
        try:
            yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
            resp = yt.channels().list(part="snippet", mine=True).execute()
            items = resp.get("items", [])
            if items:
                channel_id = items[0].get("id")
                channel_title = items[0].get("snippet", {}).get("title")
        except Exception as exc:
            return {
                "connected": True,
                "has_credentials_file": has_cred,
                "credentials_path": str(self.credentials_path),
                "channel_title": None,
                "channel_id": None,
                "message": f"Đã có token nhưng không đọc được thông tin kênh: {exc}",
            }

        return {
            "connected": True,
            "has_credentials_file": has_cred,
            "credentials_path": str(self.credentials_path),
            "channel_title": channel_title or "Kênh YouTube cá nhân",
            "channel_id": channel_id,
            "message": f"Đã kết nối: {channel_title or 'Google Drive & YouTube'}",
        }

    def build_services(self, allow_interactive: bool = False) -> Tuple[Any, Any]:
        creds = self.load_valid_credentials(allow_interactive=allow_interactive)
        if not creds:
            raise RuntimeError(
                "Chưa xác thực Google OAuth. Hãy đặt credentials.json và bấm 'Kết nối Google' trên Web Studio hoặc chạy `python main.py --auth`."
            )
        drive_service = build("drive", "v3", credentials=creds, cache_discovery=False)
        youtube_service = build("youtube", "v3", credentials=creds, cache_discovery=False)
        return drive_service, youtube_service
