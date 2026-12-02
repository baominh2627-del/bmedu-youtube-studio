# -*- coding: utf-8 -*-
"""Bộ dựng Tiêu đề (<=100 ký tự), Mô tả 4 khối (Bài học + Web luyện đề + Liên hệ + Hashtags), Tags & Tin nhắn Zalo."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from core.parser import strip_accents


def truncate_youtube_title(text: str, max_len: int = 100) -> str:
    """Giới hạn tiêu đề YouTube tối đa 100 ký tự mà không cắt ngang giữa từ."""
    clean = re.sub(r"\s+", " ", text).strip()
    if len(clean) <= max_len:
        return clean

    # Thử bỏ hậu tố ' | BM Education' nếu quá dài
    without_brand = re.sub(r"\s*\|\s*[^|]+$", "", clean).strip()
    if len(without_brand) <= max_len and len(without_brand) >= 20:
        return without_brand

    cut = clean[: max_len - 1]
    last_space = cut.rfind(" ")
    if last_space > max_len // 2:
        cut = cut[:last_space]
    return cut.rstrip(" -|·,") + "…"


def find_matching_topic(title: str, lesson_notes: str, brand_config: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Tìm chủ đề khớp từ khóa trong brand_config.json để lấy tóm tắt chuyên môn & link đề luyện tập riêng."""
    combined = f"{title} {lesson_notes}".lower()
    combined_plain = strip_accents(combined)
    for item in brand_config.get("topic_quiz_links", []):
        for kw in item.get("keywords", []):
            kw_low = kw.lower().strip()
            kw_plain = strip_accents(kw_low)
            if kw_low and (kw_low in combined or kw_plain in combined_plain):
                return item
    return None


def parse_notes_to_bullets(lesson_notes: str) -> List[str]:
    """Tách ghi chú người dùng nhập thành danh sách gạch đầu dòng sạch đẹp."""
    if not lesson_notes or not lesson_notes.strip():
        return []
    lines: List[str] = []
    for raw in lesson_notes.splitlines():
        item = raw.strip().lstrip("-•*+✅👉 ").strip()
        if item:
            lines.append(item)
    return lines


def build_offline_lesson_section(
    title: str,
    group: Dict[str, Any],
    session_badge: str,
    lesson_notes: str,
    matched_topic: Optional[Dict[str, Any]],
) -> Tuple_str_list:
    """Sinh phần giới thiệu bài học thông minh ở chế độ Offline (0 cần API Key)."""
    group_label = group.get("label", "BM Education")
    subject = group.get("subject", "Vật Lý")
    privacy = group.get("privacy_status", "unlisted")

    if privacy == "unlisted" or session_badge:
        badge_part = f" ({session_badge})" if session_badge else ""
        intro = (
            f"Video ghi hình bài giảng chủ đề \"{title}\" dành cho học sinh {group_label}{badge_part} "
            f"tại hệ thống BM Education. Các em theo dõi kỹ từng phần phân tích bản chất {subject}, "
            f"ghi chép đầy đủ công thức và tự bấm dừng video để nháp lại các ví dụ vận dụng nhé!"
        )
    else:
        intro = (
            f"Bài giảng chuyên đề \"{title}\" ({subject} — BM Education) giúp bạn nắm chắc bản chất vật lý, "
            f"hệ thống hóa công thức cốt lõi và làm chủ phương pháp giải nhanh các dạng câu hỏi trắc nghiệm "
            f"theo cấu trúc đề thi mới nhất."
        )

    user_bullets = parse_notes_to_bullets(lesson_notes)
    if user_bullets:
        bullets = user_bullets
    else:
        bullets = []
        if matched_topic and matched_topic.get("topic_summary"):
            bullets.append(matched_topic["topic_summary"])
        else:
            bullets.append(f"Hệ thống hóa lý thuyết & công thức trọng tâm của bài học: {title}.")
        bullets.append("Phân tích chi tiết các dạng bài tập điển hình, mẹo xử lý nhanh và các bẫy sai lầm cần tránh.")
        bullets.append("Kết hợp luyện đề thực chiến ngay sau buổi học trên nền tảng BM Education để khắc sâu kiến thức.")

    return intro, bullets


# Type alias helper for clarity
Tuple_str_list = tuple[str, List[str]]


def build_metadata_package(
    title: str,
    group: Dict[str, Any],
    brand_config: Dict[str, Any],
    session_badge: str = "",
    lesson_notes: str = "",
    ai_data: Optional[Dict[str, Any]] = None,
    youtube_url: str = "",
    custom_tags: Optional[List[str]] = None,
    privacy_override: Optional[str] = None,
    publish_at: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Trả về trọn gói Metadata sẵn sàng cho cả Up thủ công (Copy 1 chạm) lẫn Auto Upload YouTube API:
      - youtube_title (<= 100 ký tự)
      - description (4 khối: Bài học + Web luyện đề + Danh sách phát/Liên hệ + Hashtags)
      - tags (list <= 500 ký tự tổng)
      - tags_csv (chuỗi phẩy để copy nhanh vào YouTube Studio)
      - zalo_message (tin nhắn gửi nhóm lớp)
      - privacy_status, publish_at, playlist_id
    """
    clean_title = title.strip() or "Bài Giảng Mới"
    group_label = group.get("label", "BM Education")
    session_clean = session_badge.strip()
    session_suffix = f" ({session_clean})" if session_clean else ""

    title_tpl = group.get("title_template", "{title} | BM Education")
    raw_yt_title = title_tpl.format(
        group_label=group_label,
        title=clean_title,
        session_badge=session_clean,
        session_suffix=session_suffix,
        brand_name=brand_config.get("brand_name", "BM Education"),
    )
    raw_yt_title = re.sub(r"\(\s*\)", "", raw_yt_title)
    youtube_title = truncate_youtube_title(raw_yt_title, max_len=100)

    matched_topic = find_matching_topic(clean_title, lesson_notes, brand_config)

    # Khối 1: Nội dung bài học (ưu tiên AI nếu có, ngược lại dùng Offline thông minh)
    if ai_data and ai_data.get("lesson_intro"):
        lesson_intro = ai_data["lesson_intro"].strip()
        user_bullets = parse_notes_to_bullets(lesson_notes)
        lesson_bullets = user_bullets or [str(b).strip() for b in ai_data.get("lesson_bullets", []) if str(b).strip()]
    else:
        lesson_intro, lesson_bullets = build_offline_lesson_section(
            title=clean_title,
            group=group,
            session_badge=session_clean,
            lesson_notes=lesson_notes,
            matched_topic=matched_topic,
        )

    bullets_block = "\n".join(f"✅ {b}" for b in lesson_bullets) if lesson_bullets else ""

    # Khối 2: Giới thiệu Web Luyện Đề BM Education
    web_url = brand_config.get("website_url", "https://bmstudy-vn.web.app/").strip()
    highlights = brand_config.get("website_highlights", [])
    highlights_text = "\n".join(f"• {h}" for h in highlights)

    related_quiz_line = ""
    if matched_topic and matched_topic.get("url"):
        q_label = matched_topic.get("label", "Làm đề luyện tập chuyên đề này ngay")
        q_url = matched_topic.get("url", web_url)
        related_quiz_line = f"\n🔥 {q_label}: {q_url}"

    web_section = (
        f"🚀 WEB LUYỆN ĐỀ TRỰC TUYẾN MIỄN PHÍ — {brand_config.get('brand_name', 'BM Education').upper()}\n"
        f"Luyện tập thực chiến ngay sau bài giảng với phòng thi bấm giờ chuẩn thi thật, chấm điểm tự động & lời giải chi tiết:\n"
        f"👉 Truy cập ngay: {web_url}\n"
        f"{highlights_text}"
        f"{related_quiz_line}"
    )

    # Khối 3: Danh sách phát & Liên hệ
    playlist_id = group.get("youtube_playlist_id", "").strip()
    playlist_url = group.get("youtube_playlist_url", "").strip()
    if not playlist_url and playlist_id:
        playlist_url = f"https://www.youtube.com/playlist?list={playlist_id}"

    contact_lines: List[str] = [f"• Chuyên mục / Nhóm học: {group_label}"]
    if playlist_url:
        contact_lines.append(f"• Xem trọn bộ danh sách phát của nhóm: {playlist_url}")
    zalo = brand_config.get("zalo_contact", "").strip()
    if zalo:
        contact_lines.append(f"• Tư vấn khóa học & Hỗ trợ tài khoản luyện đề (Zalo): {zalo}")
    contact_lines.append("• Đừng quên nhấn Like 👍 và Đăng ký kênh BM Education để nhận thông báo bài giảng mới nhất nhé!")
    contact_section = "📚 DANH SÁCH PHÁT & LIÊN HỆ\n" + "\n".join(contact_lines)

    # Khối 4: Hashtags
    hashtags_list = group.get("hashtags", ["#BMEducation", "#VatLy", "#OnThiTHPT", "#WebLuyenDe"])
    hashtags_line = " ".join(hashtags_list)

    description_parts = [
        f"📌 NỘI DUNG BÀI HỌC\n{lesson_intro}" + (f"\n\n{bullets_block}" if bullets_block else ""),
        "━━━━━━━━━━━━━━━━━━━━━━\n" + web_section,
        "━━━━━━━━━━━━━━━━━━━━━━\n" + contact_section,
        hashtags_line,
    ]
    description = "\n\n".join(description_parts).strip()

    # Hợp nhất Tags (giới hạn tổng độ dài YouTube <= 480 ký tự an toàn)
    raw_tags: List[str] = []
    for src in (
        custom_tags or [],
        (ai_data.get("suggested_tags", []) if ai_data else []),
        group.get("default_tags", []),
        [clean_title, group_label, "BM Education", "Web luyện đề miễn phí", brand_config.get("website_short_display", "bmstudy-vn.web.app")],
    ):
        for t in src:
            t_clean = str(t).strip().replace("#", "")
            if t_clean and len(t_clean) <= 60 and t_clean.lower() not in [x.lower() for x in raw_tags]:
                raw_tags.append(t_clean)

    final_tags: List[str] = []
    running_chars = 0
    for tag in raw_tags:
        cost = len(tag) + (2 if " " in tag else 0) + 1
        if running_chars + cost > 460:
            break
        final_tags.append(tag)
        running_chars += cost

    # Tin nhắn gửi nhóm Zalo lớp
    yt_link_placeholder = youtube_url.strip() or "[Dán link YouTube sau khi đăng]"
    header_badge = f"{session_clean} - {group_label}" if session_clean else group_label
    zalo_message = (
        f"📺 [BM Education] Video bài giảng: {header_badge}\n"
        f"📌 Chủ đề: {clean_title}\n"
        f"🔗 Link xem video: {yt_link_placeholder}\n"
        f"📝 Luyện thêm đề thi thử miễn phí tại: {web_url}"
    )

    privacy_final = (privacy_override or group.get("privacy_status") or "unlisted").lower()

    return {
        "youtube_title": youtube_title,
        "clean_title": clean_title,
        "group_id": group.get("id", ""),
        "group_label": group_label,
        "session_badge": session_clean,
        "description": description,
        "tags": final_tags,
        "tags_csv": ", ".join(final_tags),
        "zalo_message": zalo_message,
        "privacy_status": privacy_final,
        "publish_at": publish_at,
        "playlist_id": playlist_id,
        "matched_topic_label": matched_topic.get("label", "") if matched_topic else "",
        "suggested_hook_tag": (ai_data.get("hook_tag", "") if ai_data else ""),
    }
