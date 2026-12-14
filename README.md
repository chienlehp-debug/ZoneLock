# ZoneLock (`v3.11`)

Tiện ích Windows quản lý chia vùng cửa sổ đa màn hình (Multi-Monitor Window Zoning), danh sách miễn trừ di chuyển tự do và lớp khóa chống thao tác nhầm (Read-Only Shield).

## Cấu trúc dự án

- `main.py` — Điểm khởi chạy ứng dụng & khay hệ thống (System Tray).
- `layout_engine.py`, `presets.py` — Động cơ chia lưới vùng màn hình & bộ bố cục dựng sẵn.
- `lock_manager.py`, `overlays.py`, `win32_api.py` — Quản lý khóa vùng, lớp phủ trực quan & Win32 Hook API.
- `ui_main_view.py`, `ui_dialogs.py`, `ui_theme.py`, `tray_icon.py` — Giao diện điều khiển & biểu tượng khay hệ thống.
- `build.bat`, `ZoneLock.spec`, `ZoneLock.iss` — Đóng gói PyInstaller trên `%TEMP%` NTFS và xuất bộ cài Inno Setup vào `..\Setup\App\ZoneLock\`.

## Chạy, Kiểm thử & Đóng gói

```powershell
# Chạy trực tiếp từ mã nguồn
python main.py

# Chạy kiểm thử tự động
python -m unittest discover -s tests -v

# Đóng gói thực thi
.\build.bat
```
