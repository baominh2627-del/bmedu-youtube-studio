# -*- coding: utf-8 -*-
"""Module tích hợp tùy chọn Google Gemini API để viết đoạn giới thiệu bài học & gợi ý tags."""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, Optional, Tuple


def is_ai_configured() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


def generate_lesson_copy_with_ai(
    title: str,
    group_label: str,
    subject: str = "Vật Lý",
    session_badge: str = "",
    lesson_notes: str = "",
    model_name: str = "gemini-2.5-flash",
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Gọi Gemini API sinh đoạn giới thiệu bài học tự nhiên, 3 ý trọng tâm và tags SEO.
    Trả về (data_dict, error_message). Nếu không có key hoặc lỗi mạng -> trả (None, reason) để fallback offline.
    """
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None, "Chưa cấu hình GEMINI_API_KEY trong file .env hoặc tab Cấu hình."

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        prompt = f"""Bạn là trợ lý biên tập nội dung kênh YouTube giáo dục 'BM Education' (chuyên dạy Vật Lý & luyện đề THPT, ĐGNL HSA, TSA, V-ACT).
Hãy viết nội dung mô tả ngắn gọn, súc tích, chuẩn chuyên môn cho video bài học sau:
- Tiêu đề bài học: {title}
- Nhóm / Chuyên mục: {group_label}
- Môn học: {subject}
- Buổi / Ngày học: {session_badge or 'Không ghi rõ'}
- Ghi chú thêm của giáo viên: {lesson_notes or 'Không có'}

Trả về DUY NHẤT một chuỗi JSON hợp lệ (không bọc markdown) theo đúng cấu trúc sau:
{{
  "lesson_intro": "Đoạn mở đầu 2-3 câu giới thiệu rõ bài học này giúp học sinh nắm vững kiến thức gì, phù hợp ôn tập ra sao.",
  "lesson_bullets": [
    "Ý trọng tâm 1 của bài học",
    "Ý trọng tâm 2 của bài học",
    "Ý trọng tâm 3 (phương pháp giải / lưu ý tránh bẫy)"
  ],
  "hook_tag": "Cụm từ nhấn ngắn gọn 4-7 từ viết IN HOA để gắn lên ảnh bìa (VD: BẢN CHẤT & MẸO GIẢI NHANH)",
  "suggested_tags": ["tag 1", "tag 2", "tag 3", "tag 4", "tag 5"]
}}"""

        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.5,
                response_mime_type="application/json",
            ),
        )
        raw_text = (response.text or "").strip()
        # Làm sạch nếu model lỡ bọc ```json
        raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
        raw_text = re.sub(r"\s*```$", "", raw_text)
        parsed = json.loads(raw_text)
        if isinstance(parsed, dict) and parsed.get("lesson_intro"):
            return parsed, None
        return None, "Phản hồi AI không đúng định dạng JSON mong đợi."
    except Exception as exc:
        return None, f"Lỗi gọi Gemini API: {exc}"
