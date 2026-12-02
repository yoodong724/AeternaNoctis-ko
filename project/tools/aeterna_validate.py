#!/usr/bin/env python3
"""Aeterna Noctis Fungus markup/token validator and TMP font coverage helpers."""
from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import struct
import sys
from pathlib import Path
from typing import Any

CATALOG_PATTERNS = {
    "markup_bold": r"\{/?b\}",
    "markup_color": r"\{color=#[0-9a-fA-F]{6}\}|\{/color\}",
    "variable_indexed": r"\{[0-9]\}",
    "variable_named": r"\{\$[A-Za-z]+\}",
    "placeholder_hash": r"#[0-9]+#",
    "escape_newline": r"\\n",
    "icon_sprite": r'<sprite name="[a-zA-Z0-9]+">',
}
ALL_TOKENS = re.compile("|".join(f"(?:{p})" for p in CATALOG_PATTERNS.values()))
SUSPECT = re.compile(r"\{[^{}]*\}|<[^<>]*>|\[[^\[\]]*\]|#\d+#|\\[a-zA-Z]|%[sdif]")
PROSE_ANGLE = re.compile(r"^<[^<>/=\"]*>$")

SPRITE_NAMES = {
    "UIThrone", "acept", "arrowtype", "basicattack", "bloodarrow", "changearrow2", "darkshield",
    "dash", "heal", "jump", "katana", "leftcross", "look", "move", "movedown",
    "secondattack", "select", "shotarrow", "shuriken", "sit", "specialmenu",
    "teleport", "upcross",
}

MARKER_KEYS = {
    "//DLC", "//BOSS RUSH", "//LUCIS LURE", "///*FIRST*///",
    "///*SECOND*///", "///*THIRD*///", "///*FOURTH*///", "///*DUPLICATES*///",
}


def token_multiset(text: str) -> collections.Counter[str]:
    return collections.Counter(ALL_TOKENS.findall(text))


def check_pairing(text: str) -> list[str]:
    errs: list[str] = []
    if text.count("{b}") != text.count("{/b}"):
        errs.append(f"unbalanced bold: {text.count('{b}')} open vs {text.count('{/b}')} close")
    color_opens = len(re.findall(r"\{color=#[0-9a-fA-F]{6}\}", text))
    color_closes = text.count("{/color}")
    if color_opens != color_closes:
        errs.append(f"unbalanced color: {color_opens} open vs {color_closes} close")
    return errs


def audit_source_csv(csv_path: Path) -> dict[str, Any]:
    with csv_path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    if not rows:
        raise ValueError("Empty CSV")
    header, body = rows[0], [r for r in rows[1:] if r]
    si = header.index("Standard")

    unexplained: collections.Counter[str] = collections.Counter()
    bad_sprites: collections.Counter[str] = collections.Counter()
    prose_angle: collections.Counter[str] = collections.Counter()
    pairing_errors: list[dict[str, Any]] = []
    zonemap_bad: list[dict[str, Any]] = []

    for row in body:
        key, txt = row[0], row[si]
        for match in SUSPECT.findall(txt):
            if ALL_TOKENS.fullmatch(match):
                if match.startswith("<sprite"):
                    m_name = re.search(r'name="([^"]+)"', match)
                    if m_name and m_name.group(1) not in SPRITE_NAMES:
                        bad_sprites[m_name.group(1)] += 1
                continue
            if match.startswith("<") and PROSE_ANGLE.match(match):
                prose_angle[match] += 1
                continue
            unexplained[match] += 1
        errs = check_pairing(txt)
        if errs:
            pairing_errors.append({"key": key, "errors": errs})
        if key.startswith("ZONEMAP.") and txt.count("#") != 1:
            zonemap_bad.append({"key": key, "hash_count": txt.count("#")})

    passed = not (unexplained or bad_sprites or pairing_errors or zonemap_bad)
    return {
        "format": "aeterna-noctis/source-audit-v1",
        "ok": passed,
        "passed": passed,
        "rows_scanned": len(body),
        "unknown_sprites": dict(bad_sprites),
        "prose_angle_distinct": len(prose_angle),
        "pairing_errors": pairing_errors,
        "zonemap_errors": zonemap_bad,
        "unexplained_tokens": dict(unexplained),
    }


def validate_klf_tokens(
    catalog_path: Path,
    translations_path: Path,
    rows_path: Path,
) -> dict[str, Any]:
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    translations = json.loads(translations_path.read_text(encoding="utf-8"))
    rows_doc = json.loads(rows_path.read_text(encoding="utf-8"))

    key_by_uid = {r["unit_id"]: r["source_key"] for r in rows_doc["rows"]}
    seg_by_uid = {r["unit_id"]: r["segment_id"] for r in rows_doc["rows"]}
    unit_by_uid = {u["id"]: u for u in catalog["units"]}

    errors: list[dict[str, Any]] = []
    checked = 0

    for item in translations["translations"]:
        uid = item["id"]
        target = item["target"]
        if target is None:
            continue
        unit = unit_by_uid[uid]
        src = unit["source"]
        key = key_by_uid.get(uid, "")
        seg_id = seg_by_uid.get(uid, uid)
        checked += 1

        if key in MARKER_KEYS and target != src:
            errors.append({"code": "MARKER_MODIFIED", "unit_id": uid, "segment_id": seg_id, "key": key})
        if token_multiset(src) != token_multiset(target):
            errors.append({
                "code": "TOKEN_MISMATCH",
                "unit_id": uid,
                "segment_id": seg_id,
                "key": key,
                "source_tokens": dict(token_multiset(src)),
                "target_tokens": dict(token_multiset(target)),
            })
        p_errs = check_pairing(target)
        if p_errs:
            errors.append({
                "code": "MARKUP_PAIRING",
                "unit_id": uid,
                "segment_id": seg_id,
                "key": key,
                "details": p_errs,
            })
        if key.startswith("ZONEMAP.") and target.count("#") != 1:
            errors.append({
                "code": "ZONEMAP_SEPARATOR",
                "unit_id": uid,
                "segment_id": seg_id,
                "key": key,
                "hash_count": target.count("#"),
            })

    passed = len(errors) == 0
    return {
        "format": "aeterna-noctis/token-validation-v1",
        "ok": passed,
        "passed": passed,
        "source_revision": catalog["source_revision"],
        "checked_units": checked,
        "error_count": len(errors),
        "errors": errors,
    }


def ttf_cmap(data: bytes) -> set[int]:
    """Parse TrueType/OpenType cmap table (format 4 and 12) and return supported Unicode codepoints."""
    num_tables = struct.unpack_from(">H", data, 4)[0]
    cmap_off = None
    for i in range(num_tables):
        rec = 12 + i * 16
        tag = data[rec : rec + 4]
        if tag == b"cmap":
            cmap_off = struct.unpack_from(">I", data, rec + 8)[0]
            break
    if cmap_off is None:
        raise ValueError("Font has no cmap table")
    sub_count = struct.unpack_from(">H", data, cmap_off + 2)[0]
    codepoints: set[int] = set()
    for i in range(sub_count):
        rec = cmap_off + 4 + i * 8
        pid, eid, sub_off = struct.unpack_from(">HHI", data, rec)
        if (pid, eid) not in ((3, 10), (3, 1), (0, 4), (0, 3)):
            continue
        pos = cmap_off + sub_off
        fmt = struct.unpack_from(">H", data, pos)[0]
        if fmt == 4:
            seg_count = struct.unpack_from(">H", data, pos + 6)[0] // 2
            end_codes = struct.unpack_from(f">{seg_count}H", data, pos + 14)
            start_codes = struct.unpack_from(f">{seg_count}H", data, pos + 16 + seg_count * 2)
            for s, e in zip(start_codes, end_codes):
                if s == 0xFFFF and e == 0xFFFF:
                    continue
                codepoints.update(range(s, e + 1))
        elif fmt == 12:
            n_groups = struct.unpack_from(">I", data, pos + 12)[0]
            for g in range(n_groups):
                s, e, _ = struct.unpack_from(">III", data, pos + 16 + g * 12)
                codepoints.update(range(s, e + 1))
    return codepoints


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Aeterna Noctis Fungus token validator")
    sub = parser.add_subparsers(dest="command", required=True)

    ct = sub.add_parser("check-tokens", help="Validate Fungus tokens on KLF catalog + translations")
    ct.add_argument("--catalog", required=True, type=Path)
    ct.add_argument("--translations", required=True, type=Path)
    ct.add_argument("--rows", required=True, type=Path)
    ct.add_argument("--report", type=Path, default=None)

    au = sub.add_parser("audit-source", help="Audit a Localization.csv for unknown token shapes")
    au.add_argument("--csv", required=True, type=Path)
    au.add_argument("--report", type=Path, default=None)

    args = parser.parse_args(argv)
    if args.command == "check-tokens":
        report = validate_klf_tokens(args.catalog, args.translations, args.rows)
    else:
        report = audit_source_csv(args.csv)

    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text, encoding="utf-8", newline="\n")
    print(text, end="")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
