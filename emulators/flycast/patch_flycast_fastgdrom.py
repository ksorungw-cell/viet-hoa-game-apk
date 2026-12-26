#!/usr/bin/env python3
r"""
Patch Flycast v2.7 (v2.7-1-g44e4c7b50) Android APK to:
1. Enable config::FastGDRomLoad by default (false -> true) in static initializer.
2. Expose "Fast GD-ROM" toggle checkbox + tooltip ("Speed up GD-ROM loading")
   in Settings -> Advanced -> Other across all 4 ABIs (arm64-v8a, armeabi-v7a, x86, x86_64),
   repurposing the unused Android "Serial Console" checkbox while preserving tail-merged strings.
3. Repackage, zipalign, and sign (v1 + v2 + v3) the Universal APK.
"""

import argparse
import os
import shutil
import struct
import subprocess
import tempfile
import zipfile


OLD_HELP_BYTES = b"Dump the Dreamcast serial console to stdout\x00"  # 44 bytes
# Keep last 7 bytes ("stdout\x00") intact to avoid disturbing any tail-merged string refs.
# Layout (44 bytes total):
#   +0x00 (24B): "Speed up GD-ROM loading\x00"
#   +0x18 (12B): "Fast GD-ROM\x00"
#   +0x24 ( 1B): "\x00"
#   +0x25 ( 7B): "stdout\x00"
NEW_HELP_AND_LABEL = (
    b"Speed up GD-ROM loading\x00"
    b"Fast GD-ROM\x00"
    b"\x00"
    b"stdout\x00"
)
assert len(OLD_HELP_BYTES) == len(NEW_HELP_AND_LABEL) == 44
LABEL_REL_OFFSET = 24  # +0x18 -> "Fast GD-ROM\x00"


ABI_SPECS = {
    "arm64-v8a": {
        "help_off": 0x3B933E,
        "patches": [
            # 1) _GLOBAL__sub_I_option.cpp: Option<bool> FastGDRomLoad("FastGDRomLoad", false -> true)
            #    9799c8: 2a1f03e2 (mov w2, wzr) -> 52800022 (mov w2, #1)
            (0x9799C8, struct.pack("<I", 0x2A1F03E2), struct.pack("<I", 0x52800022), "FastGDRomLoad default=true"),
            # 2) gui_settings_advanced (inlined in gui_display_settings):
            #    b108dc: adrp x0, 0x3c6000; add x0, x0, #0xb36 ("Serial Console")
            #         -> adrp x0, 0x3b9000; add x0, x0, #0x356 ("Fast GD-ROM" at 0x3b933e + 0x18 = 0x3b9356)
            (
                0xB108DC,
                struct.pack("<II", 0xD0FFC5A0, 0x912CD800),
                struct.pack("<II", 0xB0FFC540, 0x910D5800),
                "UI checkbox label -> 'Fast GD-ROM'",
            ),
            # 3) b10904: ldr x1, [x1, #2448] (GOT[SerialConsole] @ 0x1180990)
            #         -> ldr x1, [x1, #2488] (GOT[FastGDRomLoad] @ 0x11809b8)
            (0xB10904, struct.pack("<I", 0xF944C821), struct.pack("<I", 0xF944DC21), "UI checkbox target -> config::FastGDRomLoad"),
        ],
    },
    "armeabi-v7a": {
        "help_off": 0x339179,
        "patches": [
            # 1) _GLOBAL__sub_I_option.cpp:
            #    7bf278: e3a02000 (mov r2, #0) -> e3a02001 (mov r2, #1)
            (0x7BF278, struct.pack("<I", 0xE3A02000), struct.pack("<I", 0xE3A02001), "FastGDRomLoad default=true"),
            # 2) gui_display_settings literal pool @ 0x997158 (used at 0x996a6c: add r0, pc, r0; pc=0x996a74):
            #    old: 0x345a45 - 0x996a74 = 0xff9aefd1 ("Serial Console")
            #    new: (0x339179 + 0x18) - 0x996a74 = 0xff9a271d ("Fast GD-ROM")
            (0x997158, struct.pack("<I", 0xFF9AEFD1), struct.pack("<I", 0xFF9A271D), "UI checkbox label -> 'Fast GD-ROM'"),
            # 3) gui_display_settings literal pool @ 0x997160 (used at 0x996a90: ldr r1, [pc, r1]; pc=0x996a98):
            #    old: 0x1026840 - 0x996a98 = 0x0068fda8 (GOT[SerialConsole])
            #    new: 0x1026854 - 0x996a98 = 0x0068fdbc (GOT[FastGDRomLoad])
            (0x997160, struct.pack("<I", 0x0068FDA8), struct.pack("<I", 0x0068FDBC), "UI checkbox target -> config::FastGDRomLoad"),
        ],
    },
    "x86": {
        "help_off": 0x2B0C4F,
        "patches": [
            # 1) _GLOBAL__sub_I_option.cpp:
            #    8a001d: 6a 00 (push $0) -> 6a 01 (push $1)
            (0x8A001D, b"\x6a\x00", b"\x6a\x01", "FastGDRomLoad default=true"),
            # 2) gui_display_settings (GOT base %ebx = 0x110557c):
            #    a7e31c: 8d 83 [disp32] -> lea disp32(%ebx), %eax
            #    old disp32 @ 0xa7e31e: 0x2be102 - 0x110557c = -0xe4747a
            #    new disp32 @ 0xa7e31e: (0x2b0c4f + 0x18) - 0x110557c = -0xe54915
            (0xA7E31E, struct.pack("<i", -0xE4747A), struct.pack("<i", -0xE54915), "UI checkbox label -> 'Fast GD-ROM'"),
            # 3) a7e33e: 8b 83 [disp32] -> mov disp32(%ebx), %eax
            #    old disp32 @ 0xa7e340: 0x10fec5c - 0x110557c = -0x6920 (GOT[SerialConsole])
            #    new disp32 @ 0xa7e340: 0x10fec70 - 0x110557c = -0x690c (GOT[FastGDRomLoad])
            (0xA7E340, struct.pack("<i", -0x6920), struct.pack("<i", -0x690C), "UI checkbox target -> config::FastGDRomLoad"),
        ],
    },
    "x86_64": {
        "help_off": 0x36DFDB,
        "patches": [
            # 1) _GLOBAL__sub_I_option.cpp:
            #    928a8a: 31 d2 (xor %edx, %edx) -> b2 01 (mov $1, %dl)
            (0x928A8A, b"\x31\xd2", b"\xb2\x01", "FastGDRomLoad default=true"),
            # 2) gui_display_settings:
            #    ae4a34: 48 8d 3d [disp32] (next_rip = 0xae4a3b)
            #    old disp32 @ 0xae4a37: 0x37aa3d - 0xae4a3b = -0x769ffe ("Serial Console")
            #    new disp32 @ 0xae4a37: (0x36dfdb + 0x18) - 0xae4a3b = -0x776a48 ("Fast GD-ROM")
            (0xAE4A37, struct.pack("<i", -0x769FFE), struct.pack("<i", -0x776A48), "UI checkbox label -> 'Fast GD-ROM'"),
            # 3) ae4a4f: 48 8b 35 [disp32] (next_rip = 0xae4a56)
            #    old disp32 @ 0xae4a52: 0x113c938 - 0xae4a56 = 0x657ee2 (GOT[SerialConsole])
            #    new disp32 @ 0xae4a52: 0x113c960 - 0xae4a56 = 0x657f0a (GOT[FastGDRomLoad])
            (0xAE4A52, struct.pack("<i", 0x657EE2), struct.pack("<i", 0x657F0A), "UI checkbox target -> config::FastGDRomLoad"),
        ],
    },
}


def patch_libflycast(raw_bytes: bytes, abi: str) -> bytes:
    spec = ABI_SPECS[abi]
    buf = bytearray(raw_bytes)

    help_off = spec["help_off"]
    actual_help = bytes(buf[help_off : help_off + len(OLD_HELP_BYTES)])
    if actual_help != OLD_HELP_BYTES:
        raise ValueError(
            f"[{abi}] Unexpected string at {hex(help_off)}: {actual_help!r} != {OLD_HELP_BYTES!r}"
        )
    buf[help_off : help_off + len(NEW_HELP_AND_LABEL)] = NEW_HELP_AND_LABEL
    print(f"  [{abi}] Patched .rodata help+label at {hex(help_off)} (label @ {hex(help_off + LABEL_REL_OFFSET)})")

    for off, expected, replacement, desc in spec["patches"]:
        actual = bytes(buf[off : off + len(expected)])
        if actual != expected:
            raise ValueError(
                f"[{abi}] Byte mismatch at {hex(off)} ({desc}): got {actual.hex()}, expected {expected.hex()}"
            )
        if len(expected) != len(replacement):
            raise ValueError(f"[{abi}] Length mismatch for {desc}")
        buf[off : off + len(replacement)] = replacement
        print(f"  [{abi}] Patched {hex(off)}: {expected.hex()} -> {replacement.hex()} ({desc})")

    return bytes(buf)


def ensure_keystore(keystore_path: str) -> None:
    if os.path.exists(keystore_path):
        return
    os.makedirs(os.path.dirname(os.path.abspath(keystore_path)), exist_ok=True)
    subprocess.run(
        [
            "keytool",
            "-genkeypair",
            "-v",
            "-keystore",
            keystore_path,
            "-alias",
            "flycast_mod",
            "-keyalg",
            "RSA",
            "-keysize",
            "2048",
            "-sigalg",
            "SHA256withRSA",
            "-validity",
            "10000",
            "-storepass",
            "android",
            "-keypass",
            "android",
            "-dname",
            "CN=Flycast FastGDROM, OU=Mod, O=Antigravity, L=VN, ST=VN, C=VN",
        ],
        check=True,
    )


def is_signature_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    base = os.path.basename(name).upper()
    if base == "MANIFEST.MF":
        return True
    if base.endswith((".SF", ".RSA", ".DSA", ".EC")) or base.startswith("SIG-"):
        return True
    return False


def build_patched_apk(input_apk: str, output_apk: str, keystore_path: str, dump_patched_dir: str = "") -> None:
    os.makedirs(os.path.dirname(os.path.abspath(output_apk)), exist_ok=True)
    ensure_keystore(keystore_path)

    with tempfile.TemporaryDirectory(prefix="flycast_fastgdrom_") as tmpdir:
        unsigned_apk = os.path.join(tmpdir, "unsigned.apk")
        aligned_apk = os.path.join(tmpdir, "aligned.apk")

        patched_count = 0
        with zipfile.ZipFile(input_apk, "r") as zin, zipfile.ZipFile(unsigned_apk, "w") as zout:
            for item in zin.infolist():
                if is_signature_entry(item.filename):
                    continue
                content = zin.read(item.filename)

                if item.filename.startswith("lib/") and item.filename.endswith("/libflycast.so"):
                    parts = item.filename.split("/")
                    if len(parts) == 3 and parts[1] in ABI_SPECS:
                        abi = parts[1]
                        print(f"Patching {item.filename} ({len(content):,} bytes)...")
                        content = patch_libflycast(content, abi)
                        patched_count += 1
                        if dump_patched_dir:
                            out_so = os.path.join(dump_patched_dir, abi, "libflycast.so")
                            os.makedirs(os.path.dirname(out_so), exist_ok=True)
                            with open(out_so, "wb") as f:
                                f.write(content)

                new_info = zipfile.ZipInfo(filename=item.filename, date_time=item.date_time)
                new_info.compress_type = item.compress_type
                new_info.external_attr = item.external_attr
                new_info.extra = item.extra
                new_info.comment = item.comment
                new_info.create_system = item.create_system
                if item.compress_type == zipfile.ZIP_DEFLATED:
                    zout.writestr(new_info, content, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
                else:
                    zout.writestr(new_info, content, compress_type=item.compress_type)

        if patched_count != len(ABI_SPECS):
            raise RuntimeError(f"Expected to patch {len(ABI_SPECS)} ABIs, patched {patched_count}")

        print("Running zipalign -p -f 4...")
        subprocess.run(["zipalign", "-p", "-f", "4", unsigned_apk, aligned_apk], check=True)

        print("Signing APK (v1 + v2 + v3)...")
        subprocess.run(
            [
                "apksigner",
                "sign",
                "--ks",
                keystore_path,
                "--ks-key-alias",
                "flycast_mod",
                "--ks-pass",
                "pass:android",
                "--key-pass",
                "pass:android",
                "--v1-signing-enabled",
                "true",
                "--v2-signing-enabled",
                "true",
                "--v3-signing-enabled",
                "true",
                "--out",
                output_apk,
                aligned_apk,
            ],
            check=True,
        )

    print("Verifying zipalign & APK signature...")
    subprocess.run(["zipalign", "-c", "4", output_apk], check=True)
    subprocess.run(["apksigner", "verify", "--verbose", output_apk], check=True)
    print(f"SUCCESS: {output_apk} ({os.path.getsize(output_apk):,} bytes)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Patch Flycast 2.7 APK with Fast GD-ROM enabled & UI toggle")
    parser.add_argument("--input", required=True, help="Path to original flycast-2.7.apk")
    parser.add_argument("--output", required=True, help="Path to output patched & signed APK")
    parser.add_argument(
        "--keystore",
        default="/tmp/flycast_work/flycast_mod.jks",
        help="Path to JKS keystore (created automatically if missing)",
    )
    parser.add_argument("--dump-dir", default="", help="Optional directory to dump patched libflycast.so files")
    args = parser.parse_args()
    build_patched_apk(args.input, args.output, args.keystore, args.dump_dir)


if __name__ == "__main__":
    main()
