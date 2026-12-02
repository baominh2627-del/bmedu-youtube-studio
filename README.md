# 🎬 BM Education — YouTube Studio & Auto Uploader

Hệ thống **3-trong-1** giúp tự động tạo **Ảnh bìa YouTube chuẩn `1280×720` (`< 2MB`)**, biên soạn **Tiêu đề + Mô tả 4 khối (Nội dung bài học · Giới thiệu Web Luyện Đề · Playlist/Liên hệ · Hashtags) + Tin nhắn gửi Zalo lớp**, và **tự động tải video từ Google Drive đăng lên YouTube**.

---

## 🛠️ Cài đặt sau khi Clone (Máy mới)

```powershell
git clone https://github.com/baominh2627-del/bmedu-youtube-studio.git
cd bmedu-youtube-studio
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
*(Hệ thống dùng sẵn Microsoft Edge qua Playwright để xuất ảnh bìa; nếu máy chưa có Edge thì chạy thêm `.\.venv\Scripts\playwright.exe install chromium`.)*

---

## 🚀 Cách 1: Dùng ngay cho Chế độ Up Thủ Công (Không cần cài Google API)

Chỉ cần đúp chuột vào file:
- **`MO_YOUTUBE_STUDIO.bat`** *(hoặc `scripts\start_studio.bat`)*

Trình duyệt sẽ tự mở giao diện tại `http://127.0.0.1:8787` *(tự động nhảy sang cổng trống kế tiếp nếu cổng 8787 đang bận)*:
1. Chọn **Nhóm học** (hoặc dán nguyên tên file video như `BUỔI 31_10 - NHÓM LÝ 12 - 03_ ÔN TẬP GIỮA HỌC KÌ I.mp4` để hệ thống tự tách Nhóm, Buổi và Tiêu đề).
2. Xem **Live Preview Ảnh bìa 16:9** đổi màu tự động theo từng Nhóm.
3. Bấm **📥 Xuất Ảnh Bìa (.JPG) + Lưu Gói Text** để tải ảnh bìa về máy (đồng thời lưu trong `outputs/`) và bấm **📋 Copy 1 chạm** cho Tiêu đề, Mô tả, Tags, Tin nhắn Zalo.

---

## 🔗 Cách 2: Kết nối Google Drive & YouTube (1 lần duy nhất)

Để bật tính năng **Upload trực tiếp từ máy** hoặc **Tự động quét Google Drive → Đăng YouTube**:

1. Truy cập [Google Cloud Console](https://console.cloud.google.com/):
   - Tạo Project mới (hoặc chọn Project cá nhân) → Vào **APIs & Services → Library**, bật 2 API:
     - **Google Drive API**
     - **YouTube Data API v3**
2. Vào **OAuth consent screen**:
   - Chọn **External**, điền tên App (`BM Education Uploader`) và email của bạn.
   - **Quan trọng:** Bấm **Publish App (Chuyển sang In Production)** để `token.json` không bị hết hạn sau mỗi 7 ngày.
3. Vào **Credentials → Create Credentials → OAuth client ID**:
   - Application type: chọn **Desktop app** → Tải file JSON về, đổi tên thành **`credentials.json`** và đặt ngay vào thư mục `01_Scripts_Code/youtube_uploader/credentials.json`.
4. Trên giao diện Web Studio, bấm nút **🔗 Kết nối Google** ở góc trên phải (hoặc chạy `.venv\Scripts\python.exe main.py --auth`) để đăng nhập tài khoản kênh YouTube.
5. *(Lưu ý ảnh bìa YouTube)*: Vào **YouTube Studio → Cài đặt → Kênh → Điều kiện sử dụng tính năng**, đảm bảo mục **Tính năng bậc trung (Xác minh SĐT)** đã bật để YouTube cho phép gắn ảnh bìa tự động qua API.

---

## 🤖 Cách 3: Bật Tự động hóa 100% không cần đụng tay

1. Mở Web Studio → sang **Tab 2 (Hàng đợi Google Drive)** → bấm **📁 Tạo bộ thư mục Auto Queue trên Drive**.
   - Hệ thống sẽ tạo sẵn thư mục `YouTube_Auto_Queue_BMEducation` trên Google Drive gồm các thư mục con tương ứng từng nhóm (`NHOM_LY_12_03`, `NHOM_LY_11`, `NHOM_LY_10_01`, `GIA_SU_1_1`, `BAI_GIANG_CONG_KHAI`, `CHUA_DE_LUYEN_THI`) và thư mục lưu trữ `Da_Dang_YouTube`.
2. Cài lịch tự động chạy ngầm định kỳ mỗi 30 phút trên Windows bằng PowerShell:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\setup_scheduler.ps1 -Action install -IntervalMinutes 30
   ```
   *(Khi muốn gỡ lịch tự động: thay `-Action install` bằng `-Action remove`).*
3. Từ nay về sau: **Chỉ cần thả video vào đúng thư mục nhóm trên Google Drive**, máy sẽ tự nhận diện Nhóm + Tiêu đề → tự vẽ Ảnh bìa `1280×720` → tự sinh Mô tả bài học & giới thiệu Web luyện đề → tự tải và đăng lên YouTube (`unlisted` cho nhóm học / `public` cho bài giảng công khai) → tự chuyển file sang `Da_Dang_YouTube` và hiện thông báo góc màn hình kèm link YouTube!

---

## 💻 Các lệnh CLI hữu ích

```powershell
# Quét thử Drive (Dry-run, chỉ xem dự kiến chứ không tải/upload)
.\.venv\Scripts\python.exe main.py --dry-run

# Chạy tự động tối đa 3 video
.\.venv\Scripts\python.exe main.py --auto --limit 3

# Tạo gói Ảnh bìa + Mô tả nhanh từ dòng lệnh
.\.venv\Scripts\python.exe main.py --package --title "Phương trình Van der Waals" --group bai_giang_cong_khai
```
