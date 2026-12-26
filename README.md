# 🎮 Project Việt Hóa Game APK Đa Engine (`viet-hoa-game-apk`)

Bộ công cụ & quy trình tự động **Việt hóa Game / Ứng dụng Android (`.apk`)**, đồng thời tự động nâng cấp tương thích **Android 11 → Android 16+** (mọi dòng chip 32-bit / 64-bit và kernel trang nhớ 16KB).

## 🕹️ Bản Game Đã Việt Hóa Hoàn Chỉnh

### 1. **EDGE v4.0.1 Full — Việt Hóa 100% (Android 11 – 16+)**
- 📥 **[TẢI NGAY EDGE_v4.0.1_VietHoa_Universal.apk (33 MB)](https://github.com/ksorungw-cell/viet-hoa-game-apk/raw/main/releases/EDGE_v4.0.1_VietHoa_Universal.apk)**
- **Chi tiết bản Việt hóa (`games/edge/`):**
  - Việt hóa toàn bộ 89 mục menu, hướng dẫn điều khiển, bảng tổng kết màn, xếp hạng và thông báo hệ thống (`assets/text_edge_jp.bin` + `libcgame.so`), giữ nguyên 6 ngôn ngữ phụ (`English`, `Français`, `Deutsch`, `Español`, `Italiano`, `Português`).
  - Tự động khởi động vào **Tiếng Việt** ngay lần mở đầu tiên trên mọi máy.
  - Tạo mới 4 bộ font Bitmap Unicode tiếng Việt sắc nét (`NotoSans-Bold` đầy đủ 299 ký tự hoa/thường có dấu tại `font_jp_1_0`, `1_5`, `2_0`, `big`).
  - Sửa lỗi nén `libstub.so` & bật `extractNativeLibs="true"`, căn chỉnh `zipalign` và ký chuẩn **RSA-2048 (v1 + v2 + v3)**.

### 2. **Flycast v2.7 (`v2.7-1-g44e4c7b50`) — Giả Lập Dreamcast Mod Fast GD-ROM + Tối Ưu Dimensity 6300**
- 📥 **[TẢI NGAY Flycast_v2.7_FastGDROM_Universal.apk (35 MB)](https://github.com/ksorungw-cell/viet-hoa-game-apk/raw/main/releases/Flycast_v2.7_FastGDROM_Universal.apk)**
- **Chi tiết bản Mod (`emulators/flycast/`):**
  - **Tối ưu chuyên sâu cho chip MediaTek Dimensity 6300 (`2× Cortex-A76 + Mali-G57 MC2`):** Khóa luồng giả lập SH4 lên cụm nhân lớn `Cortex-A76` (`CPU 6–7`), mặc định **Vulkan + Per-Strip Draw Merging**, đặt `MaxThreads = 2`, `AutoSkipFrame = Normal`, tắt `Stencil Shadows / Swappy Frame Pacing / Delay Swap` (áp dụng ngay lập tức kể cả khi đã có `emu.cfg` cũ).
  - **Fast GD-ROM Turbo (HLE + BIOS thật):** Sửa lỗi `gdrom_hle.cpp` của Flycast 2.7 và nâng khối truyền DMA lên **`1 MB / 512 chu kỳ`**, bật sẵn `ON` kèm nút bật/tắt tại **Settings → Advanced → Other → `Fast GD-ROM`**.
  - Patch đủ 4 kiến trúc (`arm64-v8a`, `armeabi-v7a`, `x86`, `x86_64`), căn chỉnh `zipalign` và ký chuẩn **RSA-2048 (v1 + v2 + v3)**.

---

## 📤 Tải file Game APK lên để Việt hóa nhanh

1. **Game nhẹ (≤ 25 MB — tải thẳng bằng trình duyệt điện thoại):**
   👉 **[Bấm vào đây để Upload file `.apk` vào thư mục `uploads/`](https://github.com/ksorungw-cell/viet-hoa-game-apk/upload/main/uploads)**
   *(Mẹo trên điện thoại: bật chế độ **"Trang web cho máy tính" / Desktop site** trên trình duyệt để hiện nút `choose your files`, chọn file `.apk` rồi bấm **Commit changes**).*
2. **Game nặng (> 25 MB đến 2 GB):**
   👉 **[Tạo bản nháp tại Releases để đính kèm APK lớn](https://github.com/ksorungw-cell/viet-hoa-game-apk/releases/new)** rồi lấy link file `.apk` chạy trong tab **[Actions](https://github.com/ksorungw-cell/viet-hoa-game-apk/actions)** (hoặc gửi qua Google Drive).

> **Tự động chạy trên đám mây:** Ngay khi bạn tải file `.apk` vào `uploads/` (hoặc bấm **Run workflow** trong tab **[Actions](https://github.com/ksorungw-cell/viet-hoa-game-apk/actions/workflows/viethoa-apk.yml)**), GitHub sẽ tự giải nén, dịch tiếng Việt, ký lại APK và xuất file cài đặt tại mục **[Releases](https://github.com/ksorungw-cell/viet-hoa-game-apk/releases)**!

---

## ✨ Tính năng nổi bật

- **Nhận diện & trích xuất đa Engine Game:**
  - **Android Native (Java/Kotlin):** `res/values/strings.xml`, `arrays.xml` (tự tạo `res/values-vi/` và cập nhật ngôn ngữ mặc định) + quét chuỗi cứng `const-string` trong `Smali` (`classes.dex`).
  - **RPG Maker MV / MZ:** Trích xuất trọn bộ lời thoại nhân vật (`MapXXX.json`, `CommonEvents.json`, `Troops.json`), lựa chọn rẽ nhánh, vật phẩm, kỹ năng, vũ khí, trang bị và giao diện (`System.json`, `Actors.json`, `Items.json`, `Skills.json`...).
  - **Unity (IL2CPP & Mono):** Quét tài nguyên ngôn ngữ trong `StreamingAssets` / `assets/` và hỗ trợ trích xuất + ghi lại an toàn bảng chuỗi `global-metadata.dat` (không làm lệch offset bảng metadata).
  - **Cocos2d / JSON Assets:** Tự động quét và dịch các file ngôn ngữ `.json` trong `assets/`.
- **Bảo vệ biến số & mã điều khiển game:** Giữ nguyên 100% các ký tự định dạng `%s`, `%1$d`, `{0}`, `{player}`, `\n`, mã màu RPG Maker `\C[1]`, `\N[1]` và thẻ Unity RichText `<color=#ff0000>...</color>` khi dịch tự động.
- **Từ điển thuật ngữ Game chuẩn (`glossary/game_terms_vi.json`):** Dịch thống nhất các nút giao diện (`Start Game`, `Continue`, `Inventory`, `Quest`, `Equipment`, `Settings`...).
- **Chống lỗi font ô vuông / vỡ dấu tiếng Việt (`inject-font`):** Tự động thay thế font `.ttf` / `.otf` trong game bằng font Unicode tiếng Việt đầy đủ dấu.
- **Tương thích Android 11 – 16+ & Ký số v1/v2/v3:** Tự động vá SDK/Scoped Storage, căn chỉnh `zipalign` (4-byte & 16KB page-size) và ký khóa **RSA 2048-bit SHA-256 (v1 + v2 + v3)**.

---

## 💻 Cách dùng bằng dòng lệnh (CLI)

### 1. Chạy tự động trọn gói bằng 1 lệnh (`auto`)
```bash
python3 viethoa_apk.py auto game_goc.apk -o game_viethoa.apk
```
*(Tùy chọn nâng cao: thêm `--font NotoSans-Regular.ttf` để thay font tiếng Việt, `--engine gemini` nếu dùng `GEMINI_API_KEY`, hoặc `--include-smali` để dịch cả mã Smali).*

### 2. Quy trình 4 bước (dành cho chỉnh sửa/biên tập bản dịch thủ công)
```bash
# Bước 1: Kiểm tra Engine, kiến trúc CPU và danh sách font trong APK
python3 viethoa_apk.py inspect game_goc.apk

# Bước 2: Giải nén và xuất toàn bộ văn bản ra work/game/dictionary_vi.json
python3 viethoa_apk.py extract game_goc.apk -o work/game --include-unity-metadata

# Bước 3: Dịch tự động sang tiếng Việt (sau đó có thể mở work/game/dictionary_vi.json để biên tập lại câu chữ)
python3 viethoa_apk.py translate work/game --engine google

# (Tùy chọn) Nhúng font tiếng Việt chống lỗi hiển thị dấu
python3 viethoa_apk.py inject-font work/game --font /path/to/VietnameseFont.ttf

# Bước 4: Áp dụng bản dịch, vá Android 11-16+, zipalign và ký xuất file APK hoàn chỉnh
python3 viethoa_apk.py build work/game -o game_viethoa.apk
```

---

## 📂 Cấu trúc Project

```text
viet-hoa-game-apk/
├── .github/workflows/
│   └── viethoa-apk.yml        # GitHub Actions tự động Việt hóa & phát hành Release trên đám mây
├── glossary/
│   └── game_terms_vi.json     # Từ điển thuật ngữ giao diện game tiếng Việt chuẩn
├── uploads/
│   └── README.md              # Nơi tải file .apk gốc lên để xử lý
├── requirements.txt           # Gói Python mở rộng (tùy chọn, bản core không cần cài thêm thư viện ngoài)
└── viethoa_apk.py             # Mã nguồn CLI Việt hóa đa Engine + đóng gói & ký APK
```
