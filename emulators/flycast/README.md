# 🌀 Flycast v2.7 — Mod Fast GD-ROM (`v2.7-1-g44e4c7b50`)

Bản mod cho giả lập Sega Dreamcast / Naomi / Atomiswave **Flycast v2.7** trên Android:

## ✨ Thay đổi chính
1. **Bật sẵn mặc định `Fast GD-ROM` (`config::FastGDRomLoad = true`):**
   - Bỏ qua giới hạn tốc độ đọc đĩa GD-ROM vật lý `1.8 MB/s` trong hàm `getGDROMTicks()` (`core/hw/gdrom/gdromv3.cpp`), trả về ngay `512` chu kỳ SH4 cho mỗi khối DMA — giúp giảm mạnh thời gian nạp màn chơi (loading screen) trên Dreamcast.
2. **Bổ sung nút bật/tắt trực tiếp trên giao diện (`Settings → Advanced → Other → Fast GD-ROM`):**
   - Flycast bản độc lập (Standalone ImGui) vốn ẩn `FastGDRomLoad` khỏi menu cài đặt (chỉ có trong core Libretro hoặc sửa tay file `emu.cfg`).
   - Bản mod này gắn trực tiếp checkbox **`Fast GD-ROM`** (kèm chú thích `Speed up GD-ROM loading`) vào mục **Settings → Advanced → Other**, hỗ trợ lưu vào `emu.cfg` cũng như cấu hình riêng từng game (**Make Game Config**) nếu gặp một số ít game kén tốc độ đọc đĩa cần tắt về chuẩn gốc.
3. **Hỗ trợ đầy đủ cả 4 kiến trúc CPU (`Universal APK`):**
   - Đã patch mã máy `libflycast.so` cho cả `arm64-v8a`, `armeabi-v7a`, `x86`, và `x86_64`, đồng thời giữ nguyên 100% các thư viện hook đi kèm (`libmain_hook.so`, `libfile_redirect_hook.so`, `libgsl_alloc_hook.so`, `libhook_impl.so`, `libswappy.so`).
   - Đã căn chỉnh `zipalign` và ký số chuẩn **RSA-2048 (`v1` + `v2` + `v3`)** cho Android 5.0 → Android 16+.

## 🛠️ Cách tự build lại từ APK gốc
```bash
python3 emulators/flycast/patch_flycast_fastgdrom.py \
  --input flycast-2.7.apk \
  --output releases/Flycast_v2.7_FastGDROM_Universal.apk
```

## ⚠️ Lưu ý khi cài đặt
- Do APK được ký lại bằng chữ ký mới, nếu máy đang cài sẵn Flycast bản cũ, hãy **sao lưu thư mục save/VMU/state** rồi **gỡ bản cũ trước khi cài bản mới**.
