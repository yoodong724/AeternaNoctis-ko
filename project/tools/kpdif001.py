#!/usr/bin/env python3
"""Pure-Python KPDIF001 COPY/ADD binary diff generator, applier, and verifier.

Binary specification (runtime/windows/README.ko.md):
  Header: b"KPDIF001" (8B) + op_count (uint64 LE) + result_size (uint64 LE)
  COPY  : b"\x00" + src_offset (uint64 LE) + length (uint64 LE)
  ADD   : b"\x01" + length (uint64 LE) + raw bytes
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from typing import Any

MAGIC = b"KPDIF001"
OP_COPY = 0
OP_ADD = 1


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _merge_ops(ops: list[tuple[int, int, bytes | int]]) -> list[tuple[int, int, bytes | int]]:
    """Merge adjacent COPY ops (contiguous offsets) and adjacent ADD ops."""
    merged: list[tuple[int, int, bytes | int]] = []
    for op in ops:
        kind = op[0]
        if kind == OP_COPY:
            _, src_off, length = op
            if length == 0:
                continue
            if (
                merged
                and merged[-1][0] == OP_COPY
                and merged[-1][1] + int(merged[-1][2]) == src_off
            ):
                merged[-1] = (OP_COPY, merged[-1][1], int(merged[-1][2]) + int(length))
            else:
                merged.append((OP_COPY, src_off, int(length)))
        else:
            _, _, payload = op
            assert isinstance(payload, (bytes, bytearray))
            if not payload:
                continue
            if merged and merged[-1][0] == OP_ADD:
                prev_payload = merged[-1][2]
                assert isinstance(prev_payload, bytes)
                merged[-1] = (OP_ADD, 0, prev_payload + bytes(payload))
            else:
                merged.append((OP_ADD, 0, bytes(payload)))
    return merged


def _build_ops(source: bytes, target: bytes, block_size: int | None = None) -> list[tuple[int, int, bytes | int]]:
    src_len = len(source)
    tgt_len = len(target)
    if tgt_len == 0:
        return []
    if source == target:
        return [(OP_COPY, 0, src_len)]
    if src_len == 0:
        return [(OP_ADD, 0, target)]

    if block_size is None:
        if src_len >= 16 * 1024 * 1024:
            block_size = 1024
        elif src_len >= 1024 * 1024:
            block_size = 256
        elif src_len >= 4096:
            block_size = 64
        else:
            block_size = 16

    if src_len < block_size or tgt_len < block_size:
        # Small-buffer fallback: check common prefix/suffix
        prefix = 0
        limit = min(src_len, tgt_len)
        while prefix < limit and source[prefix] == target[prefix]:
            prefix += 1
        suffix = 0
        while (
            suffix < (limit - prefix)
            and source[src_len - 1 - suffix] == target[tgt_len - 1 - suffix]
        ):
            suffix += 1
        ops: list[tuple[int, int, bytes | int]] = []
        if prefix:
            ops.append((OP_COPY, 0, prefix))
        mid_end = tgt_len - suffix
        if mid_end > prefix:
            ops.append((OP_ADD, 0, target[prefix:mid_end]))
        if suffix:
            ops.append((OP_COPY, src_len - suffix, suffix))
        return _merge_ops(ops)

    # Index non-overlapping blocks of source: hash -> list of up to 4 offsets
    src_mv = memoryview(source)
    tgt_mv = memoryview(target)
    index: dict[bytes, list[int]] = {}
    for off in range(0, src_len - block_size + 1, block_size):
        key = source[off : off + block_size]
        bucket = index.get(key)
        if bucket is None:
            index[key] = [off]
        elif len(bucket) < 4:
            bucket.append(off)

    ops = []
    pos = 0
    pending_start = 0

    while pos + block_size <= tgt_len:
        key = target[pos : pos + block_size]
        candidates = index.get(key)
        if not candidates:
            pos += 1
            continue

        # Pick best candidate by extending backward (up to pending_start) and forward
        best_src_start = -1
        best_tgt_start = -1
        best_len = 0

        for cand in candidates:
            # Backward extension
            max_back = min(cand, pos - pending_start)
            back = 0
            while back < max_back and src_mv[cand - 1 - back] == tgt_mv[pos - 1 - back]:
                back += 1
            s_start = cand - back
            t_start = pos - back

            # Forward extension in 4096B chunks then byte-by-byte
            s_cur = cand + block_size
            t_cur = pos + block_size
            while s_cur + 4096 <= src_len and t_cur + 4096 <= tgt_len and src_mv[s_cur : s_cur + 4096] == tgt_mv[t_cur : t_cur + 4096]:
                s_cur += 4096
                t_cur += 4096
            while s_cur < src_len and t_cur < tgt_len and src_mv[s_cur] == tgt_mv[t_cur]:
                s_cur += 1
                t_cur += 1

            match_len = t_cur - t_start
            if match_len > best_len:
                best_len = match_len
                best_src_start = s_start
                best_tgt_start = t_start

        if best_len >= block_size:
            if best_tgt_start > pending_start:
                ops.append((OP_ADD, 0, target[pending_start:best_tgt_start]))
            ops.append((OP_COPY, best_src_start, best_len))
            pos = best_tgt_start + best_len
            pending_start = pos
        else:
            pos += 1

    if pending_start < tgt_len:
        ops.append((OP_ADD, 0, target[pending_start:tgt_len]))

    return _merge_ops(ops)


def encode_kpdif001(source: bytes, target: bytes, block_size: int | None = None) -> tuple[bytes, dict[str, Any]]:
    ops = _build_ops(source, target, block_size=block_size)
    parts: list[bytes] = [MAGIC, struct.pack("<QQ", len(ops), len(target))]
    copy_bytes = 0
    add_bytes = 0
    for op in ops:
        if op[0] == OP_COPY:
            _, src_off, length = op
            assert isinstance(length, int) and length > 0
            parts.append(struct.pack("<BQQ", OP_COPY, src_off, length))
            copy_bytes += length
        else:
            _, _, payload = op
            assert isinstance(payload, bytes) and len(payload) > 0
            parts.append(struct.pack("<BQ", OP_ADD, len(payload)))
            parts.append(payload)
            add_bytes += len(payload)
    blob = b"".join(parts)
    stats = {
        "source_size": len(source),
        "result_size": len(target),
        "diff_size": len(blob),
        "op_count": len(ops),
        "copy_bytes": copy_bytes,
        "add_bytes": add_bytes,
        "add_ratio": round(add_bytes / len(target), 6) if target else 0.0,
        "source_sha256": sha256_bytes(source),
        "after_sha256": sha256_bytes(target),
        "diff_sha256": sha256_bytes(blob),
    }
    return blob, stats


def apply_kpdif001(source: bytes, diff: bytes) -> bytes:
    if len(diff) < 24 or diff[:8] != MAGIC:
        raise ValueError("Invalid KPDIF001 magic or truncated header")
    op_count, result_size = struct.unpack("<QQ", diff[8:24])
    offset = 24
    out = bytearray()
    src_len = len(source)

    for _ in range(op_count):
        if offset >= len(diff):
            raise ValueError("Truncated KPDIF001 operation stream")
        kind = diff[offset]
        offset += 1
        if kind == OP_COPY:
            if offset + 16 > len(diff):
                raise ValueError("Truncated COPY command")
            src_off, length = struct.unpack("<QQ", diff[offset : offset + 16])
            offset += 16
            if length == 0:
                raise ValueError("Zero-length COPY command is forbidden")
            if src_off + length > src_len:
                raise ValueError(f"COPY out of source bounds: {src_off}+{length} > {src_len}")
            out.extend(source[src_off : src_off + length])
        elif kind == OP_ADD:
            if offset + 8 > len(diff):
                raise ValueError("Truncated ADD command")
            (length,) = struct.unpack("<Q", diff[offset : offset + 8])
            offset += 8
            if length == 0:
                raise ValueError("Zero-length ADD command is forbidden")
            if offset + length > len(diff):
                raise ValueError("Truncated ADD payload")
            out.extend(diff[offset : offset + length])
            offset += length
        else:
            raise ValueError(f"Unknown KPDIF001 opcode: {kind}")

    if offset != len(diff):
        raise ValueError(f"Trailing bytes in KPDIF001 stream: {len(diff) - offset}")
    if len(out) != result_size:
        raise ValueError(f"Result size mismatch: expected {result_size}, got {len(out)}")
    return bytes(out)


def create_kpdif001_file(
    source_path: Path,
    target_path: Path,
    out_path: Path,
    *,
    block_size: int | None = None,
    verify: bool = True,
) -> dict[str, Any]:
    source = source_path.read_bytes()
    target = target_path.read_bytes()
    blob, stats = encode_kpdif001(source, target, block_size=block_size)
    if verify:
        rebuilt = apply_kpdif001(source, blob)
        if rebuilt != target:
            raise RuntimeError(f"KPDIF001 roundtrip mismatch for {target_path.name}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(blob)
    stats["verified_roundtrip"] = verify
    stats["out_path"] = str(out_path)
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="KPDIF001 COPY/ADD binary diff tool")
    sub = parser.add_subparsers(dest="command", required=True)

    enc = sub.add_parser("encode", help="Create a KPDIF001 diff from source and target files")
    enc.add_argument("--source", required=True, type=Path)
    enc.add_argument("--target", required=True, type=Path)
    enc.add_argument("--out", required=True, type=Path)
    enc.add_argument("--block-size", type=int, default=None)
    enc.add_argument("--report", type=Path, default=None)

    dec = sub.add_parser("apply", help="Apply a KPDIF001 diff to a source file")
    dec.add_argument("--source", required=True, type=Path)
    dec.add_argument("--diff", required=True, type=Path)
    dec.add_argument("--out", required=True, type=Path)

    args = parser.parse_args(argv)
    if args.command == "encode":
        stats = create_kpdif001_file(
            args.source, args.target, args.out, block_size=args.block_size, verify=True
        )
        text = json.dumps(stats, ensure_ascii=False, indent=2) + "\n"
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(text, encoding="utf-8", newline="\n")
        print(text, end="")
        return 0
    else:
        rebuilt = apply_kpdif001(args.source.read_bytes(), args.diff.read_bytes())
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(rebuilt)
        info = {"ok": True, "result_size": len(rebuilt), "after_sha256": sha256_bytes(rebuilt)}
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
