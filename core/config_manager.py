# -*- coding: utf-8 -*-
"""Quản lý đọc/ghi cấu hình an toàn (atomic write) cho toàn hệ thống."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
BRAND_CONFIG_PATH = CONFIG_DIR / "brand_config.json"
GROUPS_CONFIG_PATH = CONFIG_DIR / "groups.json"
SETTINGS_CONFIG_PATH = CONFIG_DIR / "settings.json"
ENV_PATH = BASE_DIR / ".env"


def atomic_write_json(path: Path, data: Any) -> None:
    """Ghi file JSON theo cơ chế atomic (.tmp -> os.replace) chống hỏng file khi ngắt đột ngột."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default if default is not None else {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_dotenv_simple(env_path: Path = ENV_PATH) -> Dict[str, str]:
    """Đọc file .env nhẹ nhàng không cần thêm dependency python-dotenv."""
    values: Dict[str, str] = {}
    if not env_path.exists():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        values[k] = v
        if k and v and k not in os.environ:
            os.environ[k] = v
    return values


def save_env_key(key: str, value: str, env_path: Path = ENV_PATH) -> None:
    """Lưu hoặc cập nhật 1 biến trong .env (ví dụ GEMINI_API_KEY từ giao diện Web Studio)."""
    lines: List[str] = []
    found = False
    if env_path.exists():
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            stripped = raw_line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                k, _ = stripped.split("=", 1)
                if k.strip() == key:
                    lines.append(f"{key}={value}")
                    found = True
                    continue
            lines.append(raw_line)
    if not found:
        lines.append(f"{key}={value}")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if value:
        os.environ[key] = value
    elif key in os.environ:
        del os.environ[key]


class ConfigManager:
    """Truy xuất tập trung brand_config.json, groups.json, settings.json."""

    def __init__(self, base_dir: Path = BASE_DIR) -> None:
        self.base_dir = base_dir
        self.config_dir = base_dir / "config"
        load_dotenv_simple(base_dir / ".env")

    def get_brand(self) -> Dict[str, Any]:
        return read_json(self.config_dir / "brand_config.json", {})

    def save_brand(self, data: Dict[str, Any]) -> Dict[str, Any]:
        atomic_write_json(self.config_dir / "brand_config.json", data)
        return data

    def get_groups_data(self) -> Dict[str, Any]:
        return read_json(self.config_dir / "groups.json", {"groups": []})

    def get_groups(self) -> List[Dict[str, Any]]:
        return self.get_groups_data().get("groups", [])

    def get_group_by_id(self, group_id: Optional[str]) -> Dict[str, Any]:
        groups = self.get_groups()
        if group_id:
            for g in groups:
                if g.get("id") == group_id:
                    return g
        settings = self.get_settings()
        default_id = settings.get("default_group_id")
        for g in groups:
            if g.get("id") == default_id:
                return g
        return groups[0] if groups else {
            "id": "default",
            "label": "BM EDUCATION",
            "subject": "Vật Lý",
            "privacy_status": "unlisted",
            "thumbnail_layout": "class_session",
            "theme_color": "#38BDF8",
            "accent_color": "#FBBF24",
            "title_template": "{title} | BM Education",
            "default_tags": ["BM Education"],
            "hashtags": ["#BMEducation"],
        }

    def save_groups(self, groups: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        atomic_write_json(self.config_dir / "groups.json", {"groups": groups})
        return groups

    def upsert_group(self, group_obj: Dict[str, Any]) -> Dict[str, Any]:
        groups = self.get_groups()
        gid = group_obj.get("id", "").strip()
        if not gid:
            raise ValueError("Group 'id' không được để trống.")
        updated = False
        for idx, g in enumerate(groups):
            if g.get("id") == gid:
                groups[idx] = group_obj
                updated = True
                break
        if not updated:
            groups.append(group_obj)
        self.save_groups(groups)
        return group_obj

    def delete_group(self, group_id: str) -> bool:
        groups = self.get_groups()
        new_groups = [g for g in groups if g.get("id") != group_id]
        if len(new_groups) == len(groups):
            return False
        self.save_groups(new_groups)
        return True

    def get_settings(self) -> Dict[str, Any]:
        return read_json(self.config_dir / "settings.json", {})

    def save_settings(self, data: Dict[str, Any]) -> Dict[str, Any]:
        atomic_write_json(self.config_dir / "settings.json", data)
        return data

    def resolve_path(self, rel_or_abs: str) -> Path:
        p = Path(rel_or_abs)
        if p.is_absolute():
            return p
        # Thử tương đối từ BASE_DIR trước, sau đó từ CONFIG_DIR
        cand1 = (self.base_dir / p).resolve()
        if cand1.exists():
            return cand1
        cand2 = (self.config_dir / p).resolve()
        if cand2.exists():
            return cand2
        return cand1

    def get_logo_path(self) -> Optional[Path]:
        brand = self.get_brand()
        raw = brand.get("logo_path", "")
        if not raw:
            return None
        # Hỗ trợ đường dẫn tương đối từ thư mục youtube_uploader
        for base in (self.base_dir, self.config_dir, self.base_dir.parent.parent):
            cand = (base / raw).resolve()
            if cand.exists():
                return cand
        fallback = (self.base_dir / "assets" / "bm_logo_transparent.png").resolve()
        if fallback.exists():
            return fallback
        parent_fallback = (self.base_dir.parent.parent / "03_Tai_Nguyen_Goc" / "Logo_Va_Font" / "bm_logo_transparent.png").resolve()
        return parent_fallback if parent_fallback.exists() else None
