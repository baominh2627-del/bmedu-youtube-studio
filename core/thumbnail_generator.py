# -*- coding: utf-8 -*-
"""Bộ sinh Ảnh bìa YouTube chuẩn 1280x720 (< 2MB) bằng HTML/CSS + Playwright (msedge) kèm fallback Pillow."""

from __future__ import annotations

import base64
import io
import mimetypes
import re
from pathlib import Path
from typing import Any, Dict, Optional

import cv2
from jinja2 import Environment, FileSystemLoader, select_autoescape
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = BASE_DIR / "templates" / "thumbnails"
FONTS_DIR = BASE_DIR / "assets" / "fonts"

THUMB_WIDTH = 1280
THUMB_HEIGHT = 720
MAX_THUMB_BYTES = 1_950_000  # Dưới ngưỡng 2MB của YouTube Data API


def file_to_data_uri(path: Optional[Path]) -> str:
    """Chuyển file ảnh/font local sang base64 data URI để cả iframe Live Preview lẫn Playwright đọc 100% offline."""
    if not path or not path.exists():
        return ""
    mime, _ = mimetypes.guess_type(str(path))
    if not mime:
        mime = "application/octet-stream"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def build_offline_font_css() -> str:
    """Nhúng bộ font Be Vietnam Pro local (nếu đã tải trong assets/fonts/) dưới dạng @font-face."""
    mapping = [
        ("BeVietnamPro-SemiBold.ttf", 600),
        ("BeVietnamPro-Bold.ttf", 700),
        ("BeVietnamPro-ExtraBold.ttf", 800),
    ]
    rules = []
    for fname, weight in mapping:
        fpath = FONTS_DIR / fname
        if fpath.exists() and fpath.stat().st_size > 10_000:
            b64 = base64.b64encode(fpath.read_bytes()).decode("ascii")
            rules.append(
                f"@font-face {{ font-family: 'Be Vietnam Pro'; src: url('data:font/ttf;base64,{b64}') format('truetype'); "
                f"font-weight: {weight}; font-style: normal; }}"
            )
    return "\n".join(rules)


_CACHED_FONT_CSS: Optional[str] = None


def get_font_css() -> str:
    global _CACHED_FONT_CSS
    if _CACHED_FONT_CSS is None:
        _CACHED_FONT_CSS = build_offline_font_css()
    return _CACHED_FONT_CSS


def extract_best_frame_data_uri(video_path: Path) -> str:
    """Trích tự động 1 khung hình sáng & rõ nét khoảng 20-30% thời lượng video để làm ảnh minh họa."""
    if not video_path.exists():
        return ""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return ""
    try:
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        best_frame = None
        best_score = -1.0
        ratios = [0.22, 0.35, 0.50] if total_frames > 30 else [0.0]
        for r in ratios:
            if total_frames > 0:
                cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(total_frames * r)))
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            brightness = float(gray.mean())
            sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            # Tránh frame tối đen ở đầu/cuối video
            penalty = 0.2 if (brightness < 20 or brightness > 248) else 1.0
            score = sharpness * penalty
            if score > best_score:
                best_score = score
                best_frame = frame

        if best_frame is None:
            return ""

        h, w = best_frame.shape[:2]
        target_w = 800
        if w > target_w:
            target_h = int(h * (target_w / w))
            best_frame = cv2.resize(best_frame, (target_w, target_h), interpolation=cv2.INTER_AREA)

        ok, buf = cv2.imencode(".jpg", best_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        if not ok:
            return ""
        b64 = base64.b64encode(buf.tobytes()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
    finally:
        cap.release()


def render_thumbnail_html(
    title: str,
    group: Dict[str, Any],
    brand_config: Dict[str, Any],
    logo_path: Optional[Path] = None,
    session_badge: str = "",
    hook_tag: str = "",
    sub_highlight: str = "",
    layout_override: Optional[str] = None,
    visual_image_path: Optional[Path] = None,
    visual_data_uri: str = "",
) -> str:
    """Render chuỗi HTML hoàn chỉnh của ảnh bìa (dùng trực tiếp cho Live Preview trên Web Studio & Playwright)."""
    layout = (layout_override or group.get("thumbnail_layout") or "class_session").strip()
    if layout not in ("class_session", "lecture_visual", "exam_focus"):
        layout = "class_session"

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template(f"{layout}.html")

    if not visual_data_uri and visual_image_path and visual_image_path.exists():
        ext = visual_image_path.suffix.lower()
        if ext in (".mp4", ".mov", ".mkv", ".webm"):
            visual_data_uri = extract_best_frame_data_uri(visual_image_path)
        else:
            visual_data_uri = file_to_data_uri(visual_image_path)

    eyebrow = (
        hook_tag.strip()
        or group.get("badge_subtitle", "").strip()
        or f"CHUYÊN ĐỀ {group.get('subject', 'VẬT LÝ').upper()}"
    )

    first_note_line = ""
    if sub_highlight.strip():
        first_line = sub_highlight.strip().splitlines()[0].lstrip("-•*+✅👉 ").strip()
        first_note_line = first_line[:95] + ("…" if len(first_line) > 95 else "")

    context = {
        "font_face_css": get_font_css(),
        "theme_color": group.get("theme_color", "#38BDF8"),
        "accent_color": group.get("accent_color", "#FBBF24"),
        "group_label": group.get("label", "BM EDUCATION"),
        "session_badge": session_badge.strip(),
        "eyebrow_text": eyebrow,
        "title": title.strip() or "Bài Giảng Mới",
        "sub_highlight": first_note_line,
        "brand_name": brand_config.get("brand_name", "BM Education"),
        "logo_data_uri": file_to_data_uri(logo_path),
        "website_short_display": brand_config.get("website_short_display", "bmstudy-vn.web.app"),
        "website_tagline": brand_config.get("website_tagline", "Luyện đề miễn phí: ĐGNL HSA · TSA · THPT"),
        "visual_data_uri": visual_data_uri,
    }
    return template.render(**context)


def _ensure_jpeg_under_2mb(png_or_img_bytes: bytes, output_path: Path) -> Path:
    """Chuyển sang JPEG sắc nét và đảm bảo dung lượng luôn < 1.95 MB theo chuẩn YouTube API."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(io.BytesIO(png_or_img_bytes)).convert("RGB")
    if im.size != (THUMB_WIDTH, THUMB_HEIGHT):
        im = im.resize((THUMB_WIDTH, THUMB_HEIGHT), Image.Resampling.LANCZOS)

    for quality in (93, 88, 82, 75):
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality, optimize=True)
        raw = buf.getvalue()
        if len(raw) <= MAX_THUMB_BYTES:
            output_path.write_bytes(raw)
            return output_path

    im.save(output_path, format="JPEG", quality=70)
    return output_path


def _fallback_pillow_render(
    title: str,
    group: Dict[str, Any],
    brand_config: Dict[str, Any],
    logo_path: Optional[Path],
    session_badge: str,
    output_path: Path,
) -> Path:
    """Fallback bằng Pillow thuần nếu trình duyệt headless gặp sự cố."""
    img = Image.new("RGB", (THUMB_WIDTH, THUMB_HEIGHT), (10, 15, 29))
    draw = ImageDraw.Draw(img)
    for y in range(THUMB_HEIGHT):
        r = int(10 + 10 * (y / THUMB_HEIGHT))
        g = int(15 + 14 * (y / THUMB_HEIGHT))
        b = int(29 + 28 * (y / THUMB_HEIGHT))
        draw.line([(0, y), (THUMB_WIDTH, y)], fill=(r, g, b))

    font_bold_path = str(FONTS_DIR / "BeVietnamPro-Bold.ttf")
    if not Path(font_bold_path).exists():
        font_bold_path = r"C:\Windows\Fonts\segoeuib.ttf"

    f_badge = ImageFont.truetype(font_bold_path, 26)
    f_title = ImageFont.truetype(font_bold_path, 62)
    f_footer = ImageFont.truetype(font_bold_path, 24)

    badge = group.get("label", "BM EDUCATION")
    if session_badge:
        badge = f"{badge}  ·  {session_badge}"
    draw.rounded_rectangle([60, 50, 620, 112], radius=28, fill=(20, 30, 55), outline=(56, 189, 248), width=3)
    draw.text((88, 64), badge, fill=(255, 255, 255), font=f_badge)

    if logo_path and logo_path.exists():
        lg = Image.open(logo_path).convert("RGBA")
        target_h = 54
        target_w = int(lg.width * (target_h / lg.height))
        lg = lg.resize((target_w, target_h), Image.Resampling.LANCZOS)
        img.paste(lg, (THUMB_WIDTH - target_w - 60, 54), lg)

    # Wrap title
    words = title.split()
    lines, cur = [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textlength(test, font=f_title) <= 1120:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    y_t = 230
    for line in lines[:3]:
        draw.text((64, y_t), line, fill=(255, 255, 255), font=f_title)
        y_t += 82

    web_txt = f"Web luyện đề miễn phí: {brand_config.get('website_short_display', 'bmstudy-vn.web.app')}  |  {brand_config.get('website_tagline', '')}"
    draw.rounded_rectangle([60, 615, 1060, 678], radius=16, fill=(15, 23, 42), outline=(251, 191, 36), width=2)
    draw.text((84, 632), web_txt[:80], fill=(251, 191, 36), font=f_footer)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return _ensure_jpeg_under_2mb(buf.getvalue(), output_path)


def safe_slug(text: str, max_len: int = 60) -> str:
    s = re.sub(r'[<>:"/\\|?*]+', "", text).strip()
    s = re.sub(r"\s+", "_", s)
    return s[:max_len] or "thumbnail"


def generate_thumbnail_file(
    title: str,
    group: Dict[str, Any],
    brand_config: Dict[str, Any],
    output_path: Path,
    logo_path: Optional[Path] = None,
    session_badge: str = "",
    hook_tag: str = "",
    sub_highlight: str = "",
    layout_override: Optional[str] = None,
    visual_image_path: Optional[Path] = None,
    visual_data_uri: str = "",
) -> Path:
    """Sinh file ảnh bìa JPG 1280x720 (<2MB) bằng Playwright (msedge) và lưu tại output_path."""
    html_str = render_thumbnail_html(
        title=title,
        group=group,
        brand_config=brand_config,
        logo_path=logo_path,
        session_badge=session_badge,
        hook_tag=hook_tag,
        sub_highlight=sub_highlight,
        layout_override=layout_override,
        visual_image_path=visual_image_path,
        visual_data_uri=visual_data_uri,
    )

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="msedge", headless=True)
            except Exception:
                browser = p.chromium.launch(headless=True)
            page = browser.new_page(
                viewport={"width": THUMB_WIDTH, "height": THUMB_HEIGHT},
                device_scale_factor=1,
            )
            page.set_content(html_str, wait_until="load")
            page.wait_for_timeout(80)
            png_bytes = page.screenshot(type="png", clip={"x": 0, "y": 0, "width": THUMB_WIDTH, "height": THUMB_HEIGHT})
            browser.close()
        return _ensure_jpeg_under_2mb(png_bytes, output_path)
    except Exception:
        return _fallback_pillow_render(
            title=title,
            group=group,
            brand_config=brand_config,
            logo_path=logo_path,
            session_badge=session_badge,
            output_path=output_path,
        )
