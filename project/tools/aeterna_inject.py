#!/usr/bin/env python3
"""Unity TextAsset & TMP font injection and 3-file candidate builder (build-agnostic)."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from aeterna_csv import extract_localization_csv, reread_localized_csv, translations_to_csv  # noqa: E402
from aeterna_validate import ttf_cmap  # noqa: E402

RESOURCE_NAMES = (
    "sharedassets1.assets",
    "resources.assets",
    "resources.assets.resS",
    "level1",
    "Managed/Assembly-CSharp.dll",
)

REWIRED_LANGUAGE_PATH_ID = 2323
LEVEL1_JP_LABEL_PATH_ID = 27641
LEVEL1_JP_EVENT_PATH_ID = 29384
PATCHER_CSPROJ = TOOLS_DIR / "patch_assembly_csharp" / "PatchAssemblyCSharp.csproj"
PATCHER_EXE = TOOLS_DIR / "patch_assembly_csharp" / "bin" / "Release" / "net6.0" / "PatchAssemblyCSharp.exe"

PRESERVE_FROM_GAME = (
    "m_GameObject",
    "m_Enabled",
    "m_Script",
    "m_Name",
    "hashCode",
    "material",
    "materialHashCode",
    "m_SourceFontFileGUID",
    "m_SourceFontFile",
    "m_AtlasTextures",
    "atlas",
    "fallbackFontAssets",
    "m_FallbackFontAssetTable",
    "m_FontWeightTable",
    "fontWeights",
    "normalStyle",
    "normalSpacingOffset",
    "boldStyle",
    "boldSpacing",
    "italicStyle",
    "tabSize",
)

EXPECTED_ATLAS_BYTES = 4096 * 4096
PRINTABLE_ASCII = set(range(0x20, 0x7F))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def ks_x_1001_hangul() -> set[int]:
    return {
        ord(bytes((lead, trail)).decode("euc_kr"))
        for lead in range(0xB0, 0xC9)
        for trail in range(0xA1, 0xFF)
    }


def _find_by_name(env: Any, type_name: str, target_name: str, expected_path_id: int | None = None) -> Any:
    if expected_path_id is not None:
        matches = [o for o in env.objects if o.path_id == expected_path_id and o.type.name == type_name]
        if len(matches) == 1:
            return matches[0]
    found = []
    for obj in env.objects:
        if obj.type.name != type_name:
            continue
        try:
            data = obj.read(check_read=False) if type_name == "MonoBehaviour" else obj.read()
            name = getattr(data, "m_Name", None) or getattr(data, "name", "")
        except Exception:
            continue
        if name == target_name:
            found.append(obj)
    if len(found) != 1:
        raise ValueError(f"expected one {type_name} named {target_name!r}, got {len(found)}")
    return found[0]


def _parse_rewired_strings(raw: bytes) -> tuple[bytes, list[str], bytes]:
    if len(raw) < 36:
        raise ValueError(f"Rewired LanguageData buffer too short: {len(raw)}")
    header = raw[:28]
    pos = 28
    strings: list[str] = []
    limit = len(raw) - 4
    while pos < limit:
        slen = struct.unpack_from("<i", raw, pos)[0]
        if slen < 0 or pos + 4 + slen > limit:
            raise ValueError(f"Invalid Rewired string length {slen} at offset {pos}")
        strings.append(raw[pos + 4 : pos + 4 + slen].decode("utf-8"))
        pos += 4 + ((slen + 3) // 4) * 4
    if pos != limit:
        raise ValueError(f"Rewired LanguageData alignment mismatch: {pos} != {limit}")
    tail = raw[limit:]
    if tail != b"\x00\x00\x00\x00":
        raise ValueError(f"Unexpected Rewired LanguageData trailing bytes: {tail.hex()}")
    return header, strings, tail


def _serialize_rewired_strings(header: bytes, strings: list[str], tail: bytes) -> bytes:
    buf = bytearray(header)
    for text in strings:
        encoded = text.encode("utf-8")
        buf.extend(struct.pack("<i", len(encoded)))
        buf.extend(encoded)
        pad = (-len(encoded)) % 4
        if pad:
            buf.extend(b"\x00" * pad)
    buf.extend(tail)
    return bytes(buf)


def inject_rewired_language(env: Any, rewired_ko_path: Path, *, path_id: int = REWIRED_LANGUAGE_PATH_ID) -> dict[str, Any]:
    doc = json.loads(rewired_ko_path.read_text(encoding="utf-8"))
    entries = doc.get("entries")
    if not isinstance(entries, list) or len(entries) != 61:
        raise ValueError(f"expected 61 Rewired entries in {rewired_ko_path}, got {len(entries) if isinstance(entries, list) else type(entries)}")
    expected_name = doc.get("m_Name", "DefaultJapanese")
    if expected_name != "DefaultJapanese":
        raise ValueError(f"m_Name must remain 'DefaultJapanese', got {expected_name!r}")

    matches = [o for o in env.objects if o.path_id == path_id and o.type.name == "MonoBehaviour"]
    if len(matches) != 1:
        raise ValueError(f"expected one Rewired MonoBehaviour at path_id={path_id}, got {len(matches)}")
    obj = matches[0]
    raw = bytes(obj.get_raw_data())
    header, orig_strings, tail = _parse_rewired_strings(raw)
    if len(orig_strings) != 62 or orig_strings[0] != "DefaultJapanese":
        raise ValueError(f"unexpected DefaultJapanese layout: count={len(orig_strings)}, name={orig_strings[:1]}")

    ordered = sorted(entries, key=lambda e: int(e["index"]))
    if [int(e["index"]) for e in ordered] != list(range(1, 62)):
        raise ValueError("Rewired entries must cover indices 1..61 sequentially")

    new_strings = ["DefaultJapanese"] + [str(e["ko"]) for e in ordered]
    serialized = _serialize_rewired_strings(header, new_strings, tail)
    _, check_strings, check_tail = _parse_rewired_strings(serialized)
    if check_strings != new_strings or check_tail != b"\x00\x00\x00\x00":
        raise ValueError("Rewired LanguageData serialized buffer verification failed")
    obj.set_raw_data(serialized)

    return {
        "path_id": path_id,
        "m_Name": "DefaultJapanese",
        "entries_updated": len(ordered),
        "bytes_before": len(raw),
        "bytes_after": len(serialized),
        "_expected_strings": new_strings,
    }


def inject_textasset(
    source_assets: Path,
    localization_csv: Path,
    out_path: Path,
    *,
    expected_path_id: int | None = None,
    rewired_ko: Path | None = None,
) -> dict[str, Any]:
    import UnityPy

    if source_assets.resolve() == out_path.resolve():
        raise ValueError("source and output paths must differ")
    payload = localization_csv.read_bytes()
    text = payload.decode("utf-8")

    env = UnityPy.load(str(source_assets))
    obj = _find_by_name(env, "TextAsset", "Localization", expected_path_id=expected_path_id)
    data = obj.read()
    data.m_Script = text
    data.save()

    rewired_res: dict[str, Any] | None = None
    expected_rewired_strings: list[str] | None = None
    if rewired_ko is not None:
        rewired_res = inject_rewired_language(env, rewired_ko)
        expected_rewired_strings = rewired_res.pop("_expected_strings")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(env.file.save())

    if expected_rewired_strings is not None:
        verify_env = UnityPy.load(str(out_path))
        v_obj = [o for o in verify_env.objects if o.path_id == REWIRED_LANGUAGE_PATH_ID and o.type.name == "MonoBehaviour"]
        if len(v_obj) != 1:
            raise ValueError(f"Rewired LanguageData reload missing path_id={REWIRED_LANGUAGE_PATH_ID}")
        _, reloaded_strings, reloaded_tail = _parse_rewired_strings(bytes(v_obj[0].get_raw_data()))
        if reloaded_strings != expected_rewired_strings or reloaded_tail != b"\x00\x00\x00\x00":
            raise ValueError("Rewired LanguageData reload verification failed after save")

    result: dict[str, Any] = {
        "path_id": obj.path_id,
        "bytes": out_path.stat().st_size,
        "sha256": sha256_file(out_path),
    }
    if rewired_res is not None:
        result["rewired"] = rewired_res
    return result


def patch_level1_language_label(source_level1: Path, out_level1: Path) -> dict[str, Any]:
    import UnityPy

    if source_level1.resolve() == out_level1.resolve():
        raise ValueError("source and output paths must differ")

    env = UnityPy.load(str(source_level1))
    objs = {o.path_id: o for o in env.objects}
    label_obj = objs.get(LEVEL1_JP_LABEL_PATH_ID)
    if label_obj is None or label_obj.type.name != "MonoBehaviour":
        raise ValueError(f"missing level1 TextMeshPro label object path_id={LEVEL1_JP_LABEL_PATH_ID}")

    old_needle = struct.pack("<i", 9) + "日本語".encode("utf-8")
    new_needle = struct.pack("<i", 9) + "한국어".encode("utf-8")
    raw = bytes(label_obj.get_raw_data())
    if raw.count(old_needle) != 1:
        raise ValueError(f"expected exactly 1 '日本語' length-prefixed UTF-8 string in pid={LEVEL1_JP_LABEL_PATH_ID}, got {raw.count(old_needle)}")
    patched = raw.replace(old_needle, new_needle, 1)
    if len(patched) != len(raw):
        raise ValueError("level1 label byte length changed unexpectedly")
    label_obj.set_raw_data(patched)

    event_obj = objs.get(LEVEL1_JP_EVENT_PATH_ID)
    if event_obj is None or event_obj.type.name != "MonoBehaviour":
        raise ValueError(f"missing level1 FBPressed event object path_id={LEVEL1_JP_EVENT_PATH_ID}")
    event_raw = bytes(event_obj.get_raw_data())
    if b"Japanese" not in event_raw or b"SelectLanguage" not in event_raw:
        raise ValueError(f"unexpected FBPressed payload in pid={LEVEL1_JP_EVENT_PATH_ID}")

    out_level1.parent.mkdir(parents=True, exist_ok=True)
    out_level1.write_bytes(env.file.save())

    # Reload verification
    verify_env = UnityPy.load(str(out_level1))
    verify_objs = {o.path_id: o for o in verify_env.objects}
    verify_raw = bytes(verify_objs[LEVEL1_JP_LABEL_PATH_ID].get_raw_data())
    if verify_raw.count(new_needle) != 1 or old_needle in verify_raw:
        raise ValueError("level1 reload verification failed for '한국어' label")
    verify_event = bytes(verify_objs[LEVEL1_JP_EVENT_PATH_ID].get_raw_data())
    if b"Japanese" not in verify_event:
        raise ValueError("level1 reload verification failed: FBPressed lost 'Japanese' argument")

    return {
        "label_path_id": LEVEL1_JP_LABEL_PATH_ID,
        "event_path_id": LEVEL1_JP_EVENT_PATH_ID,
        "label_before": "日本語",
        "label_after": "한국어",
        "event_key_preserved": "Japanese",
        "bytes": out_level1.stat().st_size,
        "sha256": sha256_file(out_level1),
    }


def _ensure_patcher_exe() -> Path:
    if PATCHER_EXE.is_file():
        return PATCHER_EXE
    if not PATCHER_CSPROJ.is_file():
        raise FileNotFoundError(f"missing PatchAssemblyCSharp project: {PATCHER_CSPROJ}")
    proc = subprocess.run(
        ["dotnet", "build", str(PATCHER_CSPROJ), "-c", "Release"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0 or not PATCHER_EXE.is_file():
        raise RuntimeError(f"dotnet build PatchAssemblyCSharp failed ({proc.returncode}):\n{proc.stdout}")
    return PATCHER_EXE


def patch_assembly_csharp(
    source_dll: Path,
    out_dll: Path,
    *,
    expected_sha256: str | None = None,
) -> dict[str, Any]:
    if source_dll.resolve() == out_dll.resolve():
        raise ValueError("source and output paths must differ")
    exe = _ensure_patcher_exe()
    managed_dir = source_dll.resolve().parent
    cmd = [
        str(exe),
        "--input",
        str(source_dll),
        "--output",
        str(out_dll),
        "--managed-dir",
        str(managed_dir),
    ]
    if expected_sha256:
        cmd.extend(["--expected-sha256", expected_sha256])
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"PatchAssemblyCSharp failed ({proc.returncode}):\n{proc.stderr}\n{proc.stdout}")
    patch_res = json.loads(proc.stdout)

    # Independent --verify-only pass
    verify_cmd = [
        str(exe),
        "--input",
        str(out_dll),
        "--managed-dir",
        str(managed_dir),
        "--verify-only",
    ]
    vproc = subprocess.run(
        verify_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if vproc.returncode != 0:
        raise RuntimeError(f"PatchAssemblyCSharp --verify-only failed ({vproc.returncode}):\n{vproc.stderr}\n{vproc.stdout}")
    verify_res = json.loads(vproc.stdout)
    if not verify_res.get("verified"):
        raise RuntimeError("PatchAssemblyCSharp --verify-only returned verified=false")
    return {
        "input_sha256": patch_res["input_sha256"],
        "output_sha256": patch_res["output_sha256"],
        "patches_applied": patch_res["patches_applied"],
        "verified": True,
        "methods_checked": verify_res["verification"]["pe_reader"]["methods_checked"],
    }


def prepare_charset(
    source_font: Path,
    translations_path: Path,
    source_csv: Path,
    out_dir: Path,
    *,
    profile: str = "exact",
    retained_strings: Path | None = None,
) -> dict[str, Any]:
    tr_doc = json.loads(translations_path.read_text(encoding="utf-8"))
    targets: set[int] = set()
    for row in tr_doc["translations"]:
        tgt = row.get("target")
        if tgt:
            for ch in tgt:
                if ord(ch) >= 0x20:
                    targets.add(ord(ch))

    standard_used: set[int] = set()
    with source_csv.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            for ch in row.get("Standard", ""):
                if ord(ch) >= 0x20:
                    standard_used.add(ord(ch))

    retained: set[int] = set()
    if retained_strings is not None and retained_strings.is_file():
        retained = {ord(c) for c in retained_strings.read_text(encoding="utf-8") if ord(c) >= 0x20}

    supported = ttf_cmap(source_font.read_bytes())
    if profile == "exact":
        requested = PRINTABLE_ASCII | targets | retained
    elif profile == "full":
        non_hangul_std = {c for c in standard_used if not (0xAC00 <= c <= 0xD7A3)}
        requested = PRINTABLE_ASCII | ks_x_1001_hangul() | non_hangul_std | targets | retained
    else:
        raise ValueError(f"unsupported profile: {profile}")

    missing = sorted(requested - supported)
    final_chars = sorted(requested & supported)
    out_dir.mkdir(parents=True, exist_ok=True)
    hex_path = out_dir / "charset.hex.txt"
    hex_path.write_text(
        "\n".join(f"{cp:04X}" for cp in final_chars) + "\n",
        encoding="ascii",
        newline="\n",
    )
    manifest = {
        "profile": profile,
        "requested_count": len(requested),
        "included_count": len(final_chars),
        "missing_from_font": [f"U+{cp:04X}" for cp in missing],
        "charset_hex_path": str(hex_path),
    }
    (out_dir / "charset-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def inject_tmp_font(
    source_assets: Path,
    source_ress: Path,
    generated_bundle: Path,
    out_assets: Path,
    out_ress: Path,
    *,
    expected_resources_sha256: str | None = None,
    expected_ress_sha256: str | None = None,
    font_path_id: int | None = None,
    atlas_path_id: int | None = None,
) -> dict[str, Any]:
    import UnityPy
    from UnityPy.helpers import TypeTreeHelper
    from UnityPy.streams import EndianBinaryReader, EndianBinaryWriter

    if source_assets.resolve() == out_assets.resolve() or source_ress.resolve() == out_ress.resolve():
        raise ValueError("source and output paths must differ")
    if expected_resources_sha256 and sha256_file(source_assets) != expected_resources_sha256:
        raise ValueError("source resources.assets sha256 mismatch")
    if expected_ress_sha256 and sha256_file(source_ress) != expected_ress_sha256:
        raise ValueError("source resources.assets.resS sha256 mismatch")

    gen_env = UnityPy.load(str(generated_bundle))
    gen_font_obj = _find_by_name(gen_env, "MonoBehaviour", "NotoSans-JP")
    gen_atlas_obj = _find_by_name(gen_env, "Texture2D", "NotoSans-JP Atlas")
    gen_font = gen_font_obj.read_typetree()
    gen_atlas = gen_atlas_obj.read()
    atlas_bytes = bytes(gen_atlas.image_data)
    if (
        gen_atlas.m_Width != 4096
        or gen_atlas.m_Height != 4096
        or gen_atlas.m_TextureFormat != 1
        or len(atlas_bytes) != EXPECTED_ATLAS_BYTES
    ):
        raise ValueError("generated atlas is not 4096x4096 Alpha8")

    src_env = UnityPy.load(str(source_assets))
    src_font_obj = _find_by_name(src_env, "MonoBehaviour", "NotoSans-JP", expected_path_id=font_path_id)
    src_atlas_obj = _find_by_name(src_env, "Texture2D", "NotoSans-JP Atlas", expected_path_id=atlas_path_id)

    root_node = gen_font_obj.serialized_type.node
    src_font = TypeTreeHelper.read_typetree(
        root_node,
        EndianBinaryReader(src_font_obj.get_raw_data(), endian="<"),
        as_dict=True,
        byte_size=len(src_font_obj.get_raw_data()),
        check_read=True,
        assetsfile=src_env.file,
    )
    if src_font.get("m_Name") != "NotoSans-JP":
        raise ValueError(f"unexpected source font m_Name: {src_font.get('m_Name')!r}")

    merged_font = gen_font
    for field in PRESERVE_FROM_GAME:
        if field in src_font:
            merged_font[field] = src_font[field]
    merged_font["m_AtlasPopulationMode"] = 0
    merged_font["m_AtlasTextureIndex"] = 0
    merged_font["m_IsMultiAtlasTexturesEnabled"] = 0
    merged_font["m_ClearDynamicDataOnBuild"] = 0

    writer = EndianBinaryWriter(endian="<")
    TypeTreeHelper.write_typetree(merged_font, root_node, writer, assetsfile=src_env.file)
    src_font_obj.set_raw_data(writer.bytes)

    src_atlas = src_atlas_obj.read()
    stream_offset = int(src_atlas.m_StreamData.offset)
    stream_size = int(src_atlas.m_StreamData.size)
    if stream_size != EXPECTED_ATLAS_BYTES:
        raise ValueError(f"unexpected source atlas stream size: {stream_size}")

    out_assets.parent.mkdir(parents=True, exist_ok=True)
    out_assets.write_bytes(src_env.file.save())

    out_ress.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source_ress, out_ress)
    with out_ress.open("r+b") as fh:
        fh.seek(stream_offset)
        fh.write(atlas_bytes)

    return {
        "font_path_id": src_font_obj.path_id,
        "atlas_path_id": src_atlas_obj.path_id,
        "generated_characters": len(merged_font["m_CharacterTable"]),
        "atlas_offset": stream_offset,
        "atlas_size": stream_size,
        "resources_sha256": sha256_file(out_assets),
        "ress_sha256": sha256_file(out_ress),
    }


def _find_tmp_character_table(raw: bytes) -> tuple[int, int, set[int]]:
    candidates: list[tuple[int, int]] = []
    for off in range(0, len(raw) - 4, 4):
        val = struct.unpack_from("<I", raw, off)[0]
        if 100 <= val <= 20000:
            if off + 4 + val * 16 + 16 > len(raw):
                continue
            ok = True
            for k in range(min(5, val)):
                et, uc, _gi, sc = struct.unpack_from("<IIIf", raw, off + 4 + k * 16)
                if not (et == 1 and 0 < uc < 0x110000 and 0.9 <= sc <= 1.1):
                    ok = False
                    break
            if ok:
                candidates.append((off, val))
    if len(candidates) != 1:
        raise ValueError(f"expected one TMP m_CharacterTable, found {candidates}")
    off, count = candidates[0]
    chars: set[int] = set()
    for i in range(count):
        et, uc, _gi, _sc = struct.unpack_from("<IIIf", raw, off + 4 + i * 16)
        if et != 1:
            raise ValueError(f"unexpected TMP_Character elementType {et} at index {i}")
        chars.add(uc)
    return off, count, chars


def inject_prebuilt_tmp_font(
    source_assets: Path,
    source_ress: Path,
    prebuilt_assets: Path,
    prebuilt_ress: Path,
    out_assets: Path,
    out_ress: Path,
    *,
    required_charset_hex: Path | None = None,
) -> dict[str, Any]:
    import UnityPy

    if source_assets.resolve() == out_assets.resolve() or source_ress.resolve() == out_ress.resolve():
        raise ValueError("source and output paths must differ")

    pre_env = UnityPy.load(str(prebuilt_assets))
    pre_font_obj = _find_by_name(pre_env, "MonoBehaviour", "NotoSans-JP")
    pre_atlas_obj = _find_by_name(pre_env, "Texture2D", "NotoSans-JP Atlas")
    pre_font_raw = bytes(pre_font_obj.get_raw_data())
    pre_atlas = pre_atlas_obj.read()
    pre_offset = int(pre_atlas.m_StreamData.offset)
    pre_size = int(pre_atlas.m_StreamData.size)
    if (
        pre_atlas.m_Width != 4096
        or pre_atlas.m_Height != 4096
        or pre_atlas.m_TextureFormat != 1
        or pre_size != EXPECTED_ATLAS_BYTES
    ):
        raise ValueError("prebuilt atlas is not 4096x4096 Alpha8")
    with prebuilt_ress.open("rb") as fh:
        fh.seek(pre_offset)
        atlas_bytes = fh.read(pre_size)
    if len(atlas_bytes) != EXPECTED_ATLAS_BYTES:
        raise ValueError(f"short read from prebuilt resS: {len(atlas_bytes)}")

    char_off, char_count, covered_chars = _find_tmp_character_table(pre_font_raw)
    missing_count = 0
    if required_charset_hex is not None:
        required = {
            int(tok, 16)
            for line in required_charset_hex.read_text(encoding="ascii").splitlines()
            for tok in line.replace(",", " ").split()
            if tok.strip()
        }
        missing = sorted(required - covered_chars)
        missing_count = len(missing)
        if missing:
            preview = ", ".join(f"U+{cp:04X}" for cp in missing[:10])
            raise ValueError(f"prebuilt font is missing {missing_count} required characters: {preview}")

    atlas_vec_off = char_off + 4 + char_count * 16
    atlas_vec_len = struct.unpack_from("<I", pre_font_raw, atlas_vec_off)[0]
    if atlas_vec_len != 1:
        raise ValueError(f"expected m_AtlasTextures length 1, got {atlas_vec_len}")
    pre_atlas_pptr = struct.unpack_from("<iq", pre_font_raw, atlas_vec_off + 4)
    if pre_atlas_pptr != (0, pre_atlas_obj.path_id):
        raise ValueError(
            f"unexpected prebuilt m_AtlasTextures[0] PPtr {pre_atlas_pptr}, expected (0, {pre_atlas_obj.path_id})"
        )

    src_env = UnityPy.load(str(source_assets))
    src_font_obj = _find_by_name(src_env, "MonoBehaviour", "NotoSans-JP")
    src_atlas_obj = _find_by_name(src_env, "Texture2D", "NotoSans-JP Atlas")
    src_font_raw = bytes(src_font_obj.get_raw_data())
    src_script = struct.unpack_from("<iq", src_font_raw, 16)

    patched = bytearray(pre_font_raw)
    patched[16:28] = src_font_raw[16:28]
    struct.pack_into("<iq", patched, atlas_vec_off + 4, 0, src_atlas_obj.path_id)
    src_font_obj.set_raw_data(bytes(patched))

    src_atlas = src_atlas_obj.read()
    stream_offset = int(src_atlas.m_StreamData.offset)
    stream_size = int(src_atlas.m_StreamData.size)
    if stream_size != EXPECTED_ATLAS_BYTES:
        raise ValueError(f"unexpected source atlas stream size: {stream_size}")

    out_assets.parent.mkdir(parents=True, exist_ok=True)
    out_assets.write_bytes(src_env.file.save())

    out_ress.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source_ress, out_ress)
    with out_ress.open("r+b") as fh:
        fh.seek(stream_offset)
        fh.write(atlas_bytes)

    return {
        "mode": "prebuilt_transplant",
        "font_path_id": src_font_obj.path_id,
        "atlas_path_id": src_atlas_obj.path_id,
        "src_script": list(src_script),
        "generated_characters": char_count,
        "missing_required_chars": missing_count,
        "atlas_offset": stream_offset,
        "atlas_size": stream_size,
        "resources_sha256": sha256_file(out_assets),
        "ress_sha256": sha256_file(out_ress),
    }


def build_candidate(
    source_data: Path,
    source_csv: Path,
    catalog_path: Path,
    translations_path: Path,
    rows_path: Path,
    generated_bundle: Path | None,
    output_root: Path,
    *,
    prebuilt_font_assets: Path | None = None,
    prebuilt_font_ress: Path | None = None,
    required_charset_hex: Path | None = None,
    rewired_ko: Path | None = None,
    include_ui_patches: bool = True,
) -> dict[str, Any]:
    source_data = source_data.resolve()
    output_root = output_root.resolve()
    if source_data == output_root or source_data in output_root.parents or output_root in source_data.parents:
        raise ValueError("candidate output and source game data directories must not overlap")
    active_resources = RESOURCE_NAMES if include_ui_patches else RESOURCE_NAMES[:3]
    for name in active_resources:
        if not (source_data / name).is_file():
            raise ValueError(f"missing source resource: {source_data / name}")
    if generated_bundle is None and (prebuilt_font_assets is None or prebuilt_font_ress is None):
        raise ValueError("provide either generated_bundle or both prebuilt_font_assets and prebuilt_font_ress")

    output_root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{output_root.name}.", dir=output_root.parent) as tmp_name:
        stage_root = Path(tmp_name)
        cand_data = stage_root / "Aeterna Noctis_Data"
        cand_data.mkdir()
        localized_csv = stage_root / "Localization.csv"
        csv_res = translations_to_csv(source_csv, catalog_path, translations_path, rows_path, localized_csv)
        text_res = inject_textasset(
            source_data / "sharedassets1.assets",
            localized_csv,
            cand_data / "sharedassets1.assets",
            rewired_ko=rewired_ko,
        )
        if generated_bundle is not None:
            font_res = inject_tmp_font(
                source_data / "resources.assets",
                source_data / "resources.assets.resS",
                generated_bundle,
                cand_data / "resources.assets",
                cand_data / "resources.assets.resS",
            )
        else:
            assert prebuilt_font_assets is not None and prebuilt_font_ress is not None
            font_res = inject_prebuilt_tmp_font(
                source_data / "resources.assets",
                source_data / "resources.assets.resS",
                prebuilt_font_assets,
                prebuilt_font_ress,
                cand_data / "resources.assets",
                cand_data / "resources.assets.resS",
                required_charset_hex=required_charset_hex,
            )

        level1_res: dict[str, Any] | None = None
        dll_res: dict[str, Any] | None = None
        if include_ui_patches:
            level1_res = patch_level1_language_label(source_data / "level1", cand_data / "level1")
            dll_res = patch_assembly_csharp(
                source_data / "Managed" / "Assembly-CSharp.dll",
                cand_data / "Managed" / "Assembly-CSharp.dll",
            )

        # Re-read Localization.csv directly from the rebuilt sharedassets1.assets
        reread_csv = stage_root / "Localization.reread.csv"
        extract_localization_csv(cand_data, reread_csv)
        final_reread_path = stage_root / "final-reread.json"
        reread_res = reread_localized_csv(reread_csv, catalog_path, rows_path, final_reread_path)

        manifest = {
            "source_data": str(source_data),
            "source_hashes": {n: sha256_file(source_data / n) for n in active_resources},
            "candidate_hashes": {n: sha256_file(cand_data / n) for n in active_resources},
            "csv": csv_res,
            "text": text_res,
            "font": font_res,
            **({"level1": level1_res} if level1_res is not None else {}),
            **({"assembly_csharp": dll_res} if dll_res is not None else {}),
            "final_reread": reread_res,
        }
        (stage_root / "MANIFEST.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        if output_root.exists():
            shutil.rmtree(output_root)
        stage_root.replace(output_root)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Aeterna Noctis Unity asset injection & candidate builder")
    sub = parser.add_subparsers(dest="command", required=True)

    pc = sub.add_parser("prepare-charset", help="Generate TMP charset.hex.txt from KLF translations.json")
    pc.add_argument("--source-font", required=True, type=Path)
    pc.add_argument("--translations", required=True, type=Path)
    pc.add_argument("--source-csv", required=True, type=Path)
    pc.add_argument("--out-dir", required=True, type=Path)
    pc.add_argument("--profile", default="exact", choices=["exact", "full"])
    pc.add_argument("--retained-strings", type=Path, default=None)

    bc = sub.add_parser("build-candidate", help="Build 5-file Unity candidate + final-reread.json")
    bc.add_argument("--source-data", required=True, type=Path)
    bc.add_argument("--source-csv", required=True, type=Path)
    bc.add_argument("--catalog", required=True, type=Path)
    bc.add_argument("--translations", required=True, type=Path)
    bc.add_argument("--rows", required=True, type=Path)
    bc.add_argument("--generated-bundle", type=Path, default=None)
    bc.add_argument("--prebuilt-font-assets", type=Path, default=None)
    bc.add_argument("--prebuilt-font-ress", type=Path, default=None)
    bc.add_argument("--charset-hex", type=Path, default=None)
    bc.add_argument("--rewired-ko", type=Path, default=None)
    bc.add_argument("--skip-ui-patches", action="store_true")
    bc.add_argument("--output-root", required=True, type=Path)

    args = parser.parse_args(argv)
    if args.command == "prepare-charset":
        res = prepare_charset(
            args.source_font, args.translations, args.source_csv, args.out_dir,
            profile=args.profile, retained_strings=args.retained_strings,
        )
    else:
        res = build_candidate(
            args.source_data, args.source_csv, args.catalog, args.translations,
            args.rows, args.generated_bundle, args.output_root,
            prebuilt_font_assets=args.prebuilt_font_assets,
            prebuilt_font_ress=args.prebuilt_font_ress,
            required_charset_hex=args.charset_hex,
            rewired_ko=args.rewired_ko,
            include_ui_patches=not args.skip_ui_patches,
        )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
