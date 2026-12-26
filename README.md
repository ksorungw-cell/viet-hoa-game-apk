# 🎮 Project Việt Hóa Game APK Đa Engine (`viet-hoa-game-apk`)

Bộ công cụ & quy trình tự động **Việt hóa Game / Ứng dụng Android (`.apk`)**, đồng thời tự động nâng cấp tương thích **Android 11 → Android 16+** (mọi dòng chip 32-bit / 64-bit và kernel trang nhớ 16KB).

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
