# -*- coding: utf-8 -*-
"""
CLI Entrypoint cho BM Education YouTube Studio & Auto Uploader.

Ví dụ sử dụng:
  1. Mở giao diện Local Web Studio:
     python main.py --serve --open-browser

  2. Tạo nhanh Ảnh bìa + Mô tả (Offline, không cần Google API):
     python main.py --package --title "Ôn tập Giữa Học Kì I" --group nhom_ly_12_03 --session "Buổi 31/10"

  3. Đăng nhập Google OAuth lần đầu:
     python main.py --auth

  4. Quét thử Google Drive (Dry-run, không tải và không upload):
     python main.py --dry-run

  5. Chạy tự động 100% (dành cho Windows Task Scheduler):
     python main.py --auto --limit 5
"""

from __future__ import annotations

import argparse
import json
import logging
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

import uvicorn

from core.config_manager import BASE_DIR
from core.drive_client import DriveClient
from core.pipeline import UploadPipeline

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


def setup_logging(logs_dir: Path) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "youtube_uploader.log"

    root_logger = logging.getLogger("youtube_uploader")
    root_logger.setLevel(logging.INFO)
    if root_logger.handlers:
        return

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    fh = RotatingFileHandler(str(log_file), maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)

    root_logger.addHandler(fh)
    root_logger.addHandler(ch)


def _is_studio_already_running(host: str, port: int) -> bool:
    """Kiểm tra xem cổng hiện tại có phải chính BM Education YouTube Studio đang chạy sẵn hay không."""
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/bootstrap", timeout=0.8) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                return isinstance(data, dict) and "brand" in data and "groups" in data
    except Exception:
        return False
    return False


def _is_port_available(host: str, port: int) -> bool:
    """Kiểm tra cổng hoàn toàn trống trên Windows (không có tiến trình lắng nghe và bind được ngay)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.3)
        if probe.connect_ex((host, port)) == 0:
            return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as binder:
        try:
            binder.bind((host, port))
            return True
        except OSError:
            return False


def resolve_serve_port(host: str, preferred_port: int, max_tries: int = 25) -> tuple[int, bool]:
    """
    Trả về (port, already_running_same_app).
    - Nếu BM Education Studio đã chạy sẵn ở preferred_port -> trả (preferred_port, True) để mở tab trình duyệt luôn.
    - Nếu bị app khác (VD radar.py) chiếm -> tự động tịnh tiến tìm cổng trống tiếp theo.
    """
    if _is_port_available(host, preferred_port):
        return preferred_port, False
    if _is_studio_already_running(host, preferred_port):
        return preferred_port, True

    for offset in range(1, max_tries + 1):
        cand = preferred_port + offset
        if _is_port_available(host, cand):
            return cand, False
        if _is_studio_already_running(host, cand):
            return cand, True

    raise RuntimeError(f"Không tìm thấy cổng trống nào trong dải {preferred_port}..{preferred_port + max_tries}.")


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="BM Education YouTube Studio & Auto Uploader CLI")
    p.add_argument("--serve", action="store_true", help="Khởi động giao diện Local Web Studio (FastAPI)")
    p.add_argument("--open-browser", action="store_true", help="Tự động mở trình duyệt khi chạy --serve")
    p.add_argument("--port", type=int, default=0, help="Cổng Web Studio (mặc định đọc từ settings.json: 8787)")

    p.add_argument("--package", action="store_true", help="Tạo gói Ảnh bìa + Mô tả offline từ dòng lệnh")
    p.add_argument("--title", type=str, default="", help="Tiêu đề bài học (dùng với --package)")
    p.add_argument("--group", type=str, default="", help="Mã ID nhóm (VD: nhom_ly_12_03)")
    p.add_argument("--session", type=str, default="", help="Buổi / Ngày học (VD: 'Buổi 31/10')")
    p.add_argument("--notes", type=str, default="", help="Ghi chú nội dung bài học")
    p.add_argument("--layout", type=str, default="", help="Mẫu ảnh bìa: class_session | lecture_visual | exam_focus")
    p.add_argument("--ai", action="store_true", help="Dùng Gemini AI gợi ý mô tả bài học")

    p.add_argument("--auth", action="store_true", help="Mở trình duyệt đăng nhập Google OAuth 2.0 (Drive + YouTube)")
    p.add_argument("--init-drive-queue", action="store_true", help="Tạo cây thư mục YouTube_Auto_Queue trên Drive")
    p.add_argument("--dry-run", action="store_true", help="Quét Drive và in danh sách video mới, không tải/upload")
    p.add_argument("--auto", action="store_true", help="Chạy tự động 100% các thư mục bật auto_upload")
    p.add_argument("--generate-only", action="store_true", help="Quét Drive nhưng chỉ xuất Ảnh bìa + Mô tả ra outputs/")
    p.add_argument("--limit", type=int, default=0, help="Giới hạn số video xử lý trong lần chạy này")
    p.add_argument("--folder", type=str, default="", help="Chỉ quét một thư mục/nhóm chỉ định")
    p.add_argument("--retry-failed", action="store_true", help="Thử lại các video từng bị trạng thái FAILED")
    return p


def main() -> int:
    args = build_arg_parser().parse_args()
    pipe = UploadPipeline(BASE_DIR)
    settings = pipe.cfg.get_settings()
    setup_logging(pipe.cfg.resolve_path(settings.get("logs_dir", "logs")))
    log = logging.getLogger("youtube_uploader")

    # 1. Chế độ mở Web Studio
    if args.serve:
        if str(BASE_DIR) not in sys.path:
            sys.path.insert(0, str(BASE_DIR))
        from server import app as fastapi_app

        host = settings.get("server_host", "127.0.0.1")
        preferred_port = args.port or int(settings.get("server_port", 8787))
        port, already_running = resolve_serve_port(host, preferred_port)
        url = f"http://{host}:{port}"

        if already_running:
            print(f"✅ BM Education YouTube Studio đã đang chạy sẵn tại: {url}")
            if args.open_browser:
                webbrowser.open(url)
            return 0

        if port != preferred_port:
            print(f"⚠️ Cổng {preferred_port} đang được ứng dụng khác sử dụng -> Tự động chuyển sang cổng trống: {port}")

        print(f"🚀 BM Education YouTube Studio đang chạy tại: {url}")
        if args.open_browser:
            threading.Thread(target=lambda: (time.sleep(1.0), webbrowser.open(url)), daemon=True).start()
        uvicorn.run(fastapi_app, host=host, port=port, log_level="info")
        return 0

    # 2. Chế độ xuất nhanh gói Ảnh bìa + Mô tả Offline
    if args.package:
        if not args.title.strip():
            print("❌ Vui lòng truyền --title \"Tên bài học\" khi dùng --package.")
            return 1
        pkg = pipe.generate_package(
            title=args.title,
            group_id=args.group or None,
            session_badge=args.session,
            lesson_notes=args.notes,
            layout_override=args.layout or None,
            use_ai=args.ai,
            save_files=True,
        )
        print("✅ ĐÃ TẠO XONG GÓI UPLOAD THỦ CÔNG!")
        print(f"  • Tiêu đề YouTube : {pkg['youtube_title']}")
        print(f"  • Ảnh bìa (1280x720): {pkg['thumbnail_path']}")
        print(f"  • File Mô tả & Tags : {pkg['metadata_txt_path']}")
        return 0

    # 3. Đăng nhập Google OAuth
    if args.auth:
        auth_mgr = pipe.get_auth_manager()
        auth_mgr.load_valid_credentials(allow_interactive=True)
        st = auth_mgr.get_status()
        print(f"✅ Đã xác thực thành công! Kênh: {st.get('channel_title')}")
        return 0

    # 4. Tạo cây thư mục hàng đợi tự động trên Google Drive
    if args.init_drive_queue:
        drive_service, _ = pipe.get_auth_manager().build_services(allow_interactive=True)
        d_client = DriveClient(drive_service, settings, pipe.cfg.get_groups())
        info = d_client.ensure_auto_queue_folders_on_drive()
        settings["auto_queue_root_folder_id"] = info["auto_queue_root_folder_id"]
        pipe.cfg.save_settings(settings)
        print("✅ Đã khởi tạo thư mục hàng đợi trên Google Drive:")
        print(f"  • Link thư mục: {info['folder_url']}")
        for sf, sf_id in info["subfolders"].items():
            print(f"    - {sf}: {sf_id}")
        return 0

    # 5. Chế độ Dry-run / Generate-only / Auto Upload từ Google Drive
    if args.dry_run or args.auto or args.generate_only:
        try:
            res = pipe.run_drive_batch(
                auto_only=bool(args.auto and not args.folder),
                dry_run=args.dry_run,
                generate_only=args.generate_only,
                limit=args.limit if args.limit > 0 else None,
                only_folder_filter=args.folder or None,
                retry_failed=args.retry_failed,
                allow_interactive_auth=not args.auto,
            )
        except Exception as exc:
            log.error("Không thể chạy tiến trình Drive: %s", exc)
            return 1

        if args.dry_run:
            print(f"=== KẾT QUẢ QUÉT THỬ (DRY-RUN) — Tìm thấy {res['total_found']} video mới ===")
            for idx, it in enumerate(res["items"], start=1):
                print(
                    f"  [{idx}] [{it['group_label']}] {it['youtube_title']} "
                    f"| File: {it['filename']} ({it['size_mb']} MB) | Privacy: {it['privacy_status']}"
                )
            return 0

        print(
            f"=== HOÀN TẤT: Đã xử lý {res['processed_count']} video "
            f"(Thành công: {res['uploaded_count']}, Lỗi: {res['failed_count']}) ==="
        )
        return 0 if res["failed_count"] == 0 else 2

    # Nếu không truyền cờ nào -> nhắc hướng dẫn ngắn gọn
    build_arg_parser().print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
