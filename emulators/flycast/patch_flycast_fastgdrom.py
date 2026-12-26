#!/usr/bin/env python3
r"""
Patch Flycast v2.7 (v2.7-1-g44e4c7b50) Android APK — Fast GD-ROM v2 (HLE + LLE Turbo):

Root causes fixed over upstream Flycast 2.7:
1. Upstream regression in core/reios/gdrom_hle.cpp (commit c860807fe):
   HLE BIOS (reios, used by default on Android when no dc_boot.bin is installed or HLE BIOS is enabled)
   hardcoded 5-sector (10 KB) chunks and 1,000,000 SH4 cycles (1.8 MB/s) in getGdromTicks() & schedCallback(),
   completely ignoring config::FastGDRomLoad!
   -> We inject 4 executable trampolines into the unused tinygettext::POParser::warning cave in .text
      so that when config::FastGDRomLoad is ON:
      * HLE BIOS (gdrom_hle.cpp) transfers up to 512 sectors (1 MB) per 512-cycle slice (instead of 10 KB / 1,000,000 cycles).
      * Real BIOS (gdromv3.cpp) transfers up to 1 MB per 512-cycle DMA slice (instead of 10 KB / 512 cycles).
      * When toggled OFF in Settings -> Advanced -> Other -> Fast GD-ROM, both HLE & LLE revert to 100% original 1.8 MB/s timing.
2. Stale emu.cfg override:
   Previous Flycast 2.7 runs wrote `FastGDRomLoad = no` into emu.cfg on external storage, overriding default=true.
   -> We rename the 13-char config key `FastGDRomLoad` -> `Fast2DRomLoad` (leaving tail-merged `mLoad\0` untouched)
      and set defaultValue = true so Fast GD-ROM starts ON immediately even on existing installations.
3. UI Exposure:
   Exposes `Fast GD-ROM` ("Speed up GD-ROM loading") in Settings -> Advanced -> Other across all 4 ABIs
   (arm64-v8a, armeabi-v7a, x86, x86_64).
"""

import argparse
import os
import struct
import subprocess
import tempfile
import zipfile


OLD_HELP_BYTES = b"Dump the Dreamcast serial console to stdout\x00"  # 44 bytes
NEW_HELP_AND_LABEL = (
    b"Speed up GD-ROM loading\x00"
    b"Fast GD-ROM\x00"
    b"\x00"
    b"stdout\x00"
)
assert len(OLD_HELP_BYTES) == len(NEW_HELP_AND_LABEL) == 44


def assemble_snippet(as_cmd: list[str], objcopy_bin: str, asm_source: str, base_vma: int) -> bytes:
    """Assemble position-exact machine code at base_vma using GNU binutils."""
    with tempfile.TemporaryDirectory(prefix="flycast_asm_") as td:
        s_path = os.path.join(td, "patch.s")
        o_path = os.path.join(td, "patch.o")
        ld_path = os.path.join(td, "patch.ld")
        elf_path = os.path.join(td, "patch.elf")
        bin_path = os.path.join(td, "patch.bin")

        with open(s_path, "w") as f:
            f.write(asm_source + "\n")

        subprocess.run(as_cmd + ["-o", o_path, s_path], check=True)

        ld_bin = as_cmd[0].replace("-as", "-ld") if as_cmd[0].endswith("-as") else "ld"
        ld_flags = []
        if "--32" in as_cmd:
            ld_flags = ["-m", "elf_i386"]
        elif "--64" in as_cmd:
            ld_flags = ["-m", "elf_x86_64"]

        with open(ld_path, "w") as f:
            f.write(
                f"SECTIONS {{ . = {hex(base_vma)}; .text : {{ *(.text*) }} /DISCARD/ : {{ *(*) }} }}\n"
            )

        subprocess.run([ld_bin] + ld_flags + ["-T", ld_path, "-o", elf_path, o_path], check=True)
        subprocess.run([objcopy_bin, "-O", "binary", "--only-section=.text", elf_path, bin_path], check=True)
        return open(bin_path, "rb").read()


def patch_arm64(buf: bytearray) -> None:
    # 1. Config key rename 'FastGDRomLoad' -> 'Fast2DRomLoad' (keep tail 'mLoad\0' untouched!)
    key_off = 0x3E59F7
    assert buf[key_off : key_off + 14] == b"FastGDRomLoad\x00"
    buf[key_off + 4] = ord("2")

    # 2. Constructor default=true & UI checkbox
    patches = [
        (0x9799C8, struct.pack("<I", 0x2A1F03E2), struct.pack("<I", 0x52800022), "FastGDRomLoad default=true"),
        (
            0xB108DC,
            struct.pack("<II", 0xD0FFC5A0, 0x912CD800),
            struct.pack("<II", 0xB0FFC540, 0x910D5800),
            "UI label -> Fast GD-ROM",
        ),
        (0xB10904, struct.pack("<I", 0xF944C821), struct.pack("<I", 0xF944DC21), "UI target -> FastGDRomLoad"),
        # schedCallback: cmp w8, #5 -> cmp w8, w9
        (0xAE1254, struct.pack("<I", 0x7100151F), struct.pack("<I", 0x6B09011F), "HLE schedCallback cmp w8, w9"),
    ]
    for off, exp, rep, desc in patches:
        assert bytes(buf[off : off + len(exp)]) == exp, f"arm64 mismatch at {hex(off)} ({desc})"
        buf[off : off + len(rep)] = rep

    # 3. Cave in tinygettext::POParser::warning @ 0xde9df8 (size 0x1d8)
    #    GOT[FastGDRomLoad] = 0x11809b8 (page 0x1180000, off 0x9b8); .value at +56
    cave_base = 0xDE9DF8
    cave_max = 0x1D8
    as_cmd = ["aarch64-linux-gnu-as"]
    objcopy = "aarch64-linux-gnu-objcopy"

    # Compute ADRP immediate from cave page (0xde9000) to GOT page (0x1180000)
    # Note: 0xde9df8..0xde9fd0 is all inside page 0xde9000!
    cave_asm = f"""
    .text
    .global _start
_start:
    .equ VMA0, _start - {cave_base}
    ret                             // 0xde9df8: POParser::warning immediate return
    nop                             // 0xde9dfc

    // cave_1 (+0x08): HLE schedCallback sector chunk (from 0xae1244 -> back to 0xae1248)
cave_1:
    adrp x9, VMA0 + 0x1180000
    ldr  x9, [x9, #0x9b8]
    ldrb w10, [x9, #56]
    mov  w9, #5
    mov  w11, #512
    cmp  w10, #0
    csel w9, w11, w9, ne
    b    VMA0 + 0xae1248

    // cave_2 (+0x28): HLE schedCallback ticks (from 0xae12dc -> back to 0xae12e0)
cave_2:
    str  w10, [x9]
    cbz  w0, 2f
    adrp x8, VMA0 + 0x1180000
    ldr  x8, [x8, #0x9b8]
    ldrb w8, [x8, #56]
    cbz  w8, 2f
    mov  w0, #512
2:  b    VMA0 + 0xae12e0

    // cave_3 (+0x48): HLE GDROM_HLE_ReadDMA initial ticks (from 0xae2c94 -> back to 0xae2c98)
cave_3:
    csel w1, w8, w10, cc
    cbz  w1, 3f
    adrp x8, VMA0 + 0x1180000
    ldr  x8, [x8, #0x9b8]
    ldrb w8, [x8, #56]
    cbz  w8, 3f
    mov  w1, #512
3:  b    VMA0 + 0xae2c98

    // cave_4 (+0x68): LLE GDRomschd DMA chunk cap (from 0x9a9f90 -> back to 0x9a9f94)
cave_4:
    adrp x11, VMA0 + 0x1180000
    ldr  x11, [x11, #0x9b8]
    ldrb w11, [x11, #56]
    cbz  w11, 4f
    mov  w9, #0x100000
4:  cmp  w8, w9
    b    VMA0 + 0x9a9f94
"""
    cave_bytes = assemble_snippet(as_cmd, objcopy, cave_asm, cave_base)
    assert len(cave_bytes) <= cave_max, f"arm64 cave overflow: {len(cave_bytes)}"
    buf[cave_base : cave_base + len(cave_bytes)] = cave_bytes

    # Exact sub-label offsets in cave_bytes:
    # _start: +0 (8B), cave_1: +0x08 (32B), cave_2: +0x28 (32B), cave_3: +0x48 (32B), cave_4: +0x68 (28B)
    hooks = [
        (0xAE1244, 0x528000A9, cave_base + 0x08, "HLE schedCallback chunk hook"),
        (0xAE12DC, 0xB900012A, cave_base + 0x28, "HLE schedCallback ticks hook"),
        (0xAE2C94, 0x1A8A3101, cave_base + 0x48, "HLE ReadDMA ticks hook"),
        (0x9A9F90, 0x6B09011F, cave_base + 0x68, "LLE GDRomschd cap hook"),
    ]
    for site, orig_u32, target, desc in hooks:
        assert struct.unpack_from("<I", buf, site)[0] == orig_u32, f"arm64 hook mismatch @ {hex(site)} ({desc})"
        b_insn = assemble_snippet(as_cmd, objcopy, f".text\n_s:\nb _s + ({target} - {site})", site)
        assert len(b_insn) == 4
        buf[site : site + 4] = b_insn


def patch_arm32(buf: bytearray) -> None:
    # 1. Config key rename 'FastGDRomLoad' -> 'Fast2DRomLoad'
    key_off = 0x3879A8
    assert buf[key_off : key_off + 14] == b"FastGDRomLoad\x00"
    buf[key_off + 4] = ord("2")

    # 2. Constructor default=true & UI checkbox
    patches = [
        (0x7BF278, struct.pack("<I", 0xE3A02000), struct.pack("<I", 0xE3A02001), "FastGDRomLoad default=true"),
        (0x997158, struct.pack("<I", 0xFF9AEFD1), struct.pack("<I", 0xFF9A271D), "UI label -> Fast GD-ROM"),
        (0x997160, struct.pack("<I", 0x0068FDA8), struct.pack("<I", 0x0068FDBC), "UI target -> FastGDRomLoad"),
    ]
    for off, exp, rep, desc in patches:
        assert bytes(buf[off : off + len(exp)]) == exp, f"arm32 mismatch at {hex(off)} ({desc})"
        buf[off : off + len(rep)] = rep

    # 3. Cave in tinygettext::POParser::warning @ 0xca36e4 (size 0x1c8)
    #    GOT[FastGDRomLoad] = 0x1026854; .value at +28
    cave_base = 0xCA36E4
    cave_max = 0x1C8
    as_cmd = ["arm-linux-gnueabihf-as", "-march=armv7-a"]
    objcopy = "arm-linux-gnueabihf-objcopy"

    cave_asm = f"""
    .text
    .arm
    .global _start
_start:
    .equ VMA0, _start - {cave_base}
    bx    lr                        // +0x00: POParser::warning immediate return

    // cave_1 (+0x04): HLE schedCallback sector chunk (from 0x9641e8 -> back to 0x9641ec)
cave_1:
    ldr   ip, 91f
11: ldr   ip, [pc, ip]
    ldrb  ip, [ip, #28]
    cmp   ip, #0
    moveq r2, #5
    movne r2, #512
    cmp   r4, r2
    movcs r4, r2
    b     VMA0 + 0x9641ec

    // cave_2 (+0x28): HLE schedCallback ticks (from 0x964264 -> back to 0x964268)
cave_2:
    str   r1, [r5, #40]
    cmp   r0, #0
    beq   22f
    ldr   ip, 92f
12: ldr   ip, [pc, ip]
    ldrb  ip, [ip, #28]
    cmp   ip, #0
    movne r0, #512
22: b     VMA0 + 0x964268

    // cave_3 (+0x4c): HLE GDROM_HLE_ReadDMA initial ticks (bl from 0x965ce4 -> tail-jump sh4_sched_request@plt 0xf88b60)
cave_3:
    cmp   r1, #0
    beq   33f
    ldr   ip, 93f
13: ldr   ip, [pc, ip]
    ldrb  ip, [ip, #28]
    cmp   ip, #0
    movne r1, #512
33: b     VMA0 + 0xf88b60

    // cave_4 (+0x6c): LLE GDRomschd DMA chunk cap (from 0x805344 -> back to 0x805350)
cave_4:
    ldr   ip, 94f
14: ldr   ip, [pc, ip]
    ldrb  ip, [ip, #28]
    cmp   ip, #0
    moveq sl, #0x2800
    movne sl, #0x100000
    cmp   r1, sl
    movcc sl, r1
    b     VMA0 + 0x805350

91: .word (_start - 11b) + (0x1026854 - {cave_base} - 8)
92: .word (_start - 12b) + (0x1026854 - {cave_base} - 8)
93: .word (_start - 13b) + (0x1026854 - {cave_base} - 8)
94: .word (_start - 14b) + (0x1026854 - {cave_base} - 8)
"""
    cave_bytes = assemble_snippet(as_cmd, objcopy, cave_asm, cave_base)
    assert len(cave_bytes) <= cave_max, f"arm32 cave overflow: {len(cave_bytes)}"
    buf[cave_base : cave_base + len(cave_bytes)] = cave_bytes

    hooks = [
        (0x9641E8, 0x23A04005, "b", cave_base + 0x04, "HLE schedCallback chunk hook"),
        (0x964264, 0xE5851028, "b", cave_base + 0x28, "HLE schedCallback ticks hook"),
        (0x965CE4, 0xEB188B9D, "bl", cave_base + 0x4C, "HLE ReadDMA ticks hook"),
        (0x805344, 0xE3510B0A, "b", cave_base + 0x6C, "LLE GDRomschd cap hook"),
    ]
    for site, orig_u32, mnem, target, desc in hooks:
        assert struct.unpack_from("<I", buf, site)[0] == orig_u32, f"arm32 hook mismatch @ {hex(site)} ({desc})"
        b_insn = assemble_snippet(as_cmd, objcopy, f".text\n.arm\n_s:\n{mnem} _s + ({target} - {site})", site)
        assert len(b_insn) == 4
        buf[site : site + 4] = b_insn


def patch_x86(buf: bytearray) -> None:
    # 1. Config key rename 'FastGDRomLoad' -> 'Fast2DRomLoad' (0x89fff0: c7 40 04 47 44 52 6f -> 'G' at 0x89fff3)
    assert bytes(buf[0x89FFF0:0x89FFF7]) == b"\xc7\x40\x04GDRo"
    buf[0x89FFF3] = ord("2")

    # 2. Constructor default=true & UI checkbox
    patches = [
        (0x8A001D, b"\x6a\x00", b"\x6a\x01", "FastGDRomLoad default=true"),
        (0xA7E31E, struct.pack("<i", -0xE4747A), struct.pack("<i", -0xE54915), "UI label -> Fast GD-ROM"),
        (0xA7E340, struct.pack("<i", -0x6920), struct.pack("<i", -0x690C), "UI target -> FastGDRomLoad"),
    ]
    for off, exp, rep, desc in patches:
        assert bytes(buf[off : off + len(exp)]) == exp, f"x86 mismatch at {hex(off)} ({desc})"
        buf[off : off + len(rep)] = rep

    # 3. Cave in tinygettext::POParser::warning @ 0xd68ba0 (size 0x1fa)
    #    %ebx = 0x110557c at all 4 sites; GOT[FastGDRomLoad] = 0x10fec70 = -0x690c(%ebx); .value at +0x1c
    cave_base = 0xD68BA0
    cave_max = 0x1FA
    as_cmd = ["as", "--32"]
    objcopy = "objcopy"

    c1_off = 0x10
    c2_off = 0x40
    c3_off = 0x70
    c4_off = 0xA0

    cave_asm = f"""
    .text
    .code32
    .global _start
_start:
    .equ VMA0, _start - {cave_base}
    ret

    .org {c1_off}
    // cave_1: HLE schedCallback chunk (from 0xa44b4a..0xa44b55)
    movl  -0x690c(%ebx), %ecx
    movl  $5, %esi
    movl  $512, %edx
    cmpb  $0, 0x1c(%ecx)
    cmovne %edx, %esi
    cmpl  %esi, %eax
    cmovb %eax, %esi
    jmp   VMA0 + 0xa44b55

    .org {c2_off}
    // cave_2: HLE schedCallback ticks (from 0xa44be1..0xa44be9)
    movl  $0xf4240, %eax
    cmovb %ecx, %eax
    testl %eax, %eax
    jz    2f
    movl  -0x690c(%ebx), %edx
    cmpb  $0, 0x1c(%edx)
    je    2f
    movl  $0x200, %eax
2:  jmp   VMA0 + 0xa44be9

    .org {c3_off}
    // cave_3: HLE ReadDMA ticks (from 0xa46639..0xa46641)
    movl  $0xf4240, %ecx
    cmovb %eax, %ecx
    testl %ecx, %ecx
    jz    3f
    movl  -0x690c(%ebx), %edx
    cmpb  $0, 0x1c(%edx)
    je    3f
    movl  $0x200, %ecx
3:  jmp   VMA0 + 0xa46641

    .org {c4_off}
    // cave_4: LLE GDRomschd cap (from 0x8dabe6..0x8dabf4; only touches %eax!)
    movl  -0x690c(%ebx), %eax
    cmpb  $0, 0x1c(%eax)
    movl  $0x2800, %eax
    je    4f
    movl  $0x100000, %eax
4:  cmpl  %eax, %ecx
    cmovb %ecx, %eax
    jmp   VMA0 + 0x8dabf4
"""
    cave_bytes = assemble_snippet(as_cmd, objcopy, cave_asm, cave_base)
    assert len(cave_bytes) <= cave_max, f"x86 cave overflow: {len(cave_bytes)}"
    buf[cave_base : cave_base + len(cave_bytes)] = cave_bytes

    hooks = [
        (0xA44B4A, bytes.fromhex("83f805be050000000f42f0"), cave_base + c1_off, "x86 HLE chunk"),
        (0xA44BE1, bytes.fromhex("b840420f000f42c1"), cave_base + c2_off, "x86 HLE sched ticks"),
        (0xA46639, bytes.fromhex("b940420f000f42c8"), cave_base + c3_off, "x86 HLE ReadDMA ticks"),
        (0x8DABE6, bytes.fromhex("81f900280000b8002800000f42c1"), cave_base + c4_off, "x86 LLE cap"),
    ]
    for site, exp, target, desc in hooks:
        assert bytes(buf[site : site + len(exp)]) == exp, f"x86 hook mismatch @ {hex(site)} ({desc})"
        jmp = b"\xe9" + struct.pack("<i", target - (site + 5))
        padded = jmp + (b"\x90" * (len(exp) - 5))
        buf[site : site + len(exp)] = padded


def patch_x86_64(buf: bytearray) -> None:
    # 1. Config key rename 'FastGDRomLoad' -> 'Fast2DRomLoad' (0x928a46: 48 b8 46 61 73 74 47 44 52 6f -> 'G' at 0x928a4c)
    assert bytes(buf[0x928A46:0x928A50]) == b"\x48\xb8FastGDRo"
    buf[0x928A4C] = ord("2")

    # 2. Constructor default=true & UI checkbox
    patches = [
        (0x928A8A, b"\x31\xd2", b"\xb2\x01", "FastGDRomLoad default=true"),
        (0xAE4A37, struct.pack("<i", -0x769FFE), struct.pack("<i", -0x776A48), "UI label -> Fast GD-ROM"),
        (0xAE4A52, struct.pack("<i", 0x657EE2), struct.pack("<i", 0x657F0A), "UI target -> FastGDRomLoad"),
    ]
    for off, exp, rep, desc in patches:
        assert bytes(buf[off : off + len(exp)]) == exp, f"x86_64 mismatch at {hex(off)} ({desc})"
        buf[off : off + len(rep)] = rep

    # 3. Cave in tinygettext::POParser::warning @ 0xd8af30 (size 0x1e0)
    #    GOT[FastGDRomLoad] = 0x113c960; .value at +0x38
    cave_base = 0xD8AF30
    cave_max = 0x1E0
    as_cmd = ["as", "--64"]
    objcopy = "objcopy"

    c1_off = 0x10
    c2_off = 0x40
    c3_off = 0x70
    c4_off = 0xA0

    cave_asm = f"""
    .text
    .code64
    .global _start
_start:
    .equ VMA0, _start - {cave_base}
    ret

    .org {c1_off}
    // cave_1: HLE schedCallback chunk (from 0xab0a6c..0xab0a77)
    movq  (VMA0 + 0x113c960)(%rip), %rcx
    movl  $5, %ebx
    movl  $512, %edx
    cmpb  $0, 0x38(%rcx)
    cmovne %edx, %ebx
    cmpl  %ebx, %eax
    cmovb %eax, %ebx
    jmp   VMA0 + 0xab0a77

    .org {c2_off}
    // cave_2: HLE schedCallback ticks (from 0xab0aff..0xab0b07)
    movl  $0xf4240, %eax
    cmovb %ecx, %eax
    testl %eax, %eax
    jz    2f
    movq  (VMA0 + 0x113c960)(%rip), %rdx
    cmpb  $0, 0x38(%rdx)
    je    2f
    movl  $0x200, %eax
2:  jmp   VMA0 + 0xab0b07

    .org {c3_off}
    // cave_3: HLE ReadDMA ticks (from 0xab24bc..0xab24c4)
    movl  $0xf4240, %esi
    cmovb %ecx, %esi
    testl %esi, %esi
    jz    3f
    movq  (VMA0 + 0x113c960)(%rip), %rdx
    cmpb  $0, 0x38(%rdx)
    je    3f
    movl  $0x200, %esi
3:  jmp   VMA0 + 0xab24c4

    .org {c4_off}
    // cave_4: LLE GDRomschd cap (from 0x9657d8..0x9657e6; only touches %rax!)
    movq  (VMA0 + 0x113c960)(%rip), %rax
    cmpb  $0, 0x38(%rax)
    movl  $0x2800, %eax
    je    4f
    movl  $0x100000, %eax
4:  cmpl  %eax, %ecx
    cmovb %ecx, %eax
    jmp   VMA0 + 0x9657e6
"""
    cave_bytes = assemble_snippet(as_cmd, objcopy, cave_asm, cave_base)
    assert len(cave_bytes) <= cave_max, f"x86_64 cave overflow: {len(cave_bytes)}"
    buf[cave_base : cave_base + len(cave_bytes)] = cave_bytes

    hooks = [
        (0xAB0A6C, bytes.fromhex("83f805bb050000000f42d8"), cave_base + c1_off, "x86_64 HLE chunk"),
        (0xAB0AFF, bytes.fromhex("b840420f000f42c1"), cave_base + c2_off, "x86_64 HLE sched ticks"),
        (0xAB24BC, bytes.fromhex("be40420f000f42f1"), cave_base + c3_off, "x86_64 HLE ReadDMA ticks"),
        (0x9657D8, bytes.fromhex("81f900280000b8002800000f42c1"), cave_base + c4_off, "x86_64 LLE cap"),
    ]
    for site, exp, target, desc in hooks:
        assert bytes(buf[site : site + len(exp)]) == exp, f"x86_64 hook mismatch @ {hex(site)} ({desc})"
        jmp = b"\xe9" + struct.pack("<i", target - (site + 5))
        padded = jmp + (b"\x90" * (len(exp) - 5))
        buf[site : site + len(exp)] = padded


ABI_PATCHERS = {
    "arm64-v8a": (0x3B933E, patch_arm64),
    "armeabi-v7a": (0x339179, patch_arm32),
    "x86": (0x2B0C4F, patch_x86),
    "x86_64": (0x36DFDB, patch_x86_64),
}


def patch_libflycast(raw_bytes: bytes, abi: str) -> bytes:
    help_off, fn = ABI_PATCHERS[abi]
    buf = bytearray(raw_bytes)

    actual_help = bytes(buf[help_off : help_off + len(OLD_HELP_BYTES)])
    if actual_help != OLD_HELP_BYTES:
        raise ValueError(f"[{abi}] Unexpected string at {hex(help_off)}: {actual_help!r}")
    buf[help_off : help_off + len(NEW_HELP_AND_LABEL)] = NEW_HELP_AND_LABEL

    fn(buf)
    print(f"  [{abi}] Patched HLE+LLE Fast GD-ROM turbo, fresh config key 'Fast2DRomLoad', default=ON, and UI checkbox.")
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
                    if len(parts) == 3 and parts[1] in ABI_PATCHERS:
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

        if patched_count != len(ABI_PATCHERS):
            raise RuntimeError(f"Expected to patch {len(ABI_PATCHERS)} ABIs, patched {patched_count}")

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
    parser = argparse.ArgumentParser(description="Patch Flycast 2.7 APK with HLE+LLE Fast GD-ROM Turbo & UI toggle")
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
