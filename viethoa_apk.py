#!/usr/bin/env python3
r"""
viethoa_apk.py — Bộ công cụ Việt hóa Game & Ứng dụng APK đa Engine.

Hỗ trợ tự động:
1. Nhận diện Engine game (Android Native XML/Smali, Unity IL2CPP/Mono, RPG Maker MV/MZ, Cocos2d, Godot, Ren'Py).
2. Trích xuất văn bản thông minh (strings.xml, arrays.xml, RPG Maker JSON, StreamingAssets/JSON, Unity global-metadata.dat, Smali).
3. Bảo toàn biến số & thẻ định dạng (%s, %1$d, {0}, \n, \C[1], <color=#...>) khi dịch tự động (Google Translate / Gemini / OpenAI).
4. Thay thế font chữ tiếng Việt (.ttf/.otf) chống lỗi ô vuông / vỡ dấu trong game.
5. Đóng gói lại APK, nâng cấp tương thích Android 11–16+ (32-bit/64-bit, trang nhớ 16KB), zipalign và ký chuẩn RSA-2048 (v1/v2/v3).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ANDROID_NS = "http://schemas.android.com/apk/res/android"
ET.register_namespace("android", ANDROID_NS)
ET.register_namespace("xliff", "urn:oasis:names:tc:xliff:document:1.2")

UNITY_METADATA_MAGIC = 0xFAB11BAF

SKIP_SMALI_PREFIXES = (
    "android/",
    "androidx/",
    "com/google/",
    "com/android/",
    "kotlin/",
    "kotlinx/",
    "okhttp3/",
    "okio/",
    "com/squareup/",
    "org/apache/",
    "org/intellij/",
    "org/jetbrains/",
    "io/reactivex/",
)

PLACEHOLDER_REGEX = re.compile(
    r"(%(?:\d+\$)?[-+# 0,(]*\d*(?:\.\d+)?[sdfFeEgGxXoOcCbBhHaA%]"
    r"|\{[0-9a-zA-Z_.:-]+\}"
    r"|\\[CNVGIPcnvgip]\[\d+\]"
    r"|\\[\.\|\!\>\<\^\$nrt]"
    r"|</?[a-zA-Z][^>]*>)"
)

CJK_REGEX = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af]")
LETTER_REGEX = re.compile(r"[A-Za-zÀ-ỹ\u0400-\u04FF]")
NON_TRANSLATABLE_PREFIXES = (
    "@string/",
    "@drawable/",
    "@mipmap/",
    "@style/",
    "@color/",
    "@dimen/",
    "@id/",
    "@layout/",
    "@anim/",
    "?attr/",
    "http://",
    "https://",
    "file://",
    "content://",
    "market://",
    "android.",
    "androidx.",
    "java.",
    "javax.",
    "kotlin.",
    "com.",
    "org.",
    "net.",
    "io.",
)

FILE_EXT_REGEX = re.compile(
    r"^[\w./\\-]+\.(?:png|jpg|jpeg|webp|gif|bmp|ogg|mp3|wav|m4a|mp4|webm|ttf|otf|fnt|"
    r"json|xml|csv|tsv|txt|dat|bin|so|dex|apk|jar|unity3d|bundle|prefab|mat|asset|shader|lua|js|html|css)$",
    re.IGNORECASE,
)


def run_cmd(cmd: List[str], check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=check)


def load_glossary(glossary_path: Optional[Path] = None) -> Dict[str, str]:
    default_path = Path(__file__).resolve().parent / "glossary" / "game_terms_vi.json"
    target = glossary_path or default_path
    if target.is_file():
        try:
            return json.loads(target.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def is_translatable_text(text: str, strict_identifier: bool = False) -> bool:
    if not text or not isinstance(text, str):
        return False
    s = text.strip()
    if not s or len(s) > 5000:
        return False
    if any(s.startswith(p) for p in NON_TRANSLATABLE_PREFIXES):
        return False
    if FILE_EXT_REGEX.match(s):
        return False
    if re.match(r"^#[0-9a-fA-F]{3,8}$", s):
        return False
    if re.match(r"^[0-9\s.,:;+\-*/=%()[\]{}<>|&$#@!~`^\"'\\?_]+$", s):
        return False
    # Base64 / hash / token-like single unbroken string
    if " " not in s and len(s) > 36 and re.match(r"^[A-Za-z0-9+/=_-]+$", s):
        return False
    # Temporarily strip placeholders to see if real words remain
    stripped = PLACEHOLDER_REGEX.sub(" ", s).strip()
    if not stripped:
        return False
    if CJK_REGEX.search(stripped):
        return True
    if not LETTER_REGEX.search(stripped):
        return False
    # Filter code identifiers (snake_case, CONSTANT_CASE, camelCase, path/like/this)
    if " " not in stripped:
        if "/" in stripped or "\\" in stripped or "_" in stripped or "::" in stripped:
            return False
        if re.match(r"^[a-z]+[A-Z][A-Za-z0-9]*$", stripped):
            return False
        if re.match(r"^[a-z0-9.-]+$", stripped):
            return False
        if strict_identifier and re.match(r"^[A-Z0-9_]+$", stripped) and len(stripped) > 4:
            return False
        if len(stripped) < 2:
            return False
    return True


def mask_placeholders(text: str) -> Tuple[str, List[str]]:
    tokens: List[str] = []

    def _repl(match: re.Match) -> str:
        idx = len(tokens)
        tokens.append(match.group(0))
        return f"{{99{idx}}}"

    masked = PLACEHOLDER_REGEX.sub(_repl, text)
    return masked, tokens


def unmask_placeholders(translated: str, tokens: List[str]) -> str:
    result = translated
    for idx, original_token in enumerate(tokens):
        pattern = re.compile(r"\{\s*99" + str(idx) + r"\s*\}")
        result = pattern.sub(lambda _, tok=original_token: tok, result)
    return result


def inspect_apk(apk_path: Path) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "file": str(apk_path),
        "size_mb": round(apk_path.stat().st_size / (1024 * 1024), 2),
        "total_entries": 0,
        "engines": [],
        "abis": [],
        "fonts": [],
        "has_unity_metadata": False,
        "has_rpgmaker_data": False,
        "localization_candidates": [],
    }

    abis = set()
    engines = set()
    with zipfile.ZipFile(apk_path, "r") as zf:
        names = zf.namelist()
        info["total_entries"] = len(names)
        for name in names:
            low = name.lower()
            if name.startswith("lib/"):
                parts = name.split("/")
                if len(parts) >= 3:
                    abis.add(parts[1])
            if low.endswith((".ttf", ".otf")):
                info["fonts"].append(name)
            if "libunity.so" in low or "libil2cpp.so" in low or name.startswith("assets/bin/Data/"):
                engines.add("Unity")
            if name == "assets/bin/Data/Managed/Metadata/global-metadata.dat":
                info["has_unity_metadata"] = True
            if name.startswith("assets/www/data/") and low.endswith(".json"):
                engines.add("RPG Maker MV/MZ")
                info["has_rpgmaker_data"] = True
            if "libcocos2d" in low or name.startswith("assets/src/project."):
                engines.add("Cocos2d")
            if "libgodot_android.so" in low or low.endswith(".pck"):
                engines.add("Godot")
            if "librenpython.so" in low or low.endswith((".rpy", ".rpyc")):
                engines.add("Ren'Py")
            if (
                name.startswith("assets/")
                and low.endswith((".json", ".xml", ".csv", ".tsv"))
                and any(k in low for k in ("lang", "locale", "i18n", "string", "text", "dialog", "trans", "vi", "en"))
            ):
                info["localization_candidates"].append(name)

    if not engines:
        engines.add("Android Native (Java/Kotlin)")
    else:
        engines.add("Android Wrapper + Resources")

    info["engines"] = sorted(engines)
    info["abis"] = sorted(abis)

    if shutil.which("aapt"):
        res = run_cmd(["aapt", "dump", "badging", str(apk_path)], check=False)
        if res.returncode == 0:
            for line in res.stdout.splitlines():
                if line.startswith("package:"):
                    info["package_line"] = line
                elif line.startswith("sdkVersion:"):
                    info["min_sdk"] = line.split(":", 1)[1].strip().strip("'")
                elif line.startswith("targetSdkVersion:"):
                    info["target_sdk"] = line.split(":", 1)[1].strip().strip("'")
                elif line.startswith("application-label:"):
                    info["app_label"] = line.split(":", 1)[1].strip().strip("'")

    return info


# -------------------------
# 1. Android XML Extractor
# -------------------------
def escape_android_xml_text(text: str) -> str:
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "'" and (i == 0 or text[i - 1] != "\\"):
            out.append("\\'")
        elif ch == '"' and (i == 0 or text[i - 1] != "\\"):
            out.append('\\"')
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def unescape_android_xml_text(text: str) -> str:
    return text.replace("\\'", "'").replace('\\"', '"')


def extract_android_xml(decoded_dir: Path, records: List[Dict[str, Any]]) -> int:
    count = 0
    values_dir = decoded_dir / "res" / "values"
    if not values_dir.is_dir():
        return 0

    for xml_name in ("strings.xml", "arrays.xml"):
        xml_path = values_dir / xml_name
        if not xml_path.is_file():
            continue
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
        except Exception:
            continue

        rel_file = str(xml_path.relative_to(decoded_dir))
        for elem in root:
            if elem.tag == "string":
                if elem.attrib.get("translatable", "true").lower() == "false":
                    continue
                if len(elem) > 0 or not elem.text:
                    continue
                name = elem.attrib.get("name", "")
                clean_text = unescape_android_xml_text(elem.text)
                if is_translatable_text(clean_text):
                    records.append({
                        "source_type": "android_xml",
                        "file": rel_file,
                        "key": f"string:{name}",
                        "original": clean_text,
                    })
                    count += 1
            elif elem.tag == "string-array":
                if elem.attrib.get("translatable", "true").lower() == "false":
                    continue
                arr_name = elem.attrib.get("name", "")
                for idx, item in enumerate(elem.findall("item")):
                    if len(item) > 0 or not item.text:
                        continue
                    clean_text = unescape_android_xml_text(item.text)
                    if is_translatable_text(clean_text):
                        records.append({
                            "source_type": "android_xml",
                            "file": rel_file,
                            "key": f"array:{arr_name}:{idx}",
                            "original": clean_text,
                        })
                        count += 1
    return count


def apply_android_xml(decoded_dir: Path, dictionary: Dict[str, str], create_values_vi: bool = True) -> int:
    updated = 0
    values_dir = decoded_dir / "res" / "values"
    if not values_dir.is_dir():
        return 0

    values_vi_dir = decoded_dir / "res" / "values-vi"
    if create_values_vi:
        values_vi_dir.mkdir(parents=True, exist_ok=True)

    for xml_name in ("strings.xml", "arrays.xml"):
        xml_path = values_dir / xml_name
        if not xml_path.is_file():
            continue
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
        except Exception:
            continue

        file_changed = False
        for elem in root:
            if elem.tag == "string":
                if elem.attrib.get("translatable", "true").lower() == "false" or len(elem) > 0 or not elem.text:
                    continue
                orig = unescape_android_xml_text(elem.text)
                tr = dictionary.get(orig)
                if tr and tr != orig:
                    elem.text = escape_android_xml_text(tr)
                    updated += 1
                    file_changed = True
            elif elem.tag == "string-array":
                if elem.attrib.get("translatable", "true").lower() == "false":
                    continue
                for item in elem.findall("item"):
                    if len(item) > 0 or not item.text:
                        continue
                    orig = unescape_android_xml_text(item.text)
                    tr = dictionary.get(orig)
                    if tr and tr != orig:
                        item.text = escape_android_xml_text(tr)
                        updated += 1
                        file_changed = True

        if file_changed:
            tree.write(xml_path, encoding="utf-8", xml_declaration=True)
            if create_values_vi:
                tree.write(values_vi_dir / xml_name, encoding="utf-8", xml_declaration=True)

    return updated


# -------------------------
# 2. RPG Maker MV / MZ JSON
# -------------------------
RPG_DB_FIELDS = ("name", "description", "nickname", "profile", "message1", "message2", "message3", "message4")


def _walk_rpg_event_list(cmd_list: List[Any], cb) -> None:
    if not isinstance(cmd_list, list):
        return
    for cmd in cmd_list:
        if not isinstance(cmd, dict):
            continue
        code = cmd.get("code")
        params = cmd.get("parameters")
        if not isinstance(params, list):
            continue
        if code in (401, 405) and len(params) >= 1 and isinstance(params[0], str):
            params[0] = cb(params[0])
        elif code == 101 and len(params) >= 5 and isinstance(params[4], str):
            params[4] = cb(params[4])
        elif code == 102 and len(params) >= 1 and isinstance(params[0], list):
            params[0] = [cb(choice) if isinstance(choice, str) else choice for choice in params[0]]
        elif code == 402 and len(params) >= 2 and isinstance(params[1], str):
            params[1] = cb(params[1])
        elif code in (320, 324, 325) and len(params) >= 2 and isinstance(params[1], str):
            params[1] = cb(params[1])


def process_rpgmaker_data(decoded_dir: Path, records: Optional[List[Dict[str, Any]]], dictionary: Optional[Dict[str, str]]) -> int:
    rpg_dir = decoded_dir / "assets" / "www" / "data"
    if not rpg_dir.is_dir():
        return 0

    count = 0
    for json_path in sorted(rpg_dir.glob("*.json")):
        try:
            data = json.loads(json_path.read_text(encoding="utf-8-sig"))
        except Exception:
            continue

        rel_file = str(json_path.relative_to(decoded_dir))
        changed = False

        def handle_str(val: str) -> str:
            nonlocal count, changed
            if not is_translatable_text(val):
                return val
            if records is not None:
                records.append({
                    "source_type": "rpgmaker",
                    "file": rel_file,
                    "key": json_path.name,
                    "original": val,
                })
                count += 1
                return val
            if dictionary is not None:
                tr = dictionary.get(val)
                if tr and tr != val:
                    changed = True
                    count += 1
                    return tr
            return val

        fname = json_path.name
        if fname == "System.json" and isinstance(data, dict):
            for k in ("gameTitle", "currencyUnit"):
                if isinstance(data.get(k), str):
                    data[k] = handle_str(data[k])
            for arr_key in ("armorTypes", "elements", "equipTypes", "skillTypes", "weaponTypes"):
                if isinstance(data.get(arr_key), list):
                    data[arr_key] = [handle_str(x) if isinstance(x, str) else x for x in data[arr_key]]
            terms = data.get("terms")
            if isinstance(terms, dict):
                for tk in ("basic", "commands", "params"):
                    if isinstance(terms.get(tk), list):
                        terms[tk] = [handle_str(x) if isinstance(x, str) else x for x in terms[tk]]
                msgs = terms.get("messages")
                if isinstance(msgs, dict):
                    for mk, mv in list(msgs.items()):
                        if isinstance(mv, str):
                            msgs[mk] = handle_str(mv)
        elif fname.startswith("Map") and fname != "MapInfos.json" and isinstance(data, dict):
            if isinstance(data.get("displayName"), str):
                data["displayName"] = handle_str(data["displayName"])
            events = data.get("events")
            if isinstance(events, list):
                for ev in events:
                    if not isinstance(ev, dict):
                        continue
                    for page in ev.get("pages", []) or []:
                        if isinstance(page, dict):
                            _walk_rpg_event_list(page.get("list", []), handle_str)
        elif fname == "CommonEvents.json" and isinstance(data, list):
            for ce in data:
                if isinstance(ce, dict):
                    _walk_rpg_event_list(ce.get("list", []), handle_str)
        elif fname == "Troops.json" and isinstance(data, list):
            for troop in data:
                if isinstance(troop, dict):
                    for page in troop.get("pages", []) or []:
                        if isinstance(page, dict):
                            _walk_rpg_event_list(page.get("list", []), handle_str)
        elif isinstance(data, list):
            for entry in data:
                if isinstance(entry, dict):
                    for field in RPG_DB_FIELDS:
                        if isinstance(entry.get(field), str):
                            entry[field] = handle_str(entry[field])

        if dictionary is not None and changed:
            json_path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    return count


# -------------------------
# 3. Generic JSON Assets
# -------------------------
def _walk_json_node(node: Any, path_key: str, cb) -> Any:
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            low_k = str(k).lower()
            if low_k in ("id", "uuid", "guid", "hash", "md5", "sha256", "url", "uri", "path", "file", "icon", "sprite", "sound", "prefab"):
                out[k] = v
            else:
                out[k] = _walk_json_node(v, f"{path_key}.{k}" if path_key else str(k), cb)
        return out
    if isinstance(node, list):
        return [_walk_json_node(item, f"{path_key}[{i}]", cb) for i, item in enumerate(node)]
    if isinstance(node, str):
        return cb(node, path_key)
    return node


def process_json_assets(
    decoded_dir: Path,
    records: Optional[List[Dict[str, Any]]],
    dictionary: Optional[Dict[str, str]],
    scan_all_json: bool = False,
) -> int:
    assets_dir = decoded_dir / "assets"
    if not assets_dir.is_dir():
        return 0

    count = 0
    for json_path in sorted(assets_dir.rglob("*.json")):
        # Skip RPG Maker data folder (handled by dedicated processor)
        if "assets/www/data/" in json_path.as_posix():
            continue
        low_rel = json_path.relative_to(assets_dir).as_posix().lower()
        if not scan_all_json and not any(
            kw in low_rel for kw in ("lang", "locale", "i18n", "string", "text", "dialog", "trans", "en", "story", "quest", "ui")
        ):
            continue
        if json_path.stat().st_size > 15 * 1024 * 1024:
            continue
        try:
            data = json.loads(json_path.read_text(encoding="utf-8-sig"))
        except Exception:
            continue

        rel_file = str(json_path.relative_to(decoded_dir))
        changed = False

        def handle_val(val: str, key_path: str) -> str:
            nonlocal count, changed
            if not is_translatable_text(val, strict_identifier=True):
                return val
            if records is not None:
                records.append({
                    "source_type": "json_asset",
                    "file": rel_file,
                    "key": key_path,
                    "original": val,
                })
                count += 1
                return val
            if dictionary is not None:
                tr = dictionary.get(val)
                if tr and tr != val:
                    changed = True
                    count += 1
                    return tr
            return val

        new_data = _walk_json_node(data, "", handle_val)
        if dictionary is not None and changed:
            json_path.write_text(json.dumps(new_data, ensure_ascii=False, indent=2), encoding="utf-8")

    return count


# -------------------------
# 4. Unity global-metadata.dat
# -------------------------
def extract_unity_metadata(decoded_dir: Path, records: List[Dict[str, Any]]) -> int:
    meta_path = decoded_dir / "assets" / "bin" / "Data" / "Managed" / "Metadata" / "global-metadata.dat"
    if not meta_path.is_file():
        return 0

    raw = meta_path.read_bytes()
    if len(raw) < 24:
        return 0
    magic, version, lit_off, lit_size, data_off, data_size = struct.unpack_from("<Iiiiii", raw, 0)
    if magic != UNITY_METADATA_MAGIC or not (21 <= version <= 35):
        print(f"[!] global-metadata.dat đã bị mã hóa hoặc phiên bản không chuẩn (magic={hex(magic)}, v={version}).")
        return 0

    num_literals = lit_size // 8
    count = 0
    rel_file = str(meta_path.relative_to(decoded_dir))
    for i in range(num_literals):
        str_len, str_idx = struct.unpack_from("<Ii", raw, lit_off + i * 8)
        start = data_off + str_idx
        end = start + str_len
        if start < 0 or end > len(raw) or str_len == 0 or str_len > 2000:
            continue
        try:
            s = raw[start:end].decode("utf-8")
        except UnicodeDecodeError:
            continue
        if is_translatable_text(s, strict_identifier=True):
            records.append({
                "source_type": "unity_metadata",
                "file": rel_file,
                "key": f"literal:{i}",
                "original": s,
            })
            count += 1
    return count


def apply_unity_metadata(decoded_dir: Path, dictionary: Dict[str, str]) -> int:
    meta_path = decoded_dir / "assets" / "bin" / "Data" / "Managed" / "Metadata" / "global-metadata.dat"
    if not meta_path.is_file():
        return 0

    raw = bytearray(meta_path.read_bytes())
    if len(raw) < 24:
        return 0
    magic, version, lit_off, lit_size, data_off, data_size = struct.unpack_from("<Iiiiii", raw, 0)
    if magic != UNITY_METADATA_MAGIC or not (21 <= version <= 35):
        return 0

    num_literals = lit_size // 8
    new_pool = bytearray()
    updated = 0
    new_descriptors: List[Tuple[int, int]] = []

    for i in range(num_literals):
        str_len, str_idx = struct.unpack_from("<Ii", raw, lit_off + i * 8)
        start = data_off + str_idx
        end = start + str_len
        orig_bytes = bytes(raw[start:end]) if 0 <= start <= end <= len(raw) else b""
        replacement_bytes = orig_bytes
        if 0 < str_len <= 2000:
            try:
                s = orig_bytes.decode("utf-8")
                tr = dictionary.get(s)
                if tr and tr != s:
                    replacement_bytes = tr.encode("utf-8")
                    updated += 1
            except UnicodeDecodeError:
                pass
        cur_data_idx = len(new_pool)
        new_pool.extend(replacement_bytes)
        new_descriptors.append((len(replacement_bytes), cur_data_idx))

    if updated == 0:
        return 0

    # Align EOF to 4 bytes and append new stringLiteralData block so no other metadata table shifts
    while len(raw) % 4 != 0:
        raw.append(0)
    new_data_off = len(raw)
    raw.extend(new_pool)
    new_data_size = len(new_pool)

    for i, (slen, sidx) in enumerate(new_descriptors):
        struct.pack_into("<Ii", raw, lit_off + i * 8, slen, sidx)
    struct.pack_into("<ii", raw, 16, new_data_off, new_data_size)

    meta_path.write_bytes(bytes(raw))
    return updated


# -------------------------
# 5. Smali Const-String
# -------------------------
SMALI_CONST_STR_RE = re.compile(r'^(\s*const-string(?:/jumbo)?\s+[vp]\d+,\s*)"((?:[^"\\]|\\.)*)"(\s*)$')


def decode_smali_string(escaped: str) -> str:
    out = []
    i = 0
    n = len(escaped)
    while i < n:
        if escaped[i] == "\\" and i + 1 < n:
            nxt = escaped[i + 1]
            if nxt == "n":
                out.append("\n")
                i += 2
            elif nxt == "r":
                out.append("\r")
                i += 2
            elif nxt == "t":
                out.append("\t")
                i += 2
            elif nxt in ('"', "'", "\\"):
                out.append(nxt)
                i += 2
            elif nxt == "u" and i + 5 < n:
                try:
                    out.append(chr(int(escaped[i + 2 : i + 6], 16)))
                    i += 6
                except ValueError:
                    out.append(escaped[i])
                    i += 1
            else:
                out.append(escaped[i])
                i += 1
        else:
            out.append(escaped[i])
            i += 1
    return "".join(out)


def encode_smali_string(text: str) -> str:
    out = []
    for ch in text:
        code = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif 0x20 <= code <= 0x7E:
            out.append(ch)
        elif code <= 0xFFFF:
            out.append(f"\\u{code:04x}")
        else:
            encoded = ch.encode("utf-16-be")
            hi, lo = struct.unpack(">HH", encoded)
            out.append(f"\\u{hi:04x}\\u{lo:04x}")
    return "".join(out)


def process_smali_strings(
    decoded_dir: Path,
    records: Optional[List[Dict[str, Any]]],
    dictionary: Optional[Dict[str, str]],
    package_prefix: Optional[str] = None,
) -> int:
    count = 0
    norm_prefix = package_prefix.replace(".", "/").strip("/") if package_prefix else None

    for smali_root in sorted(decoded_dir.glob("smali*")):
        if not smali_root.is_dir():
            continue
        for smali_file in smali_root.rglob("*.smali"):
            rel_pkg = smali_file.relative_to(smali_root).as_posix()
            if norm_prefix:
                if not rel_pkg.startswith(norm_prefix):
                    continue
            elif any(rel_pkg.startswith(skip) for skip in SKIP_SMALI_PREFIXES):
                continue

            try:
                lines = smali_file.read_text(encoding="utf-8").splitlines(keepends=True)
            except Exception:
                continue

            changed = False
            rel_file = str(smali_file.relative_to(decoded_dir))
            new_lines = []
            for line_no, line in enumerate(lines, 1):
                stripped_line = line.rstrip("\r\n")
                ending = line[len(stripped_line) :]
                m = SMALI_CONST_STR_RE.match(stripped_line)
                if m:
                    prefix, raw_lit, suffix = m.groups()
                    decoded_str = decode_smali_string(raw_lit)
                    if is_translatable_text(decoded_str, strict_identifier=True) and (" " in decoded_str or CJK_REGEX.search(decoded_str)):
                        if records is not None:
                            records.append({
                                "source_type": "smali",
                                "file": rel_file,
                                "key": f"L{line_no}",
                                "original": decoded_str,
                            })
                            count += 1
                        elif dictionary is not None:
                            tr = dictionary.get(decoded_str)
                            if tr and tr != decoded_str:
                                encoded_tr = encode_smali_string(tr)
                                line = f'{prefix}"{encoded_tr}"{suffix}{ending}'
                                changed = True
                                count += 1
                new_lines.append(line)

            if dictionary is not None and changed:
                smali_file.write_text("".join(new_lines), encoding="utf-8")

    return count


# -------------------------
# 6. Auto Translation
# -------------------------
def translate_google_single(text: str, source_lang: str = "auto", target_lang: str = "vi") -> str:
    masked, tokens = mask_placeholders(text)
    params = urllib.parse.urlencode({
        "client": "gtx",
        "sl": source_lang,
        "tl": target_lang,
        "dt": "t",
        "q": masked,
    })
    url = f"https://translate.googleapis.com/translate_a/single?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            translated = "".join(part[0] for part in payload[0] if part and part[0])
            return unmask_placeholders(translated, tokens)
        except Exception:
            if attempt == 2:
                return text
            time.sleep(0.6 * (attempt + 1))
    return text


def translate_gemini_batch(texts: List[str], api_key: str, target_lang: str = "vi") -> Dict[str, str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    masked_items = []
    token_map: List[Tuple[str, List[str]]] = []
    for t in texts:
        m, toks = mask_placeholders(t)
        masked_items.append(m)
        token_map.append((t, toks))

    prompt = (
        "Bạn là chuyên gia Việt hóa game mobile. Dịch danh sách chuỗi JSON sau sang tiếng Việt tự nhiên, "
        "ngắn gọn vừa khung UI game, đúng văn phong game (RPG/hành động). "
        "BẮT BUỘC giữ nguyên tuyệt đối các ký hiệu placeholder dạng {990}, {991}... "
        "Chỉ trả về đúng một mảng JSON các chuỗi đã dịch có cùng số phần tử.\n\n"
        + json.dumps(masked_items, ensure_ascii=False)
    )
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
    }).encode("utf-8")

    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=45) as resp:
        res_json = json.loads(resp.read().decode("utf-8"))

    raw_out = res_json["candidates"][0]["content"]["parts"][0]["text"]
    translated_list = json.loads(raw_out)
    result: Dict[str, str] = {}
    if isinstance(translated_list, list) and len(translated_list) == len(token_map):
        for (orig, toks), tr_item in zip(token_map, translated_list):
            if isinstance(tr_item, str) and tr_item.strip():
                result[orig] = unmask_placeholders(tr_item, toks)
    return result


def translate_dictionary(
    workdir: Path,
    engine: str = "google",
    source_lang: str = "auto",
    target_lang: str = "vi",
    workers: int = 8,
    max_strings: int = 0,
) -> Tuple[int, int]:
    dict_path = workdir / "dictionary_vi.json"
    if not dict_path.is_file():
        raise FileNotFoundError(f"Không tìm thấy {dict_path}. Hãy chạy lệnh 'extract' trước.")

    dictionary: Dict[str, str] = json.loads(dict_path.read_text(encoding="utf-8"))
    glossary = load_glossary()

    # Pre-fill exact glossary matches (case-sensitive & Title-case check)
    glossary_hits = 0
    for orig, cur_val in list(dictionary.items()):
        if cur_val:
            continue
        stripped = orig.strip()
        if stripped in glossary:
            dictionary[orig] = orig.replace(stripped, glossary[stripped], 1)
            glossary_hits += 1

    pending = [k for k, v in dictionary.items() if not v]
    if max_strings > 0:
        pending = pending[:max_strings]

    total_pending = len(pending)
    print(f"[*] Khớp từ điển thuật ngữ game: {glossary_hits} chuỗi. Cần dịch tự động: {total_pending} chuỗi (engine={engine}).")

    translated_count = glossary_hits
    if total_pending == 0:
        dict_path.write_text(json.dumps(dictionary, ensure_ascii=False, indent=2), encoding="utf-8")
        return translated_count, len(dictionary)

    if engine == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            print("[!] Thiếu biến môi trường GEMINI_API_KEY, tự động chuyển sang Google Translate.")
            engine = "google"
        else:
            batch_size = 40
            for start in range(0, total_pending, batch_size):
                batch = pending[start : start + batch_size]
                try:
                    batch_res = translate_gemini_batch(batch, api_key, target_lang=target_lang)
                    for k, v in batch_res.items():
                        dictionary[k] = v
                        translated_count += 1
                except Exception as exc:
                    print(f"[!] Lỗi batch Gemini ({exc}), fallback Google cho batch này...")
                    for k in batch:
                        dictionary[k] = translate_google_single(k, source_lang, target_lang)
                        translated_count += 1
                print(f"    -> Đã dịch {min(start + batch_size, total_pending)}/{total_pending} chuỗi...")
                dict_path.write_text(json.dumps(dictionary, ensure_ascii=False, indent=2), encoding="utf-8")

    if engine == "google":
        done = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            future_to_key = {
                pool.submit(translate_google_single, key, source_lang, target_lang): key for key in pending
            }
            for fut in concurrent.futures.as_completed(future_to_key):
                key = future_to_key[fut]
                try:
                    dictionary[key] = fut.result()
                    translated_count += 1
                except Exception:
                    dictionary[key] = key
                done += 1
                if done % 50 == 0 or done == total_pending:
                    print(f"    -> Đã dịch {done}/{total_pending} chuỗi...")
                    dict_path.write_text(json.dumps(dictionary, ensure_ascii=False, indent=2), encoding="utf-8")

    dict_path.write_text(json.dumps(dictionary, ensure_ascii=False, indent=2), encoding="utf-8")
    return translated_count, len(dictionary)


# -------------------------
# 7. Font Injection & Android 11-16+ Compatibility
# -------------------------
def inject_vietnamese_font(decoded_dir: Path, font_path: Path) -> List[str]:
    if not font_path.is_file():
        raise FileNotFoundError(f"Không tìm thấy file font: {font_path}")

    replaced: List[str] = []
    for search_root in (decoded_dir / "assets", decoded_dir / "res"):
        if not search_root.is_dir():
            continue
        for target_font in search_root.rglob("*"):
            if target_font.is_file() and target_font.suffix.lower() in (".ttf", ".otf"):
                shutil.copyfile(font_path, target_font)
                replaced.append(str(target_font.relative_to(decoded_dir)))
    return replaced


def patch_android11_plus_compat(decoded_dir: Path) -> None:
    yml_path = decoded_dir / "apktool.yml"
    target_sdk = 30
    if yml_path.is_file():
        yml_text = yml_path.read_text(encoding="utf-8")
        m_min = re.search(r"minSdkVersion:\s*'?(\d+)'?", yml_text)
        if m_min and int(m_min.group(1)) < 14:
            yml_text = re.sub(r"minSdkVersion:\s*'?\d+'?", "minSdkVersion: '14'", yml_text)
        m_target = re.search(r"targetSdkVersion:\s*'?(\d+)'?", yml_text)
        if m_target:
            cur_target = int(m_target.group(1))
            if cur_target < 30:
                yml_text = re.sub(r"targetSdkVersion:\s*'?\d+'?", "targetSdkVersion: '30'", yml_text)
                target_sdk = 30
            else:
                target_sdk = cur_target
        yml_path.write_text(yml_text, encoding="utf-8")

    manifest_path = decoded_dir / "AndroidManifest.xml"
    if not manifest_path.is_file():
        return
    try:
        tree = ET.parse(manifest_path)
        root = tree.getroot()
    except Exception:
        return

    inst_attr = f"{{{ANDROID_NS}}}installLocation"
    if root.attrib.get(inst_attr) == "preferExternal":
        root.attrib[inst_attr] = "auto"

    app_elem = root.find("application")
    if app_elem is not None:
        app_elem.attrib.setdefault(f"{{{ANDROID_NS}}}requestLegacyExternalStorage", "true")
        app_elem.attrib.setdefault(f"{{{ANDROID_NS}}}extractNativeLibs", "true")
        if target_sdk >= 31:
            exported_attr = f"{{{ANDROID_NS}}}exported"
            for tag in ("activity", "activity-alias", "service", "receiver"):
                for comp in app_elem.findall(tag):
                    if comp.find("intent-filter") is not None and exported_attr not in comp.attrib:
                        comp.attrib[exported_attr] = "true" if tag in ("activity", "activity-alias") else "false"

    tree.write(manifest_path, encoding="utf-8", xml_declaration=True)


def build_and_sign_apk(
    workdir: Path,
    output_apk: Path,
    fix_android11: bool = True,
    keystore_path: Optional[Path] = None,
    ks_pass: str = "viethoa123",
    key_alias: str = "viethoa",
) -> None:
    decoded_dir = workdir / "decoded"
    dict_path = workdir / "dictionary_vi.json"
    if not decoded_dir.is_dir():
        raise FileNotFoundError(f"Không tìm thấy thư mục giải nén {decoded_dir}")

    if dict_path.is_file():
        dictionary = json.loads(dict_path.read_text(encoding="utf-8"))
        c_xml = apply_android_xml(decoded_dir, dictionary, create_values_vi=True)
        c_rpg = process_rpgmaker_data(decoded_dir, None, dictionary)
        c_json = process_json_assets(decoded_dir, None, dictionary, scan_all_json=True)
        c_unity = apply_unity_metadata(decoded_dir, dictionary)
        c_smali = process_smali_strings(decoded_dir, None, dictionary)
        print(
            f"[*] Đã ghi bản dịch tiếng Việt: XML={c_xml}, RPGMaker={c_rpg}, "
            f"JSON={c_json}, UnityMetadata={c_unity}, Smali={c_smali}"
        )

    if fix_android11:
        print("[*] Áp dụng bản vá tương thích Android 11–16+ (Scoped Storage, SDK >= 30, Native Libs)...")
        patch_android11_plus_compat(decoded_dir)

    unsigned_apk = workdir / "unsigned.apk"
    aligned_apk = workdir / "aligned.apk"
    if unsigned_apk.exists():
        unsigned_apk.unlink()
    if aligned_apk.exists():
        aligned_apk.unlink()

    print("[*] Đang đóng gói lại APK bằng apktool...")
    res = run_cmd(["apktool", "b", str(decoded_dir), "-o", str(unsigned_apk)], check=False)
    if res.returncode != 0:
        print("[!] Thử đóng gói lại với --use-aapt2...")
        res2 = run_cmd(["apktool", "b", "--use-aapt2", str(decoded_dir), "-o", str(unsigned_apk)], check=False)
        if res2.returncode != 0:
            raise RuntimeError(f"Lỗi apktool build:\n{res2.stderr or res.stderr}")

    print("[*] Đang căn chỉnh zipalign (chuẩn 4-byte & hỗ trợ trang nhớ 16KB cho Android 15/16)...")
    help_za = run_cmd(["zipalign"], check=False)
    za_output = (help_za.stdout or "") + (help_za.stderr or "")
    if "-P <pagesize_kb>" in za_output or "-P " in za_output:
        za_cmd = ["zipalign", "-P", "16", "-f", "4", str(unsigned_apk), str(aligned_apk)]
    else:
        za_cmd = ["zipalign", "-p", "-f", "4", str(unsigned_apk), str(aligned_apk)]
    run_cmd(za_cmd, check=True)

    ks = keystore_path or (workdir / "viethoa-release.keystore")
    if not ks.is_file():
        print("[*] Tạo chữ ký số RSA-2048 SHA256 mới...")
        run_cmd([
            "keytool",
            "-genkeypair",
            "-v",
            "-keystore",
            str(ks),
            "-storepass",
            ks_pass,
            "-keypass",
            ks_pass,
            "-alias",
            key_alias,
            "-keyalg",
            "RSA",
            "-keysize",
            "2048",
            "-sigalg",
            "SHA256withRSA",
            "-validity",
            "10000",
            "-dname",
            "CN=VietHoa Game APK, OU=Localization, O=VietHoa, C=VN",
        ])

    output_apk.parent.mkdir(parents=True, exist_ok=True)
    print("[*] Đang ký APK chuẩn APK Signature Scheme v1 + v2 + v3...")
    run_cmd([
        "apksigner",
        "sign",
        "--ks",
        str(ks),
        "--ks-pass",
        f"pass:{ks_pass}",
        "--key-pass",
        f"pass:{ks_pass}",
        "--ks-key-alias",
        key_alias,
        "--v1-signing-enabled",
        "true",
        "--v2-signing-enabled",
        "true",
        "--v3-signing-enabled",
        "true",
        "--out",
        str(output_apk),
        str(aligned_apk),
    ])

    run_cmd(["apksigner", "verify", "-v", str(output_apk)], check=True)
    print(f"[✓] Hoàn tất! File APK Việt hóa đã sẵn sàng cài đặt: {output_apk}")


def extract_pipeline(
    apk_path: Path,
    workdir: Path,
    include_smali: bool = False,
    include_unity_metadata: bool = False,
    scan_all_json: bool = False,
    smali_package: Optional[str] = None,
) -> Dict[str, Any]:
    workdir.mkdir(parents=True, exist_ok=True)
    decoded_dir = workdir / "decoded"

    decode_cmd = ["apktool", "d", str(apk_path), "-o", str(decoded_dir), "-f"]
    if not include_smali:
        decode_cmd.insert(2, "-s")

    print(f"[*] Đang giải nén APK: {' '.join(decode_cmd)}")
    run_cmd(decode_cmd, check=True)

    records: List[Dict[str, Any]] = []
    c_xml = extract_android_xml(decoded_dir, records)
    c_rpg = process_rpgmaker_data(decoded_dir, records, None)
    c_json = process_json_assets(decoded_dir, records, None, scan_all_json=scan_all_json)
    c_unity = extract_unity_metadata(decoded_dir, records) if include_unity_metadata else 0
    c_smali = process_smali_strings(decoded_dir, records, None, package_prefix=smali_package) if include_smali else 0

    records_path = workdir / "extracted_records.json"
    records_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    dict_path = workdir / "dictionary_vi.json"
    existing: Dict[str, str] = {}
    if dict_path.is_file():
        try:
            existing = json.loads(dict_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    dictionary: Dict[str, str] = {}
    for rec in records:
        orig = rec["original"]
        dictionary[orig] = existing.get(orig, "")

    dict_path.write_text(json.dumps(dictionary, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {
        "android_xml": c_xml,
        "rpgmaker": c_rpg,
        "json_assets": c_json,
        "unity_metadata": c_unity,
        "smali": c_smali,
        "total_occurrences": len(records),
        "unique_strings": len(dictionary),
        "dictionary_file": str(dict_path),
    }
    print(f"[✓] Trích xuất hoàn tất: {json.dumps(summary, ensure_ascii=False)}")
    return summary


def build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="viethoa_apk.py",
        description="Bộ công cụ Việt hóa Game & Ứng dụng APK đa Engine (hỗ trợ Android 11–16+).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_ins = sub.add_parser("inspect", help="Phân tích APK: nhận diện Engine game, font chữ, kiến trúc CPU và SDK")
    p_ins.add_argument("apk", type=Path, help="Đường dẫn file .apk")

    p_ext = sub.add_parser("extract", help="Giải nén APK và trích xuất toàn bộ chuỗi văn bản ra dictionary_vi.json")
    p_ext.add_argument("apk", type=Path, help="Đường dẫn file .apk gốc")
    p_ext.add_argument("-o", "--workdir", type=Path, default=Path("work/game"), help="Thư mục làm việc")
    p_ext.add_argument("--include-smali", action="store_true", help="Quét cả chuỗi cứng trong mã Smali (classes.dex)")
    p_ext.add_argument("--smali-package", type=str, default=None, help="Chỉ quét Smali trong package chỉ định (vd: com.game)")
    p_ext.add_argument("--include-unity-metadata", action="store_true", help="Trích xuất global-metadata.dat của game Unity IL2CPP")
    p_ext.add_argument("--scan-all-json", action="store_true", help="Quét mọi file .json trong assets/")

    p_tr = sub.add_parser("translate", help="Dịch tự động file dictionary_vi.json sang tiếng Việt")
    p_tr.add_argument("workdir", type=Path, help="Thư mục làm việc chứa dictionary_vi.json")
    p_tr.add_argument("--engine", choices=["google", "gemini"], default="google", help="Bộ máy dịch (google miễn phí hoặc gemini)")
    p_tr.add_argument("--source", default="auto", help="Ngôn ngữ gốc (auto, en, ja, zh-CN, ko...)")
    p_tr.add_argument("--target", default="vi", help="Ngôn ngữ đích (mặc định: vi)")
    p_tr.add_argument("--workers", type=int, default=8, help="Số luồng dịch song song")
    p_tr.add_argument("--max-strings", type=int, default=0, help="Giới hạn số chuỗi dịch thử nghiệm (0 = dịch toàn bộ)")

    p_font = sub.add_parser("inject-font", help="Thay font chữ tiếng Việt (.ttf/.otf) vào game chống lỗi ô vuông/vỡ dấu")
    p_font.add_argument("workdir", type=Path, help="Thư mục làm việc đã giải nén")
    p_font.add_argument("--font", type=Path, required=True, help="Đường dẫn file font Unicode tiếng Việt (.ttf/.otf)")

    p_bld = sub.add_parser("build", help="Áp dụng bản dịch, vá Android 11–16+, đóng gói, zipalign và ký APK")
    p_bld.add_argument("workdir", type=Path, help="Thư mục làm việc")
    p_bld.add_argument("-o", "--output", type=Path, required=True, help="Đường dẫn file .apk đầu ra")
    p_bld.add_argument("--no-fix-android11", action="store_true", help="Tắt tự động nâng cấp tương thích Android 11–16+")
    p_bld.add_argument("--keystore", type=Path, default=None, help="File keystore tùy chọn")

    p_auto = sub.add_parser("auto", help="Chạy trọn gói 1 lệnh: Phân tích -> Trích xuất -> Dịch tiếng Việt -> Đóng gói & Ký APK")
    p_auto.add_argument("apk", type=Path, help="Đường dẫn file .apk gốc")
    p_auto.add_argument("-o", "--output", type=Path, required=True, help="Đường dẫn file .apk Việt hóa đầu ra")
    p_auto.add_argument("-w", "--workdir", type=Path, default=Path("work/auto_job"), help="Thư mục tạm")
    p_auto.add_argument("--engine", choices=["google", "gemini"], default="google", help="Bộ máy dịch (google hoặc gemini)")
    p_auto.add_argument("--source", default="auto", help="Ngôn ngữ gốc (auto, en, ja, zh-CN, ko...)")
    p_auto.add_argument("--font", type=Path, default=None, help="File font tiếng Việt (.ttf) tùy chọn để nhúng vào game")
    p_auto.add_argument("--include-smali", action="store_true", help="Dịch cả chuỗi trong Smali")
    p_auto.add_argument("--include-unity-metadata", action="store_true", help="Dịch cả global-metadata.dat (Unity)")
    p_auto.add_argument("--scan-all-json", action="store_true", help="Quét mọi file JSON trong assets/")
    p_auto.add_argument("--max-strings", type=int, default=0, help="Giới hạn số chuỗi dịch (0 = tất cả)")

    return parser


def main() -> int:
    parser = build_cli()
    args = parser.parse_args()

    if args.command == "inspect":
        report = inspect_apk(args.apk)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    if args.command == "extract":
        extract_pipeline(
            apk_path=args.apk,
            workdir=args.workdir,
            include_smali=args.include_smali,
            include_unity_metadata=args.include_unity_metadata,
            scan_all_json=args.scan_all_json,
            smali_package=args.smali_package,
        )
        return 0

    if args.command == "translate":
        translate_dictionary(
            workdir=args.workdir,
            engine=args.engine,
            source_lang=args.source,
            target_lang=args.target,
            workers=args.workers,
            max_strings=args.max_strings,
        )
        return 0

    if args.command == "inject-font":
        replaced = inject_vietnamese_font(args.workdir / "decoded", args.font)
        print(f"[✓] Đã thay thế {len(replaced)} file font tiếng Việt: {replaced}")
        return 0

    if args.command == "build":
        build_and_sign_apk(
            workdir=args.workdir,
            output_apk=args.output,
            fix_android11=not args.no_fix_android11,
            keystore_path=args.keystore,
        )
        return 0

    if args.command == "auto":
        info = inspect_apk(args.apk)
        print("[*] Thông tin APK:", json.dumps(info, ensure_ascii=False))
        extract_pipeline(
            apk_path=args.apk,
            workdir=args.workdir,
            include_smali=args.include_smali,
            include_unity_metadata=args.include_unity_metadata or info.get("has_unity_metadata", False),
            scan_all_json=args.scan_all_json or info.get("has_rpgmaker_data", False),
        )
        translate_dictionary(
            workdir=args.workdir,
            engine=args.engine,
            source_lang=args.source,
            max_strings=args.max_strings,
        )
        if args.font:
            replaced = inject_vietnamese_font(args.workdir / "decoded", args.font)
            print(f"[*] Đã nhúng font tiếng Việt vào {len(replaced)} file font.")
        build_and_sign_apk(
            workdir=args.workdir,
            output_apk=args.output,
            fix_android11=True,
        )
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
