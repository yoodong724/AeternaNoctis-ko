#!/usr/bin/env python3
"""Fungus Localization.csv <-> KLF catalog/translations/final-reread adapter."""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

EXPECTED_HEADER = [
    "Key", "Description", "Standard", "English", "French", "German",
    "Russian", "Chinese", "Japanese", "Portuguese", "TraditionalChinese",
    "Italian",
]

CONTAINER = "sharedassets1.assets"
ASSET_NAME = "Localization"
MARKER_KEYS = {
    "//DLC", "//BOSS RUSH", "//LUCIS LURE", "///*FIRST*///",
    "///*SECOND*///", "///*THIRD*///", "///*FOURTH*///", "///*DUPLICATES*///",
}

SPEAKER_RULES = [
    (r"^TheKingOfDarkness|^KingOfDarkness|^heKingOfDarkness|^The King of the Darkness$", "SPK-0001"),
    (r"^TheChronicler", "SPK-0002"),
    (r"^TheGuardian", "SPK-0003"),
    (r"^TheCollector|^Collector-", "SPK-0004"),
    (r"^Oracle-", "SPK-0005"),
    (r"^MapSeller", "SPK-0006"),
    (r"^SwordMaster", "SPK-0007"),
    (r"^GoblingKing", "SPK-0008"),
    (r"^B9-", "SPK-0009"),
    (r"^Servant-", "SPK-0010"),
    (r"^Merchant-Shop$|^Asnur", "SPK-0011"),
    (r"^Blacksmith-|^Blacksmith$", "SPK-0012"),
    (r"^BlacksmithDaughter", "SPK-0013"),
    (r"^CursedBlacksmith", "SPK-0014"),
    (r"^Garibaldi|^Ultima-Garibaldi", "SPK-0015"),
    (r"^Wiseman", "SPK-0016"),
    (r"^TheQueenOfLight", "SPK-0017"),
    (r"^Chaos-", "SPK-0018"),
    (r"^Emperor-", "SPK-0019"),
    (r"^Computer-|^IA-Warning|^IA1-|^IA2-|^GiantRobot-|^Teleport", "SPK-0020"),
    (r"^Tomb-|^Inscription-", "SPK-0021"),
    (r"^DiaryNote-", "SPK-0022"),
    (r"^LightGeneral", "SPK-0023"),
    (r"^CelestialDragon", "SPK-0024"),
    (r"^Phoenix$", "SPK-0025"),
    (r"^OtherKing-", "SPK-0026"),
]


def sha256_str(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def escape_pointer_token(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def unit_id_for(file_name: str, pointer: str) -> str:
    return "u_" + hashlib.sha256((file_name + "\x00" + pointer).encode("utf-8")).hexdigest()[:24]


def detect_speaker(source_key: str) -> str:
    if not source_key.startswith("SAY."):
        return ""
    parts = source_key.split(".", 3)
    if len(parts) < 4:
        return ""
    tag = parts[3]
    for pattern, spk_id in SPEAKER_RULES:
        if re.search(pattern, tag):
            return spk_id
    return ""


def is_excluded_key(key: str) -> tuple[bool, str]:
    if key.startswith("CHARACTER."):
        return True, "Fungus character identifier (CHARACTER.*)"
    if key in MARKER_KEYS:
        return True, "Developer section marker row"
    return False, ""


def extract_localization_csv(
    game_data_dir: Path,
    out_path: Path,
    *,
    expected_path_id: int | None = None,
) -> dict[str, Any]:
    import UnityPy  # Lazy import so CSV-only operations work without UnityPy

    container = game_data_dir / CONTAINER
    if not container.is_file():
        raise FileNotFoundError(f"container not found: {container}")
    env = UnityPy.load(str(container))
    matches = []
    for obj in env.objects:
        if obj.type.name != "TextAsset":
            continue
        data = obj.read()
        name = getattr(data, "m_Name", None) or getattr(data, "name", "")
        if name == ASSET_NAME:
            matches.append((obj.path_id, name, data))
    if len(matches) != 1:
        raise ValueError(f"expected one TextAsset named {ASSET_NAME!r}, got {len(matches)}")
    path_id, name, data = matches[0]
    warning = None
    if expected_path_id is not None and path_id != expected_path_id:
        warning = f"path_id changed: expected {expected_path_id}, got {path_id}"
    script = data.m_Script
    payload = script.encode("utf-8", "surrogateescape") if isinstance(script, str) else bytes(script)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(payload)
    return {
        "container": str(container),
        "asset_name": name,
        "path_id": path_id,
        "bytes": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "out": str(out_path),
        **({"warning": warning} if warning else {}),
    }


def csv_to_klf_source(
    csv_path: Path,
    out_dir: Path,
    *,
    source_file_name: str = "localization.json",
    preserve_newline_count: bool = True,
) -> dict[str, Any]:
    with csv_path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    if not rows or rows[0] != EXPECTED_HEADER:
        raise ValueError(f"unexpected CSV header: {rows[0] if rows else None}")
    body = [r for r in rows[1:] if r]

    dup_total = collections.Counter(r[0] for r in body)
    dup_seen: collections.Counter[str] = collections.Counter()
    localization_obj: dict[str, str] = {}
    rows_meta: list[dict[str, Any]] = []
    exclude_prefixes: list[str] = []
    context_map: dict[str, dict[str, Any]] = {}
    inventory_items: list[dict[str, Any]] = []

    translate_count = 0
    excluded_count = 0
    for order, row in enumerate(body):
        if len(row) != len(EXPECTED_HEADER):
            raise ValueError(f"CSV row {order} has {len(row)} columns; expected {len(EXPECTED_HEADER)}")
        key = row[0]
        src_text = row[2]
        if dup_total[key] > 1:
            dup_seen[key] += 1
            seg_id = f"{key}#{dup_seen[key]}"
        else:
            seg_id = key
        ptr = "/" + escape_pointer_token(seg_id)
        uid = unit_id_for(source_file_name, ptr)
        src_sha = sha256_str(src_text)
        localization_obj[seg_id] = src_text

        excluded, reason = is_excluded_key(key)
        speaker_id = detect_speaker(key) or None
        if excluded:
            excluded_count += 1
            exclude_prefixes.append(ptr)
            disposition = "excluded"
            inventory_items.append({
                "id": uid,
                "disposition": "excluded",
                "reason": reason,
                "location": f"Localization.csv#{order}:{key}",
            })
        else:
            translate_count += 1
            disposition = "translate"
            context_map[f"{source_file_name}#{ptr}"] = {
                "scene_id": None,
                "speaker_id": speaker_id,
                "status": "confirmed" if speaker_id else "unknown",
                "note": f"key={key}",
                "blocking_questions": [],
                "max_chars": None,
            }
            inventory_items.append({
                "id": uid,
                "disposition": "translate",
                "location": f"Localization.csv#{order}:{key}",
            })

        rows_meta.append({
            "source_order": order,
            "segment_id": seg_id,
            "source_key": key,
            "pointer": ptr,
            "unit_id": uid,
            "disposition": disposition,
            "exclude_reason": reason,
            "speaker_id": speaker_id or "",
            "source_hash": src_sha,
            "legacy_source_hash": src_sha[:16],
        })

    src_dir = out_dir / "source"
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / source_file_name).write_text(
        json.dumps(localization_obj, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (src_dir / "localization-rows.json").write_text(
        json.dumps(
            {
                "format": "aeterna-noctis/csv-rows-v1",
                "total_rows": len(rows_meta),
                "translate_rows": translate_count,
                "excluded_rows": excluded_count,
                "rows": rows_meta,
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (out_dir / "extract-config.json").write_text(
        json.dumps(
            {
                "files": [source_file_name],
                "include_prefixes": [""],
                "exclude_prefixes": exclude_prefixes,
                "context": context_map,
                "constraints": {
                    "placeholders": "none",
                    "tag_policy": "none",
                    "preserve_newline_count": preserve_newline_count,
                    "max_chars": None,
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (out_dir / "inventory.json").write_text(
        json.dumps(
            {
                "format": "korean-localization-framework/inventory-v1",
                "media": "text-fungus-csv",
                "items": inventory_items,
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return {
        "total_rows": len(rows_meta),
        "translate_rows": translate_count,
        "excluded_rows": excluded_count,
        "out_dir": str(out_dir),
    }


def translations_to_csv(
    source_csv: Path,
    catalog_path: Path,
    translations_path: Path,
    rows_path: Path,
    out_csv: Path,
    *,
    final_reread_out: Path | None = None,
) -> dict[str, Any]:
    with source_csv.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    if not rows or rows[0] != EXPECTED_HEADER:
        raise ValueError(f"unexpected source CSV header: {rows[0] if rows else None}")
    body = rows[1:]

    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    translations = json.loads(translations_path.read_text(encoding="utf-8"))
    rows_doc = json.loads(rows_path.read_text(encoding="utf-8"))

    if translations["source_revision"] != catalog["source_revision"]:
        raise ValueError("translations.source_revision does not match catalog.source_revision")

    meta_rows = rows_doc["rows"]
    if len(meta_rows) != len(body):
        raise ValueError(f"row count mismatch: CSV={len(body)} rows_meta={len(meta_rows)}")

    target_by_uid = {t["id"]: t["target"] for t in translations["translations"]}
    by_order = {int(r["source_order"]): r for r in meta_rows}
    jp_idx = EXPECTED_HEADER.index("Japanese")

    changed = 0
    for order, csv_row in enumerate(body):
        if len(csv_row) != len(EXPECTED_HEADER):
            raise ValueError(f"CSV row {order} has {len(csv_row)} columns")
        meta = by_order[order]
        if meta["source_key"] != csv_row[0]:
            raise ValueError(f"source_key mismatch at {order}: {meta['source_key']!r} != {csv_row[0]!r}")
        if sha256_str(csv_row[2]) != meta["source_hash"]:
            raise ValueError(f"source_hash mismatch at {order}: {meta['segment_id']}")
        if meta["disposition"] == "translate":
            tgt = target_by_uid.get(meta["unit_id"])
            if tgt is not None and tgt != csv_row[jp_idx]:
                csv_row[jp_idx] = tgt
                changed += 1

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    if changed == 0:
        out_csv.write_bytes(source_csv.read_bytes())
    else:
        with out_csv.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, lineterminator="\r\n")
            writer.writerows(rows)

    result: dict[str, Any] = {
        "rows": len(body),
        "japanese_edits": changed,
        "out_csv": str(out_csv),
        "sha256": hashlib.sha256(out_csv.read_bytes()).hexdigest(),
    }
    if final_reread_out is not None:
        reread = reread_localized_csv(out_csv, catalog_path, rows_path, final_reread_out)
        result["final_reread"] = reread
    return result


def reread_localized_csv(
    localized_csv: Path,
    catalog_path: Path,
    rows_path: Path,
    out_path: Path,
) -> dict[str, Any]:
    with localized_csv.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    if not rows or rows[0] != EXPECTED_HEADER:
        raise ValueError(f"unexpected CSV header: {rows[0] if rows else None}")
    body = rows[1:]
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    rows_doc = json.loads(rows_path.read_text(encoding="utf-8"))
    meta_rows = rows_doc["rows"]
    if len(meta_rows) != len(body):
        raise ValueError(f"row count mismatch: CSV={len(body)} rows_meta={len(meta_rows)}")
    jp_idx = EXPECTED_HEADER.index("Japanese")

    entries = []
    for meta in meta_rows:
        if meta["disposition"] != "translate":
            continue
        order = int(meta["source_order"])
        entries.append({
            "id": meta["unit_id"],
            "text": body[order][jp_idx],
            "location": f"Localization.csv#{order}:{meta['source_key']}",
        })
    doc = {
        "format": "korean-localization-framework/final-reread-v1",
        "media": "text-fungus-csv",
        "resource": "Aeterna Noctis_Data/sharedassets1.assets:TextAsset/Localization",
        "source_revision": catalog["source_revision"],
        "entries": entries,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return {"entries": len(entries), "out": str(out_path)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Aeterna Noctis Fungus CSV <-> KLF adapter")
    sub = parser.add_subparsers(dest="command", required=True)

    ex = sub.add_parser("extract", help="Extract Localization.csv from sharedassets1.assets (read-only)")
    ex.add_argument("--game-data", required=True, type=Path)
    ex.add_argument("--out", required=True, type=Path)
    ex.add_argument("--expected-path-id", type=int, default=None)

    c2s = sub.add_parser("csv-to-source", help="Convert Localization.csv into KLF source JSON + extract-config + inventory")
    c2s.add_argument("--csv", required=True, type=Path)
    c2s.add_argument("--out-dir", required=True, type=Path)

    t2c = sub.add_parser("translations-to-csv", help="Apply KLF translations.json to Localization.csv Japanese column")
    t2c.add_argument("--source-csv", required=True, type=Path)
    t2c.add_argument("--catalog", required=True, type=Path)
    t2c.add_argument("--translations", required=True, type=Path)
    t2c.add_argument("--rows", required=True, type=Path)
    t2c.add_argument("--out", required=True, type=Path)
    t2c.add_argument("--final-reread-out", type=Path, default=None)

    rr = sub.add_parser("reread-csv", help="Re-read Japanese column from localized CSV into KLF final-reread-v1")
    rr.add_argument("--csv", required=True, type=Path)
    rr.add_argument("--catalog", required=True, type=Path)
    rr.add_argument("--rows", required=True, type=Path)
    rr.add_argument("--out", required=True, type=Path)

    args = parser.parse_args(argv)
    if args.command == "extract":
        res = extract_localization_csv(args.game_data, args.out, expected_path_id=args.expected_path_id)
    elif args.command == "csv-to-source":
        res = csv_to_klf_source(args.csv, args.out_dir)
    elif args.command == "translations-to-csv":
        res = translations_to_csv(
            args.source_csv, args.catalog, args.translations, args.rows, args.out,
            final_reread_out=args.final_reread_out,
        )
    else:
        res = reread_localized_csv(args.csv, args.catalog, args.rows, args.out)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
