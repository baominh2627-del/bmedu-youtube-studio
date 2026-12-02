# -*- coding: utf-8 -*-
"""Bộ phân tích thông minh tách Nhóm, Buổi/Ngày, Tiêu đề từ Sidecar JSON, Thư mục con hoặc Tên file."""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ACRONYMS_UPPER = {
    "GHKI", "GHKII", "HKI", "HKII", "GHK1", "GHK2", "HK1", "HK2",
    "THPT", "THPTQG", "HSA", "TSA", "V-ACT", "VACT", "ĐGNL", "DGNL", "ĐGTD",
    "BT", "BTVN", "VD", "VDC", "P1", "P2", "P3", "UET", "VIP", "HSG", "2K9", "2K10", "2K11"
}

NOISE_SUFFIX_PATTERNS = [
    r"(?:^|[_\-\s]+)BM\s*Education(?=$|[_\-\s]+)",
    r"(?:^|[_\-\s]+)1080p(?=$|[_\-\s]+)",
    r"(?:^|[_\-\s]+)720p(?=$|[_\-\s]+)",
    r"(?:^|[_\-\s]+)4k(?=$|[_\-\s]+)",
    r"(?:^|[_\-\s]+)TikTok(?=$|[_\-\s]+)",
    r"(?:^|[_\-\s]+)CHỈNH\s*SỬA(?=$|[_\-\s]+)",
    r"(?:^|[_\-\s]+)CHINH\s*SUA(?=$|[_\-\s]+)",
    r"(?:^|[_\-\s]+)HOÀN\s*CHỈNH(?=$|[_\-\s]+)",
    r"(?:^|[_\-\s]+)HOAN\s*CHINH(?=$|[_\-\s]+)",
    r"(?:^|[_\-\s]+)fixed(?=$|[_\-\s]+)",
    r"(?:^|[_\-\s]+)GỐC(?=$|[_\-\s]+)",
    r"^VIDEO\s+CHỈNH\s+SỬA[_\-\s]*",
    r"^VIDEO[_\-\s]+",
]

UNACCENTED_VI_FIXES = {
    "phuong trinh van der waals": "Phương Trình Van der Waals",
    "can bang nhiet": "Cân Bằng Nhiệt",
    "khi ly tuong": "Khí Lý Tưởng",
    "giai cau 16 chi tiet": "Giải Chi Tiết Câu 16",
    "giai cau16 chi tiet": "Giải Chi Tiết Câu 16",
    "giai cau16 hoan chinh": "Giải Hoàn Chỉnh Câu 16",
    "buoi 1": "Buổi 1",
}


def strip_accents(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def should_skip_video(
    filename: str,
    size_bytes: Optional[int],
    settings: Dict[str, Any],
    bypass_size_check: bool = False,
) -> Tuple[bool, str]:
    """Kiểm tra xem file video có phải file rác / file tạm cần bỏ qua không."""
    ext = os.path.splitext(filename)[1].lower()
    allowed_exts = [e.lower() for e in settings.get("allowed_extensions", [".mp4", ".mov", ".mkv"])]
    if allowed_exts and ext not in allowed_exts:
        return True, f"Đuôi file '{ext}' không nằm trong danh sách cho phép ({', '.join(allowed_exts)})"

    lower_name = filename.lower()
    for prefix in settings.get("exclude_prefixes", []):
        if lower_name.startswith(prefix.lower()):
            return True, f"Bị loại theo tiền tố rác '{prefix}'"

    for sub in settings.get("exclude_substrings", []):
        if sub.lower() in lower_name:
            return True, f"Bị loại theo chuỗi nháp '{sub}'"

    min_mb = float(settings.get("min_size_mb", 5.0))
    if not bypass_size_check and size_bytes is not None and min_mb > 0:
        size_mb = size_bytes / (1024 * 1024)
        if size_mb < min_mb:
            return True, f"Dung lượng {size_mb:.2f} MB nhỏ hơn ngưỡng tối thiểu {min_mb:.1f} MB"

    return False, ""


def smart_format_title(raw_title: str) -> str:
    """Làm sạch tiêu đề từ tên file: chuẩn hóa dấu câu, viết hoa chữ cái đầu & giữ nguyên từ viết tắt."""
    t = raw_title.strip()
    # Chạy lặp để bóc hết nhiều hậu tố nối tiếp như _BMEducation_1080p
    for _ in range(2):
        for pat in NOISE_SUFFIX_PATTERNS:
            t = re.sub(pat, " ", t, flags=re.IGNORECASE)

    # Thay dấu gạch dưới bằng khoảng trắng nếu không nằm trong công thức
    t = t.replace("_", " ")
    # Dọn ngoặc thừa bị gõ dư ở cuối như "(Linh))"
    while t.endswith("))") and t.count(")") > t.count("("):
        t = t[:-1]
    t = re.sub(r"\s+", " ", t).strip(" -–—·_.")

    lower_plain = strip_accents(t).lower()
    if lower_plain in UNACCENTED_VI_FIXES:
        return UNACCENTED_VI_FIXES[lower_plain]

    # Nếu chuỗi đang IN HOA TOÀN BỘ, chuyển sang Title Case thông minh nhưng giữ nguyên ACRONYMS
    letters = [c for c in t if c.isalpha()]
    if letters and sum(1 for c in letters if c.isupper()) / len(letters) > 0.78:
        words = t.split(" ")
        formatted_words: List[str] = []
        for idx, w in enumerate(words):
            clean_w = w.strip("()[]{},.:;-")
            upper_clean = clean_w.upper()
            if upper_clean in ACRONYMS_UPPER or re.match(r"^CÂU\s*\d+$", upper_clean):
                formatted_words.append(w.upper())
            elif upper_clean in ("VAN", "DER", "DE") and idx > 0:
                formatted_words.append(w.lower())
            elif upper_clean == "WAALS":
                formatted_words.append("Waals")
            elif upper_clean == "CYCLOTRON":
                formatted_words.append("Cyclotron")
            elif w.startswith("(") and len(w) > 1:
                formatted_words.append("(" + w[1:].capitalize())
            else:
                formatted_words.append(w.capitalize())
        t = " ".join(formatted_words)
        # Viết hoa chữ đầu sau dấu gạch ngang hoặc dấu hai chấm
        t = re.sub(r"([\-:–]\s+)([a-zà-ỹ])", lambda m: m.group(1) + m.group(2).upper(), t)

    return t or "Bài Giảng Mới"


def match_group(
    text_hint: str,
    groups: List[Dict[str, Any]],
    subfolder_name: Optional[str] = None,
    fallback_group_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Khớp nhóm dựa trên thư mục con (ưu tiên 1) hoặc từ khóa trong tên file (ưu tiên 2)."""
    if subfolder_name:
        sf_norm = strip_accents(subfolder_name).upper().strip()
        for g in groups:
            if strip_accents(g.get("drive_subfolder_name", "")).upper().strip() == sf_norm:
                return g
            if strip_accents(g.get("id", "")).upper().strip() == sf_norm:
                return g
            if strip_accents(g.get("label", "")).upper().strip() == sf_norm:
                return g

    hint_upper = text_hint.replace("_", " ").upper()
    hint_plain = strip_accents(hint_upper)

    # Ưu tiên khớp câu chữa đề nếu có "CÂU <số>" hoặc "GIẢI CÂU" hoặc "CHỮA ĐỀ"
    if re.search(r"\b(GIẢI\s+CÂU|CÂU\s+\d+|CHỮA\s+ĐỀ)\b", hint_upper):
        for g in groups:
            if g.get("id") == "chua_de_luyen_thi":
                return g

    best_group = None
    best_kw_len = 0
    for g in groups:
        for kw in g.get("filename_keywords", []):
            kw_u = kw.upper().strip()
            kw_p = strip_accents(kw_u)
            if kw_u and (kw_u in hint_upper or kw_p in hint_plain):
                if len(kw_u) > best_kw_len:
                    best_kw_len = len(kw_u)
                    best_group = g

    if best_group is not None:
        return best_group

    if fallback_group_id:
        for g in groups:
            if g.get("id") == fallback_group_id:
                return g

    return groups[0] if groups else {}


def parse_video_filename(
    filename: str,
    groups: List[Dict[str, Any]],
    subfolder_name: Optional[str] = None,
    fallback_group_id: Optional[str] = None,
    sidecar_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Phân tích tên file thành dictionary chuẩn:
      - title: Tiêu đề bài học sạch
      - group_id: ID nhóm
      - group_label: Tên hiển thị nhóm
      - session_badge: Ví dụ 'Buổi 31/10' hoặc 'Buổi 03' (rỗng nếu không có)
      - lesson_notes: Ghi chú nội dung bài học (nếu có trong sidecar)
      - hook_tag / subtitle / privacy_status / publish_at (từ sidecar hoặc mặc định nhóm)
    """
    stem = Path(filename).stem.strip()
    session_badge = ""
    extracted_group_hint = ""
    raw_lesson_part = stem

    # Mẫu 1: "BUỔI 31_10 - NHÓM LÝ 12 - 03_ ÔN TẬP GIỮA HỌC KÌ I"
    # hoặc "BUỔI 29_10 - LÝ 10 - CHỮA BT GHKI - LINH"
    m_buoi = re.match(
        r"^BU[ỔO]I\s*([0-9]{1,2}(?:[_\-/\.][0-9]{1,2})?)\s*[\-_–:]+\s*(.+)$",
        stem,
        flags=re.IGNORECASE,
    )
    if m_buoi:
        raw_date_or_num = m_buoi.group(1).replace("_", "/").replace("-", "/").replace(".", "/")
        session_badge = f"Buổi {raw_date_or_num}"
        rest = m_buoi.group(2).strip()

        # Tách phần tên nhóm ở đầu `rest` nếu có dấu `_` hoặc `-`
        # VD1: "NHÓM LÝ 12 - 03_ ÔN TẬP GIỮA HỌC KÌ I"
        if "_" in rest:
            left, right = rest.split("_", 1)
            if right.strip():
                extracted_group_hint = left.strip()
                raw_lesson_part = right.strip()
            else:
                raw_lesson_part = left.strip()
        else:
            # VD2: "LÝ 10 - CHỮA BT GHKI - LINH" hoặc "NHÓM LÝ 11 - DAO ĐỘNG ĐIỀU HÒA"
            m_grp = re.match(
                r"^((?:NHÓM\s+)?(?:VẬT\s+)?(?:LÝ|TOÁN|HÓA)\s*\d{1,2}(?:\s*-\s*\d{1,2})?)\s*[\-–:]+\s*(.+)$",
                rest,
                flags=re.IGNORECASE,
            )
            if m_grp:
                extracted_group_hint = m_grp.group(1).strip()
                raw_lesson_part = m_grp.group(2).strip()
            else:
                extracted_group_hint = rest
                raw_lesson_part = rest
    else:
        # Mẫu 2: "[Nhóm Lý 12 - 03] Ôn tập chương 1"
        m_bracket = re.match(r"^\[([^\]]+)\]\s*(.+)$", stem)
        if m_bracket:
            extracted_group_hint = m_bracket.group(1).strip()
            raw_lesson_part = m_bracket.group(2).strip()

    combined_hint = f"{extracted_group_hint} | {stem}"
    matched_group = match_group(
        text_hint=combined_hint,
        groups=groups,
        subfolder_name=subfolder_name,
        fallback_group_id=fallback_group_id,
    )

    clean_title = smart_format_title(raw_lesson_part)

    result: Dict[str, Any] = {
        "filename": filename,
        "title": clean_title,
        "group_id": matched_group.get("id", ""),
        "group_label": matched_group.get("label", "BM EDUCATION"),
        "session_badge": session_badge,
        "lesson_notes": "",
        "hook_tag": "",
        "subtitle": matched_group.get("badge_subtitle", ""),
        "thumbnail_layout": matched_group.get("thumbnail_layout", "class_session"),
        "privacy_status": matched_group.get("privacy_status", "unlisted"),
        "publish_at": None,
        "custom_tags": [],
    }

    # Tầng 1: Ghi đè bởi sidecar JSON nếu có
    if sidecar_data and isinstance(sidecar_data, dict):
        for key in (
            "title",
            "group_id",
            "session_badge",
            "lesson_notes",
            "hook_tag",
            "subtitle",
            "thumbnail_layout",
            "privacy_status",
            "publish_at",
        ):
            if sidecar_data.get(key) not in (None, ""):
                result[key] = sidecar_data[key]
        if sidecar_data.get("tags") and isinstance(sidecar_data["tags"], list):
            result["custom_tags"] = sidecar_data["tags"]
        if sidecar_data.get("group_id"):
            for g in groups:
                if g.get("id") == sidecar_data["group_id"]:
                    result["group_label"] = g.get("label", result["group_label"])
                    break

    return result
