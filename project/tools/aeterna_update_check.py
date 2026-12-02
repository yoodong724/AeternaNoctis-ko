#!/usr/bin/env python3
"""Compare a new Aeterna Noctis Localization.csv against the migrated KLF baseline."""
from __future__ import annotations

import argparse
import collections
import csv
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from aeterna_csv import (  # noqa: E402
    EXPECTED_HEADER,
    escape_pointer_token,
    extract_localization_csv,
    is_excluded_key,
    sha256_str,
    unit_id_for,
)


def check_update(
    new_csv: Path,
    baseline_catalog: Path,
    baseline_translations: Path,
    baseline_rows: Path,
    *,
    out_report: Path | None = None,
    out_carryover: Path | None = None,
    new_catalog_source_revision: str | None = None,
) -> dict[str, Any]:
    catalog = json.loads(baseline_catalog.read_text(encoding="utf-8"))
    translations = json.loads(baseline_translations.read_text(encoding="utf-8"))
    rows_doc = json.loads(baseline_rows.read_text(encoding="utf-8"))

    old_source_by_uid = {u["id"]: u["source"] for u in catalog["units"]}
    old_target_by_uid = {t["id"]: t["target"] for t in translations["translations"]}
    old_by_seg: dict[str, dict[str, Any]] = {r["segment_id"]: r for r in rows_doc["rows"]}

    with new_csv.open(encoding="utf-8-sig", newline="") as fh:
        csv_rows = list(csv.reader(fh))
    if not csv_rows or csv_rows[0] != EXPECTED_HEADER:
        raise ValueError(f"unexpected CSV header: {csv_rows[0] if csv_rows else None}")
    body = [r for r in csv_rows[1:] if r]

    dup_total = collections.Counter(r[0] for r in body)
    dup_seen: collections.Counter[str] = collections.Counter()
    seen_new_segs: set[str] = set()

    unchanged_reusable: list[dict[str, Any]] = []
    modified_source: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    carryover_entries: list[dict[str, Any]] = []

    for order, row in enumerate(body):
        if len(row) != len(EXPECTED_HEADER):
            raise ValueError(f"CSV row {order} has {len(row)} columns")
        key = row[0]
        src_text = row[2]
        if dup_total[key] > 1:
            dup_seen[key] += 1
            seg_id = f"{key}#{dup_seen[key]}"
        else:
            seg_id = key
        seen_new_segs.add(seg_id)
        ptr = "/" + escape_pointer_token(seg_id)
        uid = unit_id_for("localization.json", ptr)
        src_sha = sha256_str(src_text)

        is_excl, reason = is_excluded_key(key)
        if is_excl:
            excluded.append({"source_order": order, "segment_id": seg_id, "reason": reason})
            continue

        old = old_by_seg.get(seg_id)
        if old is None or old["disposition"] != "translate":
            added.append({
                "source_order": order,
                "segment_id": seg_id,
                "source_key": key,
                "unit_id": uid,
                "source_hash": src_sha,
                "new_source": src_text,
            })
            carryover_entries.append({
                "id": uid,
                "source_hash": src_sha,
                "target": None,
                "notes": "NEW_UNIT",
            })
        elif old["source_hash"] == src_sha:
            old_target = old_target_by_uid.get(old["unit_id"])
            unchanged_reusable.append({"segment_id": seg_id, "unit_id": uid})
            carryover_entries.append({
                "id": uid,
                "source_hash": src_sha,
                "target": old_target,
            })
        else:
            modified_source.append({
                "source_order": order,
                "segment_id": seg_id,
                "source_key": key,
                "unit_id": uid,
                "old_source_hash": old["source_hash"],
                "new_source_hash": src_sha,
                "old_source": old_source_by_uid.get(old["unit_id"], ""),
                "new_source": src_text,
                "old_target": old_target_by_uid.get(old["unit_id"], ""),
            })
            carryover_entries.append({
                "id": uid,
                "source_hash": src_sha,
                "target": None,
                "notes": "MODIFIED_SOURCE_NEEDS_REVIEW",
            })

    removed = [
        {
            "segment_id": seg_id,
            "source_key": meta["source_key"],
            "unit_id": meta["unit_id"],
            "old_source": old_source_by_uid.get(meta["unit_id"], ""),
            "old_target": old_target_by_uid.get(meta["unit_id"], ""),
        }
        for seg_id, meta in old_by_seg.items()
        if meta["disposition"] == "translate" and seg_id not in seen_new_segs
    ]

    report = {
        "format": "aeterna-noctis/update-diff-v1",
        "ok": True,
        "baseline_source_revision": catalog["source_revision"],
        "summary": {
            "new_total_rows": len(body),
            "unchanged_reusable": len(unchanged_reusable),
            "modified_source": len(modified_source),
            "added": len(added),
            "removed": len(removed),
            "excluded": len(excluded),
            "needs_translation_total": len(modified_source) + len(added),
        },
        "modified_source": modified_source,
        "added": added,
        "removed": removed,
    }

    if out_report is not None:
        out_report.parent.mkdir(parents=True, exist_ok=True)
        out_report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    if out_carryover is not None:
        carryover_doc = {
            "format": "l10n-toolbox/translations-v1",
            "source_revision": new_catalog_source_revision or catalog["source_revision"],
            "canonical_revision": translations.get("canonical_revision"),
            "provenance": {
                "carried_over_from_source_revision": catalog["source_revision"],
                "unchanged_reusable": len(unchanged_reusable),
                "pending_translation": len(modified_source) + len(added),
            },
            "translations": carryover_entries,
        }
        out_carryover.parent.mkdir(parents=True, exist_ok=True)
        out_carryover.write_text(
            json.dumps(carryover_doc, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Diff a new Aeterna Noctis build against KLF baseline")
    src_group = parser.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--new-csv", type=Path, help="Extracted Localization.csv from the new game build")
    src_group.add_argument("--game-data", type=Path, help="New game's Aeterna Noctis_Data directory (read-only)")
    parser.add_argument("--baseline-catalog", default=Path("project/data/catalog.json"), type=Path)
    parser.add_argument("--baseline-translations", default=Path("project/data/translations.json"), type=Path)
    parser.add_argument("--baseline-rows", default=Path("project/data/source/localization-rows.json"), type=Path)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--out-carryover", type=Path, default=None)
    parser.add_argument("--new-source-revision", default=None)
    args = parser.parse_args(argv)

    if args.game_data is not None:
        with tempfile.TemporaryDirectory(prefix="aeterna-update-extract-") as tmp_name:
            tmp_csv = Path(tmp_name) / "Localization.csv"
            extract_localization_csv(args.game_data, tmp_csv)
            report = check_update(
                tmp_csv,
                args.baseline_catalog,
                args.baseline_translations,
                args.baseline_rows,
                out_report=args.report,
                out_carryover=args.out_carryover,
                new_catalog_source_revision=args.new_source_revision,
            )
    else:
        report = check_update(
            args.new_csv,
            args.baseline_catalog,
            args.baseline_translations,
            args.baseline_rows,
            out_report=args.report,
            out_carryover=args.out_carryover,
            new_catalog_source_revision=args.new_source_revision,
        )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
