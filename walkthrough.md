# Flash Player Game Assistant - Walkthrough

## Tổng quan

Đã xây dựng hoàn chỉnh phần mềm hỗ trợ chơi game Flash với **11 files**, **6 modules**, giao diện dark theme.

## Cấu trúc project

```
vpt/
├── main.py                    # Entry point
├── requirements.txt           # 8 dependencies
├── flash.exe                  # Adobe Flash Player
├── config/
│   ├── __init__.py
│   └── settings.py           # JSON config management
├── core/
│   ├── __init__.py
│   ├── window_manager.py     # Window detection (Win32 API)
│   ├── screen_capture.py     # Screenshot + template matching
│   ├── input_simulator.py    # Keyboard/mouse with jitter
│   ├── auto_actions.py       # Auto clicker, key, macro
│   └── memory_reader.py      # Memory scanner (tự động tìm địa chỉ)
├── gui/
│   ├── __init__.py
│   └── app.py                # Tkinter dark theme GUI
└── utils/
    ├── __init__.py
    └── logger.py             # Rotating file + console logger
```

## Các file đã tạo

| File | Mô tả |
|------|--------|
| [main.py](file:///c:/Users/lllll/OneDrive/Máy tính/vpt/main.py) | Entry point với CLI args `--dry-run`, `--debug` |
| [settings.py](file:///c:/Users/lllll/OneDrive/Máy tính/vpt/config/settings.py) | Config manager, đọc/ghi JSON |
| [logger.py](file:///c:/Users/lllll/OneDrive/Máy tính/vpt/utils/logger.py) | Logger với rotation |
| [window_manager.py](file:///c:/Users/lllll/OneDrive/Máy tính/vpt/core/window_manager.py) | Tìm cửa sổ Flash Player |
| [screen_capture.py](file:///c:/Users/lllll/OneDrive/Máy tính/vpt/core/screen_capture.py) | Chụp màn hình + template matching |
| [input_simulator.py](file:///c:/Users/lllll/OneDrive/Máy tính/vpt/core/input_simulator.py) | Mô phỏng chuột/bàn phím |
| [auto_actions.py](file:///c:/Users/lllll/OneDrive/Máy tính/vpt/core/auto_actions.py) | Auto clicker, key presser, macro |
| [memory_reader.py](file:///c:/Users/lllll/OneDrive/Máy tính/vpt/core/memory_reader.py) | Memory scanner tự động |
| [app.py](file:///c:/Users/lllll/OneDrive/Máy tính/vpt/gui/app.py) | GUI dark theme 5 tabs |
| [requirements.txt](file:///c:/Users/lllll/OneDrive/Máy tính/vpt/requirements.txt) | Dependencies |

---

## Cách chạy

```bash
# 1. Cài dependencies (đã chạy thành công)
python -m pip install -r requirements.txt

# 2. Test mode (không gửi input thật)
python main.py --dry-run

# 3. Chạy thật
python main.py

# 4. Debug logging
python main.py --debug
```

---

## Tính năng chi tiết

### 1. Window Detection
- Tự động tìm `flash.exe` theo process name hoặc window title
- Hiển thị PID, kích thước, vị trí cửa sổ
- Tự động refresh trạng thái mỗi 2 giây

### 2. Screen Capture
- Chụp toàn bộ cửa sổ game hoặc vùng chỉ định
- Lưu ảnh với timestamp vào folder `screenshots/`
- **Template Matching**: tìm hình ảnh mẫu trong game (OpenCV)

### 3. Input Simulator
- Click chuột, nhấn phím, kéo thả
- Hỗ trợ hotkey combo (Ctrl+A, etc.)
- **Random jitter** ±3px và delay ngẫu nhiên

### 4. Auto Actions
- **Auto Clicker**: click liên tục với delay configurable
- **Auto Key Presser**: nhấn phím liên tục (sequence/random)
- **Macro Recorder**: ghi và phát lại chuỗi hành động

### 5. Memory Scanner (thay thế Cheat Engine)
- **First Scan**: quét toàn bộ bộ nhớ process tìm giá trị
- **Next Scan**: lọc kết quả khi giá trị thay đổi trong game
- Hỗ trợ: int32, uint32, int16, float, double, byte
- Đọc giá trị tại địa chỉ cụ thể

### 6. Emergency Stop
- **F12**: dừng tất cả auto actions ngay lập tức
- Hoạt động như global hotkey (bất kỳ đâu)

---

## Hướng dẫn sử dụng Memory Scanner

1. Mở flash.exe với game, ví dụ HP = 100
2. Trong GUI → Tab Memory → Click **Connect to Process**
3. Nhập `100`, chọn `int32`, click **First Scan**
4. Quay lại game, để HP giảm xuống 85
5. Nhập `85`, click **Next Scan** 
6. Lặp lại bước 4-5 cho đến khi còn 1-3 địa chỉ
7. Đó là địa chỉ HP trong bộ nhớ!

> [!NOTE]
> Memory Scanner cần quyền **Administrator** để đọc bộ nhớ process khác.

---

## Verification

- ✅ All modules import successfully (`python -c "import main"`)
- ✅ All dependencies installed (pyautogui, pywin32, mss, opencv, numpy, keyboard, Pillow, psutil)
- ✅ Dry-run mode supported via `--dry-run` flag
- ✅ F12 emergency stop registered as global hotkey
