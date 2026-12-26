# 🌀 Flycast v2.7 — Mod Fast GD-ROM v2 Turbo (`v2.7-1-g44e4c7b50`)

Bản mod tăng tốc đọc đĩa **Fast GD-ROM (HLE + LLE Turbo)** cho giả lập Sega Dreamcast **Flycast v2.7** trên Android:

## ✨ Khắc phục triệt để lỗi gốc của Flycast 2.7 & Thay đổi chính
1. **Sửa lỗi HLE BIOS (`reios` — `core/reios/gdrom_hle.cpp`) bị khóa cứng tốc độ `1.8 MB/s`:**
   - Trong mã nguồn gốc Flycast 2.7 (commit `c860807fe`), chế độ **HLE BIOS** (chế độ mặc định trên Android khi không chép file `dc_boot.bin` rời, hoặc khi bật `HLE BIOS`) đã bỏ quên kiểm tra `config::FastGDRomLoad` và khóa cứng mỗi lần chỉ đọc `5` sector (`10 KB`) mất `1.000.000` chu kỳ SH4 (`1.8 MB/s`).
   - Bản **v2 Turbo** đã bơm mã máy trực tiếp vào cả `schedCallback` và `GDROM_HLE_ReadDMA` của `gdrom_hle.cpp` để khi bật **Fast GD-ROM**, mỗi chu kỳ `512` xung truyền tới **`512` sector (`1 MB`)** — nhanh gấp ~100.000 lần chu kỳ chờ gốc.
2. **Tăng tốc tối đa cả BIOS thật (`dc_boot.bin` — `core/hw/gdrom/gdromv3.cpp`):**
   - Nâng giới hạn khối truyền DMA trong `GDRomschd` từ `10 KB` lên **`1 MB` / `512` chu kỳ** khi bật **Fast GD-ROM**.
3. **Đổi khóa cấu hình mới (`Fast2DRomLoad`) & bật sẵn `ON` 100%:**
   - Tránh bị file `emu.cfg` cũ trên điện thoại (vốn đã lưu `FastGDRomLoad = no` từ bản Flycast cũ) ghi đè tắt mất tính năng.
   - Có nút bật/tắt trực tiếp tại **Settings → Advanced → Other → `Fast GD-ROM`** (tắt đi sẽ quay về đúng tốc độ `1.8 MB/s` chuẩn phần cứng cho các game hiếm kén tốc độ đọc đĩa).
4. **Hỗ trợ đủ 4 kiến trúc CPU (`arm64-v8a`, `armeabi-v7a`, `x86`, `x86_64`):**
   - Giữ nguyên toàn bộ thư viện hook gốc, căn chỉnh `zipalign` và ký chuẩn **RSA-2048 (`v1` + `v2` + `v3`)**.

## 🛠️ Cách tự build lại từ APK gốc
```bash
python3 emulators/flycast/patch_flycast_fastgdrom.py \
  --input flycast-2.7.apk \
  --output releases/Flycast_v2.7_FastGDROM_Universal.apk
```

## 💡 Lưu ý sử dụng
- Bản v2 này dùng **cùng chữ ký** với bản v1 vừa cài nên bạn có thể **cài đè trực tiếp** lên bản v1 (nếu đang ở bản Flycast gốc chưa mod thì gỡ bản gốc trước khi cài).
- Nếu bạn có chép BIOS thật (`dc_boot.bin`), đoạn video logo xoắn ốc SEGA ~10 giây lúc mới mở máy là hoạt ảnh BIOS (muốn bỏ qua cả đoạn logo khởi động này, hãy bật thêm dòng **`HLE BIOS`** ngay phía trên dòng **`Fast GD-ROM`** trong **Settings → Advanced → Other**).
