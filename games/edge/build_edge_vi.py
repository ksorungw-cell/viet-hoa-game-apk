#!/usr/bin/env python3
"""
build_edge_vi.py — Bộ đóng gói Việt hóa chuyên sâu cho game EDGE v4.0.1 (Mobigame).

Thực hiện:
1. Sinh 4 bộ font Bitmap Unicode tiếng Việt (font_jp_1_0, 1_5, 2_0, big: .fnt + .png RGBA)
   từ NotoSans-Bold.ttf bao phủ 100% chữ hoa/thường tiếng Việt có dấu + ASCII + Latin-1.
2. Cập nhật bảng ngôn ngữ nhị phân assets/text_edge_jp.bin sang Tiếng Việt (giữ nguyên 6 ngôn ngữ châu Âu).
3. Vá nhị phân lib/arm64-v8a/libcgame.so:
   - Đặt ngôn ngữ mặc định lần đầu mở game là Tiếng Việt (slot 6, hỗ trợ đổi ngôn ngữ trong Tùy chọn).
   - Việt hóa toàn bộ chuỗi hệ thống cứng trong .rodata ('ĐANG TẢI...', 'MÀN THƯỞNG', 's', câu khẩu hiệu EDGE Master).
4. Vá AndroidManifest.xml (extractNativeLibs="true") + apktool.yml (lưu libstub.so không nén) + res/values-vi/strings.xml,
   đóng gói apktool, căn chỉnh zipalign và ký số RSA-2048 (v1 + v2 + v3) cho Android 11–16+.
"""

from __future__ import annotations

import argparse
import json
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Tuple

from PIL import Image, ImageDraw, ImageFont

ANDROID_NS = "http://schemas.android.com/apk/res/android"
ET.register_namespace("android", ANDROID_NS)

VIETNAMESE_CHARS = (
    " !\"#$%&'()*+,-./0123456789:;<=>?@"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`"
    "abcdefghijklmnopqrstuvwxyz{|}~"
    "¡¢£¤¥¦§¨©ª«¬®¯°±²³´µ¶·¸¹º»¼½¾¿"
    "ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖ×ØÙÚÛÜÝÞß"
    "àáâãäåæçèéêëìíîïðñòóôõö÷øùúûüýþÿ"
    "ĂăĐđĨĩŨũƠơƯư"
    "ẠạẢảẤấẦầẨẩẪẫẬậẮắẰằẲẳẴẵẶặ"
    "ẸẹẺẻẼẽẾếỀềỂểỄễỆệ"
    "ỈỉỊịỌọỎỏỐốỒồỔổỖỗỘộỚớỜờỞởỠỡỢợ"
    "ỤụỦủỨứỪừỬửỮữỰựỲỳỴỵỶỷỸỹ"
    "–—‘’“”…•"
)

# Cấu hình chuẩn khớp 100% thông số gốc của EdgeFontVecto::JP_Load
FONT_SPECS = [
    {"suffix": "1_0", "pt": 13, "size_tag": 10, "line_h": 15, "base": 10, "tex_w": 256, "tex_h": 256, "page_file": "font_JP_1_0.png"},
    {"suffix": "1_5", "pt": 17, "size_tag": 13, "line_h": 19, "base": 13, "tex_w": 512, "tex_h": 256, "page_file": "font_JP_1_5_g.png"},
    {"suffix": "2_0", "pt": 18, "size_tag": 14, "line_h": 21, "base": 14, "tex_w": 512, "tex_h": 256, "page_file": "font_JP_2_0_g.png"},
    {"suffix": "big", "pt": 22, "size_tag": 18, "line_h": 27, "base": 17, "tex_w": 512, "tex_h": 512, "page_file": "font_JP_big_g.png"},
]


def run_cmd(cmd: List[str], check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=check)


def generate_bmfont_atlases(assets_dir: Path, ttf_path: Path) -> set[int]:
    unique_chars = sorted({ord(c) for c in VIETNAMESE_CHARS if ord(c) >= 32})

    for spec in FONT_SPECS:
        font = ImageFont.truetype(str(ttf_path), spec["pt"])
        tex_w, tex_h = spec["tex_w"], spec["tex_h"]

        # Đo baseline thực tế dựa trên chữ 'A' hoa để căn dòng khớp hoàn hảo với UI gốc của EDGE
        ref_bbox = font.getbbox("A")
        cap_top = ref_bbox[1]

        glyph_imgs: List[Tuple[int, str, Image.Image, int, int]] = []
        for code in unique_chars:
            ch = chr(code)
            if code == 32:
                continue
            bbox = font.getbbox(ch)
            if bbox is None or bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
                continue
            left, top, right, bottom = bbox
            gw = right - left
            gh = bottom - top

            # Vẽ glyph trắng tinh trên nền trong suốt RGBA với độ nét cao
            scratch = Image.new("L", (gw + 8, gh + 8), 0)
            draw = ImageDraw.Draw(scratch)
            draw.text((4 - left, 4 - top), ch, fill=255, font=font)
            tight = scratch.getbbox()
            if tight is None:
                continue
            alpha_crop = scratch.crop(tight)
            cw, ch_px = alpha_crop.size

            # Với ký tự quá hẹp như 'I', '!', '|', '.', thêm 1px lề ngang trong suốt để khoảng cách chữ cân đối
            pad_x = 1 if cw <= 3 else 0
            final_w = cw + pad_x * 2
            final_h = ch_px

            rgba = Image.new("RGBA", (final_w, final_h), (255, 255, 255, 0))
            white_rgb = Image.new("RGB", (cw, ch_px), (255, 255, 255))
            rgba_inner = Image.merge("RGBA", (*white_rgb.split(), alpha_crop))
            rgba.paste(rgba_inner, (pad_x, 0))

            actual_top = top + (tight[1] - 4)
            yoffset = actual_top - cap_top + (1 if spec["suffix"] == "big" else 0)
            glyph_imgs.append((code, ch, rgba, final_w, yoffset))

        # Sắp xếp giảm dần theo chiều cao để đóng gói shelf-packing tối ưu
        glyph_imgs.sort(key=lambda item: (-item[2].height, item[0]))

        atlas = Image.new("RGBA", (tex_w, tex_h), (0, 0, 0, 0))
        cur_x, cur_y, row_h = 2, 2, 0
        spacing = 2
        fnt_char_lines: List[str] = []

        for code, ch, g_img, gw, yoff in glyph_imgs:
            gh = g_img.height
            if cur_x + gw + spacing > tex_w:
                cur_x = 2
                cur_y += row_h + spacing
                row_h = 0
            if cur_y + gh + spacing > tex_h:
                # Tự động mở rộng chiều cao lũy thừa 2 nếu cần
                tex_h *= 2
                expanded = Image.new("RGBA", (tex_w, tex_h), (0, 0, 0, 0))
                expanded.paste(atlas, (0, 0))
                atlas = expanded

            atlas.paste(g_img, (cur_x, cur_y))
            safe_letter = "q" if ch in ('"', "\\") or ord(ch) > 126 else ch
            fnt_char_lines.append(
                f'char id={code} x={cur_x} y={cur_y} width={gw} height={gh} '
                f'xoffset=0 yoffset={yoff} xadvance={gw} page=0 chnl=0 letter="{safe_letter}"'
            )
            cur_x += gw + spacing
            row_h = max(row_h, gh)

        # Thêm ký tự khoảng trắng (char id=32) đúng chuẩn JP_Load (JP_Load tự tính width = max_width >> 2)
        space_adv = max(3, spec["size_tag"] // 3)
        fnt_char_lines.append(
            f'char id=32 x=0 y=0 width=0 height=0 xoffset=0 yoffset=129 xadvance={space_adv} page=0 chnl=0 letter="space"'
        )

        header_lines = [
            f'info face="NotoSansBold" size={spec["size_tag"]} bold=1 italic=0 charset="" unicode=0 stretchH=100 smooth=1 aa=1 padding=0,0,0,0 spacing=2,2',
            f'common lineHeight={spec["line_h"]} base={spec["base"]} scaleW={tex_w} scaleH={tex_h} pages=1 packed=0',
            f'page id=0 file="{spec["page_file"]}"',
            f"chars count={len(fnt_char_lines)}",
        ]

        fnt_path = assets_dir / f'font_jp_{spec["suffix"]}_i.fnt'
        png_path = assets_dir / f'font_jp_{spec["suffix"]}_g.png'
        fnt_path.write_text("\n".join(header_lines + fnt_char_lines) + "\n", encoding="utf-8")
        atlas.save(png_path, format="PNG")
        print(f"[✓] Đã tạo bộ font {png_path.name} ({tex_w}x{tex_h}) & {fnt_path.name} ({len(fnt_char_lines)} ký tự).")

    return set(unique_chars)


def patch_text_edge_jp_bin(bin_path: Path, translations: List[Dict[str, object]], supported_codes: set[int]) -> None:
    raw = bin_path.read_bytes()
    count = struct.unpack_from("<H", raw, 0)[0]
    if count != len(translations):
        raise ValueError(f"Số dòng bản dịch ({len(translations)}) không khớp text_edge_jp.bin ({count})")

    pos = 2
    rows: List[List[bytes]] = []
    for _ in range(count):
        row: List[bytes] = []
        for _lang in range(7):
            slen = struct.unpack_from("<H", raw, pos)[0]
            pos += 2
            row.append(raw[pos : pos + slen])
            pos += slen
        rows.append(row)

    for entry in translations:
        idx = int(entry["id"])
        vi_str = str(entry["vi"])
        for ch in vi_str:
            if ch not in ("\n", "\r") and ord(ch) not in supported_codes:
                raise ValueError(f"Ký tự {ch!r} (U+{ord(ch):04X}) ở dòng {idx} chưa có trong bộ font!")
        rows[idx][6] = vi_str.encode("utf-8")

    out = bytearray(struct.pack("<H", count))
    for row in rows:
        for col_bytes in row:
            out.extend(struct.pack("<H", len(col_bytes)))
            out.extend(col_bytes)

    bin_path.write_bytes(bytes(out))
    print(f"[✓] Đã cập nhật {count} chuỗi Tiếng Việt vào {bin_path.name} ({len(out)} bytes).")


def patch_libcgame_so(so_path: Path, supported_codes: set[int]) -> None:
    raw = bytearray(so_path.read_bytes())

    e_phoff = struct.unpack_from("<Q", raw, 32)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", raw, 54)
    segs = []
    for i in range(e_phnum):
        p_type, _pf, p_offset, p_vaddr, _pp, p_filesz, _pm, _pa = struct.unpack_from(
            "<IIQQQQQQ", raw, e_phoff + i * e_phentsize
        )
        if p_type == 1:
            segs.append((p_vaddr, p_filesz, p_offset))

    def v2off(va: int) -> int:
        for v, sz, off in segs:
            if v <= va < v + sz:
                return off + (va - v)
        raise ValueError(f"Không ánh xạ được địa chỉ VA {hex(va)}")

    def write_fixed_cstr(va: int, text: str, max_total_bytes: int) -> None:
        for ch in text:
            if ch not in ("\n", "\r") and ord(ch) not in supported_codes:
                raise ValueError(f"Ký tự {ch!r} trong chuỗi hệ thống chưa có trong bộ font!")
        encoded = text.encode("utf-8") + b"\x00"
        if len(encoded) > max_total_bytes:
            raise ValueError(f"Chuỗi {text!r} ({len(encoded)}B) vượt quá giới hạn {max_total_bytes}B tại {hex(va)}")
        off = v2off(va)
        raw[off : off + max_total_bytes] = encoded.ljust(max_total_bytes, b"\x00")

    # 1. Đổi mã ISO2 'jp' -> 'vi' tại 0x6728c7
    off_iso = v2off(0x6728C7)
    assert raw[off_iso : off_iso + 3] == b"jp\x00", f"Dữ liệu bất ngờ tại 0x6728c7: {raw[off_iso:off_iso+3]!r}"
    raw[off_iso : off_iso + 3] = b"vi\x00"

    # 2. Đặt ngôn ngữ khởi động mặc định lần đầu = 6 (Tiếng Việt) trong GameEngine::ApplicationStart()
    #    (LoadOptions chạy ngay sau đó nên nếu người chơi đổi ngôn ngữ trong Tùy chọn vẫn được lưu bình thường!)
    off_boot = v2off(0x218FC0)
    struct.pack_into("<II", raw, off_boot, 0x528000D5, 0x14000035)  # mov w21, #0x6 ; b 0x219098

    # 3. Việt hóa 100% các chuỗi hệ thống cứng trong .rodata khi m_Language == 6
    write_fixed_cstr(0x6717EA, "ĐANG TẢI...", 16)
    write_fixed_cstr(0x671816, "s", 4)
    write_fixed_cstr(0x671B3D, "MÀN THƯỞNG", 22)
    write_fixed_cstr(0x671B22, "EDGE CHALLENGE", 15)
    write_fixed_cstr(0x6711C8, "Thu thập đủ lăng kính để trở thành Bậc thầy EDGE!", 72)

    so_path.write_bytes(bytes(raw))
    print("[✓] Đã vá ngôn ngữ mặc định Tiếng Việt và toàn bộ chuỗi hệ thống trong libcgame.so.")


def patch_manifest_and_resources(decoded_dir: Path) -> None:
    # 1. Bật android:extractNativeLibs="true" để tương thích tuyệt đối với mọi dòng máy Android 11–16+
    manifest_path = decoded_dir / "AndroidManifest.xml"
    tree = ET.parse(manifest_path)
    root = tree.getroot()
    app = root.find("application")
    if app is not None:
        app.attrib[f"{{{ANDROID_NS}}}extractNativeLibs"] = "true"
    tree.write(manifest_path, encoding="utf-8", xml_declaration=True)

    # 2. Đảm bảo libstub.so cũng nằm trong doNotCompress
    yml_path = decoded_dir / "apktool.yml"
    yml_text = yml_path.read_text(encoding="utf-8")
    if "lib/arm64-v8a/libstub.so" not in yml_text:
        yml_text = yml_text.replace(
            "- lib/arm64-v8a/libfmodstudio.so",
            "- lib/arm64-v8a/libfmodstudio.so\n- lib/arm64-v8a/libstub.so",
        )
        yml_path.write_text(yml_text, encoding="utf-8")

    # 3. Thêm tài nguyên hệ thống Tiếng Việt res/values-vi/strings.xml
    values_vi = decoded_dir / "res" / "values-vi"
    values_vi.mkdir(parents=True, exist_ok=True)
    (values_vi / "strings.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<resources>\n"
        '    <string name="app_name">EDGE</string>\n'
        '    <string name="common_google_play_services_enable_button">Bật</string>\n'
        '    <string name="common_google_play_services_install_button">Cài đặt</string>\n'
        '    <string name="common_google_play_services_update_button">Cập nhật</string>\n'
        '    <string name="common_open_on_phone">Mở trên điện thoại</string>\n'
        '    <string name="common_signin_button_text">Đăng nhập</string>\n'
        '    <string name="common_signin_button_text_long">Đăng nhập bằng Google</string>\n'
        "</resources>\n",
        encoding="utf-8",
    )
    print("[✓] Đã vá AndroidManifest.xml (extractNativeLibs=true), apktool.yml và res/values-vi/strings.xml.")


def build_edge_vietnamese_apk(
    input_apk: Path,
    output_apk: Path,
    workdir: Path,
    translations_json: Path,
    ttf_font: Path,
) -> None:
    decoded_dir = workdir / "decoded"
    if not decoded_dir.is_dir():
        workdir.mkdir(parents=True, exist_ok=True)
        run_cmd(["apktool", "d", "-s", str(input_apk), "-o", str(decoded_dir), "-f"])

    translations = json.loads(translations_json.read_text(encoding="utf-8"))
    assets_dir = decoded_dir / "assets"

    supported_codes = generate_bmfont_atlases(assets_dir, ttf_font)
    patch_text_edge_jp_bin(assets_dir / "text_edge_jp.bin", translations, supported_codes)
    patch_libcgame_so(decoded_dir / "lib" / "arm64-v8a" / "libcgame.so", supported_codes)
    patch_manifest_and_resources(decoded_dir)

    unsigned_apk = workdir / "edge_unsigned.apk"
    aligned_apk = workdir / "edge_aligned.apk"
    keystore = workdir / "edge_viethoa.keystore"

    for f in (unsigned_apk, aligned_apk):
        if f.exists():
            f.unlink()

    print("[*] Đang đóng gói APK bằng apktool...")
    res = run_cmd(["apktool", "b", str(decoded_dir), "-o", str(unsigned_apk)], check=False)
    if res.returncode != 0:
        res2 = run_cmd(["apktool", "b", "--use-aapt2", str(decoded_dir), "-o", str(unsigned_apk)], check=False)
        if res2.returncode != 0:
            raise RuntimeError(f"Lỗi apktool build:\n{res2.stderr or res.stderr}")

    print("[*] Đang căn chỉnh zipalign chuẩn 4-byte / page-aligned...")
    help_za = run_cmd(["zipalign"], check=False)
    za_out = (help_za.stdout or "") + (help_za.stderr or "")
    if "-P <pagesize_kb>" in za_out or "-P " in za_out:
        run_cmd(["zipalign", "-P", "16", "-f", "4", str(unsigned_apk), str(aligned_apk)])
    else:
        run_cmd(["zipalign", "-p", "-f", "4", str(unsigned_apk), str(aligned_apk)])

    if not keystore.is_file():
        run_cmd([
            "keytool", "-genkeypair", "-v",
            "-keystore", str(keystore),
            "-storepass", "viethoa123",
            "-keypass", "viethoa123",
            "-alias", "edge_viethoa",
            "-keyalg", "RSA", "-keysize", "2048",
            "-sigalg", "SHA256withRSA",
            "-validity", "10000",
            "-dname", "CN=EDGE VietHoa, OU=GameLocalization, O=VietHoa, C=VN",
        ])

    output_apk.parent.mkdir(parents=True, exist_ok=True)
    print("[*] Đang ký số APK chuẩn RSA-2048 (v1 + v2 + v3)...")
    run_cmd([
        "apksigner", "sign",
        "--ks", str(keystore),
        "--ks-pass", "pass:viethoa123",
        "--key-pass", "pass:viethoa123",
        "--ks-key-alias", "edge_viethoa",
        "--v1-signing-enabled", "true",
        "--v2-signing-enabled", "true",
        "--v3-signing-enabled", "true",
        "--out", str(output_apk),
        str(aligned_apk),
    ])
    run_cmd(["apksigner", "verify", "-v", str(output_apk)])
    print(f"[✓] HOÀN TẤT BẢN VIỆT HÓA EDGE: {output_apk}")


def main() -> None:
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Build APK EDGE v4.0.1 Việt Hóa hoàn chỉnh")
    parser.add_argument("input_apk", type=Path, help="File EDGE-v4.0.1 gốc (.apk)")
    parser.add_argument("-o", "--output", type=Path, default=Path("EDGE_v4.0.1_VietHoa_Universal.apk"))
    parser.add_argument("-w", "--workdir", type=Path, default=Path("/tmp/edge_build"))
    parser.add_argument("--translations", type=Path, default=here / "edge_vi_translations.json")
    parser.add_argument("--font", type=Path, default=Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"))
    args = parser.parse_args()

    build_edge_vietnamese_apk(
        input_apk=args.input_apk,
        output_apk=args.output,
        workdir=args.workdir,
        translations_json=args.translations,
        ttf_font=args.font,
    )


if __name__ == "__main__":
    main()
