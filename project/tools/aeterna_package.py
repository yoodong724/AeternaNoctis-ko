#!/usr/bin/env python3
"""Build a koreanpatch-windows-v2 KoreanPatch ZIP using KPDIF001 diffs for Aeterna Noctis."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TOOLS_DIR.parents[1]
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from kpdif001 import create_kpdif001_file  # noqa: E402

PATCHED_RESOURCES = (
    ("Aeterna Noctis_Data/sharedassets1.assets", "sharedassets1.assets.kpd"),
    ("Aeterna Noctis_Data/resources.assets", "resources.assets.kpd"),
    ("Aeterna Noctis_Data/resources.assets.resS", "resources.assets.resS.kpd"),
    ("Aeterna Noctis_Data/level1", "level1.kpd"),
    ("Aeterna Noctis_Data/Managed/Assembly-CSharp.dll", "Assembly-CSharp.dll.kpd"),
)


def build_aeterna_package(
    game_dir: Path,
    candidate_data: Path,
    readme_path: Path,
    out_zip: Path,
    report_path: Path,
    *,
    game_id: str,
    patch_id: str,
    date_str: str,
    verification_note: str = "Aeterna Noctis KLF KPDIF001 package",
    kit_root: Path = PROJECT_ROOT,
) -> dict[str, Any]:
    game_dir = game_dir.resolve()
    candidate_data = candidate_data.resolve()
    readme_path = readme_path.resolve()
    out_zip = out_zip.resolve()
    report_path = report_path.resolve()

    if not (game_dir / "Aeterna Noctis.exe").is_file():
        raise FileNotFoundError(f"missing Aeterna Noctis.exe in {game_dir}")

    with tempfile.TemporaryDirectory(prefix="aeterna-kpd-stage-") as tmp_name:
        stage = Path(tmp_name)
        payload_dir = stage / "payload"
        payload_dir.mkdir()

        operations: list[dict[str, Any]] = []
        diff_stats: list[dict[str, Any]] = []

        for rel_path, payload_name in PATCHED_RESOURCES:
            src_file = game_dir / Path(rel_path)
            cand_file = candidate_data / Path(rel_path).relative_to("Aeterna Noctis_Data")
            if not src_file.is_file():
                raise FileNotFoundError(f"missing source game file: {src_file}")
            if not cand_file.is_file():
                raise FileNotFoundError(f"missing candidate file: {cand_file}")
            diff_out = payload_dir / payload_name
            stats = create_kpdif001_file(src_file, cand_file, diff_out, verify=True)
            diff_stats.append({"path": rel_path, **stats})
            operations.append({
                "kind": "replace",
                "path": rel_path,
                "payload": payload_name,
                "delta_format": "KPDIF001",
                "result_size": stats["result_size"],
                "after_sha256": stats["after_sha256"],
            })

        spec = {
            "format": "koreanpatch-windows-v2/spec-v1",
            "game_id": game_id,
            "patch_id": patch_id,
            "requirements": ["Aeterna Noctis.exe"],
            "operations": operations,
            "runtime_preconditions": {
                "os": "Windows 10/11 (PowerShell 5.1)",
                "language_slot": "Japanese slot localized as 한국어 (level1 + Assembly-CSharp + Rewired)",
            },
            "verification_scope": {
                "note": verification_note,
            },
        }
        spec_path = stage / "patch-spec.json"
        spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

        builder = kit_root / "runtime" / "windows" / "build_package.py"
        builder_report = stage / "builder-report.json"
        proc = subprocess.run(
            [
                sys.executable,
                str(builder),
                "--spec",
                str(spec_path),
                "--game",
                str(game_dir),
                "--payload-dir",
                str(payload_dir),
                "--readme",
                str(readme_path),
                "--out",
                str(out_zip),
                "--report",
                str(builder_report),
                "--date",
                date_str,
            ],
            cwd=kit_root,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"build_package.py failed ({proc.returncode}):\n{proc.stdout}")

        pkg_report = json.loads(builder_report.read_text(encoding="utf-8"))
        combined = {
            "format": "aeterna-noctis/package-report-v1",
            "ok": True,
            "game_id": game_id,
            "patch_id": patch_id,
            "out_zip": str(out_zip),
            "diffs": diff_stats,
            "builder_report": pkg_report,
        }
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(combined, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return combined


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build Aeterna Noctis KoreanPatch ZIP with KPDIF001 diffs")
    parser.add_argument("--game-dir", required=True, type=Path)
    parser.add_argument("--candidate-data", required=True, type=Path)
    parser.add_argument("--readme", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--game-id", required=True)
    parser.add_argument("--patch-id", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--verification-note", default="Aeterna Noctis KLF KPDIF001 package")
    args = parser.parse_args(argv)

    res = build_aeterna_package(
        args.game_dir,
        args.candidate_data,
        args.readme,
        args.out,
        args.report,
        game_id=args.game_id,
        patch_id=args.patch_id,
        date_str=args.date,
        verification_note=args.verification_note,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
