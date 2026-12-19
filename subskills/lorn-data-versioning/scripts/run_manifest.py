#!/usr/bin/env python3
"""Lorn Data Versioning: link a run's snapshot to its outputs, and verify both.

A run manifest answers two questions in one portable JSON file:
  1. Which inputs (snapshot_id) was this run folder produced from?
  2. Which output bytes were in the folder when the record was written?

Usage:
    python run_manifest.py RUN_DIR [--snapshot FILE] [--out FILE] [--refresh] [--json]
    python run_manifest.py --verify MANIFEST [--root DIR] [--json]

Outputs are every regular file in RUN_DIR except sources/**, snapshots/**,
.lorn/** and __pycache__/**, the snapshot file, the manifest itself and *.tmp.
Paths are relative and forward-slash; no timestamps or absolute paths are stored.

Exit codes: 0 ok / verified; 1 --verify found drift (output or snapshot link);
2 bad usage, unreadable or invalid input; 3 refused to overwrite an existing
manifest with different content without --refresh.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import snapshot_inputs
from snapshot_inputs import HEX64, ID_RE, SnapshotError, check_relative_path, digest_file, is_link

SCHEMA = "lorn.run-manifest/1"
MANIFEST_NAME = "run.manifest.json"
SNAPSHOT_NAME = "snapshot.json"
SNAPSHOT_DIR = "snapshots"
EXCLUDED_TOP = {"sources", SNAPSHOT_DIR}
EXCLUDED_PARTS = {".lorn", "__pycache__"}
OUTPUT_KEYS = {"path", "sha256", "size_bytes"}
MANIFEST_KEYS = {"schema", "snapshot_id", "snapshot_file", "snapshot_file_sha256",
                 "output_count", "total_bytes", "outputs"}


class ManifestError(Exception):
    """Unreadable, invalid or refused manifest operation."""


class ManifestConflict(ManifestError):
    """Existing manifest differs and --refresh was not given."""


def _check_snapshot_location(rel: str, error_cls: type[Exception]) -> str:
    if rel != SNAPSHOT_NAME and not rel.startswith(SNAPSHOT_DIR + "/"):
        raise error_cls(f"store the snapshot at {SNAPSHOT_NAME} or under {SNAPSHOT_DIR}/; got {rel!r}")
    return rel


def discover_outputs(run_dir: Path | str, excluded: set[str] | tuple[str, ...] = (), *,
                     on_link: str = "raise") -> list[str]:
    """Return sorted relative paths of run outputs. Symlinks are refused or included as entries."""
    run_dir = Path(run_dir)
    excluded = set(excluded) | {MANIFEST_NAME, SNAPSHOT_NAME}
    found: list[str] = []

    def walk(directory: Path, parts: list[str]) -> None:
        try:
            with os.scandir(directory) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError as exc:
            raise ManifestError(f"cannot read run folder {directory}: {exc}")
        for entry in entries:
            name = entry.name
            child_parts = parts + [name]
            rel = "/".join(child_parts)
            if not parts and (name in EXCLUDED_TOP or name in EXCLUDED_PARTS):
                continue
            if any(part in EXCLUDED_PARTS for part in child_parts):
                continue
            if rel in excluded:
                continue
            if rel.endswith(".tmp"):
                continue
            child = Path(entry.path)
            if is_link(child):
                if on_link == "include":
                    found.append(rel)
                    continue
                raise ManifestError(f"refusing symlink in run outputs: {rel}")
            if entry.is_dir(follow_symlinks=False):
                walk(child, child_parts)
            elif entry.is_file(follow_symlinks=False):
                found.append(rel)
            elif on_link == "include":
                found.append(rel)
            else:
                raise ManifestError(f"unsupported filesystem entry in run folder: {rel}")
    walk(run_dir, [])
    return sorted(found)


def canonical_manifest_bytes(manifest: dict) -> bytes:
    """The single canonical byte form of a manifest (LF newlines, UTF-8)."""
    return (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def validate_manifest_doc(doc: object) -> dict:
    """Validate a manifest document; return it unchanged when valid."""
    if not isinstance(doc, dict):
        raise ManifestError("manifest must be a JSON object")
    if set(doc.keys()) != MANIFEST_KEYS:
        raise ManifestError(f"manifest keys must be exactly {sorted(MANIFEST_KEYS)}")
    if doc["schema"] != SCHEMA:
        raise ManifestError(f"manifest schema must be {SCHEMA!r}")
    if not isinstance(doc["snapshot_id"], str) or not ID_RE.match(doc["snapshot_id"]):
        raise ManifestError("manifest snapshot_id must look like sha256:<64 lowercase hex>")
    if not isinstance(doc["snapshot_file"], str):
        raise ManifestError("manifest snapshot_file must be a relative path")
    try:
        _check_snapshot_location(check_relative_path(doc["snapshot_file"], "snapshot_file"), ManifestError)
    except SnapshotError as exc:
        raise ManifestError(str(exc))
    if not isinstance(doc["snapshot_file_sha256"], str) or not HEX64.match(doc["snapshot_file_sha256"]):
        raise ManifestError("manifest snapshot_file_sha256 must be 64 lowercase hex characters")
    outputs = doc["outputs"]
    if not isinstance(outputs, list) or not outputs:
        raise ManifestError("manifest outputs must be a non-empty list")
    previous = None
    total = 0
    for i, entry in enumerate(outputs):
        if not isinstance(entry, dict) or set(entry.keys()) != OUTPUT_KEYS:
            raise ManifestError(f"outputs[{i}] must have exactly {sorted(OUTPUT_KEYS)}")
        try:
            path = check_relative_path(entry["path"], f"outputs[{i}].path")
        except SnapshotError as exc:
            raise ManifestError(str(exc))
        parts = path.split("/")
        if parts[0] in EXCLUDED_TOP or any(part in EXCLUDED_PARTS for part in parts):
            raise ManifestError(f"outputs[{i}].path points at a non-output location: {path!r}")
        if path in (MANIFEST_NAME, SNAPSHOT_NAME) or path.endswith(".tmp"):
            raise ManifestError(f"outputs[{i}].path points at a reserved file name: {path!r}")
        if previous is not None and path <= previous:
            raise ManifestError("manifest outputs must be strictly sorted by path with no duplicates")
        previous = path
        if not isinstance(entry["sha256"], str) or not HEX64.match(entry["sha256"]):
            raise ManifestError(f"outputs[{i}].sha256 must be 64 lowercase hex characters")
        size = entry["size_bytes"]
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ManifestError(f"outputs[{i}].size_bytes must be a non-negative integer")
        total += size
    if doc["output_count"] != len(outputs) or isinstance(doc["output_count"], bool):
        raise ManifestError("manifest output_count does not match outputs length")
    if doc["total_bytes"] != total or isinstance(doc["total_bytes"], bool):
        raise ManifestError("manifest total_bytes does not match the sum of output sizes")
    return doc


def write_manifest(run_dir: Path | str, snapshot_path: Path | str | None = None,
                   out_path: Path | str | None = None, *, refresh: bool = False) -> tuple[dict, str]:
    """Build and write run.manifest.json. Returns (manifest, 'written' | 'unchanged')."""
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        raise ManifestError(f"run folder not found: {run_dir}")
    snapshot_path = Path(snapshot_path) if snapshot_path is not None else run_dir / SNAPSHOT_NAME
    if is_link(snapshot_path) or not snapshot_path.is_file():
        raise ManifestError(f"snapshot file not found: {snapshot_path}")
    try:
        snap_rel = snapshot_path.resolve().relative_to(run_dir.resolve()).as_posix()
    except ValueError:
        raise ManifestError("the snapshot file must live inside the run folder so paths stay portable")
    try:
        _check_snapshot_location(check_relative_path(snap_rel, "snapshot_file"), ManifestError)
    except SnapshotError as exc:
        raise ManifestError(str(exc))
    try:
        snap_data = snapshot_path.read_bytes()
    except OSError as exc:
        raise ManifestError(f"cannot read snapshot {snapshot_path}: {exc}")
    try:
        snap_doc = json.loads(snap_data.decode("utf-8"))
        snapshot_id = snapshot_inputs.validate_snapshot_doc(snap_doc)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManifestError(f"snapshot is not valid JSON: {exc}")
    except SnapshotError as exc:
        raise ManifestError(f"snapshot is invalid: {exc}")

    out_path = Path(out_path) if out_path is not None else run_dir / MANIFEST_NAME
    out_abs = out_path.resolve()
    excluded = {snap_rel}
    try:
        excluded.add(out_abs.relative_to(run_dir.resolve()).as_posix())
    except ValueError:
        pass
    paths = discover_outputs(run_dir, excluded)
    if not paths:
        raise ManifestError("no output files found in run folder (outputs exclude sources/ and snapshots/)")
    outputs: list[dict] = []
    for rel in paths:
        try:
            hexd, size = digest_file(run_dir / rel)
        except OSError as exc:
            raise ManifestError(f"cannot read output {rel}: {exc}")
        outputs.append({"path": rel, "sha256": hexd, "size_bytes": size})

    manifest = {
        "schema": SCHEMA,
        "snapshot_id": snapshot_id,
        "snapshot_file": snap_rel,
        "snapshot_file_sha256": hashlib.sha256(snap_data).hexdigest(),
        "output_count": len(outputs),
        "total_bytes": sum(entry["size_bytes"] for entry in outputs),
        "outputs": outputs,
    }
    validate_manifest_doc(manifest)
    data = canonical_manifest_bytes(manifest)
    if out_abs.exists():
        if out_abs.is_dir():
            raise ManifestError(f"manifest path is a directory: {out_path}")
        if out_abs.read_bytes() == data:
            return manifest, "unchanged"
        if not refresh:
            raise ManifestConflict(
                f"{out_path} already exists with different content; run --verify to inspect the drift, "
                "then pass --refresh only if the new record is intended")
    out_abs.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_abs.with_name(out_abs.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, out_abs)
    return manifest, "written"


def verify_manifest(manifest_path: Path | str, root: Path | str | None = None) -> dict:
    """Re-check every output hash, scan for added outputs, and verify the snapshot link."""
    manifest_path = Path(manifest_path)
    try:
        raw = manifest_path.read_bytes()
    except OSError as exc:
        raise ManifestError(f"cannot read manifest {manifest_path}: {exc}")
    try:
        doc = validate_manifest_doc(json.loads(raw.decode("utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManifestError(f"manifest is not valid JSON: {exc}")
    base = Path(root) if root is not None else manifest_path.resolve().parent
    if not base.is_dir():
        raise ManifestError(f"run folder not found: {base}")
    base = base.resolve()

    differences: list[dict] = []
    expected = {entry["path"]: entry for entry in doc["outputs"]}
    for rel in sorted(expected):
        entry = expected[rel]
        path = base / rel
        if is_link(path) or not path.exists():
            differences.append({"kind": "missing", "path": rel,
                                "expected_sha256": entry["sha256"],
                                "expected_size_bytes": entry["size_bytes"]})
            continue
        if not path.is_file():
            differences.append({"kind": "changed", "path": rel,
                                "expected_sha256": entry["sha256"],
                                "expected_size_bytes": entry["size_bytes"],
                                "actual_sha256": None, "actual_size_bytes": None,
                                "note": "not a regular file"})
            continue
        try:
            actual_hex, actual_size = digest_file(path)
        except OSError as exc:
            raise ManifestError(f"cannot read output {rel}: {exc}")
        if actual_hex != entry["sha256"] or actual_size != entry["size_bytes"]:
            differences.append({"kind": "changed", "path": rel,
                                "expected_sha256": entry["sha256"],
                                "expected_size_bytes": entry["size_bytes"],
                                "actual_sha256": actual_hex,
                                "actual_size_bytes": actual_size})

    excluded = {doc["snapshot_file"]}
    try:
        excluded.add(manifest_path.resolve().relative_to(base).as_posix())
    except ValueError:
        pass
    try:
        present = discover_outputs(base, excluded, on_link="include")
    except ManifestError as exc:
        raise ManifestError(f"cannot scan run folder for added outputs: {exc}")
    for rel in present:
        if rel in expected:
            continue
        path = base / rel
        if is_link(path) or not path.is_file():
            differences.append({"kind": "added", "path": rel, "actual_sha256": None,
                                "actual_size_bytes": None, "note": "symlink or non-regular entry"})
            continue
        try:
            actual_hex, actual_size = digest_file(path)
        except OSError as exc:
            raise ManifestError(f"cannot read added output {rel}: {exc}")
        differences.append({"kind": "added", "path": rel, "actual_sha256": actual_hex,
                            "actual_size_bytes": actual_size})
    differences.sort(key=lambda d: (d["path"], d["kind"]))

    # Snapshot link: file bytes must match the manifest record, and the snapshot's
    # own files list must still hash to the recorded snapshot_id.
    link: dict = {"file": doc["snapshot_file"], "status": "ok",
                  "expected_sha256": doc["snapshot_file_sha256"]}
    snap_path = base / doc["snapshot_file"]
    if is_link(snap_path) or not snap_path.is_file():
        link["status"] = "missing"
    else:
        try:
            snap_bytes = snap_path.read_bytes()
        except OSError as exc:
            raise ManifestError(f"cannot read snapshot {doc['snapshot_file']}: {exc}")
        actual_hash = hashlib.sha256(snap_bytes).hexdigest()
        link["actual_sha256"] = actual_hash
        if actual_hash != doc["snapshot_file_sha256"]:
            link["status"] = "hash-mismatch"
        else:
            try:
                snap_doc = json.loads(snap_bytes.decode("utf-8"))
                computed = snapshot_inputs.validate_snapshot_structure(snap_doc)
            except (UnicodeDecodeError, json.JSONDecodeError):
                link["status"] = "invalid"
            except SnapshotError as exc:
                link["status"] = "invalid"
                link["detail"] = str(exc)
            else:
                stored = snap_doc.get("snapshot_id")
                if (not isinstance(stored, str) or not ID_RE.match(stored)
                        or stored != computed or computed != doc["snapshot_id"]):
                    link["status"] = "id-mismatch"
                    link["actual_snapshot_id"] = computed

    status = "ok" if not differences and link["status"] == "ok" else "drift"
    return {
        "status": status,
        "snapshot_id": doc["snapshot_id"],
        "checked": len(expected),
        "differences": differences,
        "snapshot_link": link,
    }


def format_verify(result: dict) -> str:
    """Human-readable verification report; deterministic line order."""
    if result["status"] == "ok":
        return (f"OK: {result['checked']} outputs verified, snapshot link ok "
                f"({result['snapshot_id']})\n")
    counts = {kind: sum(1 for d in result["differences"] if d["kind"] == kind)
              for kind in ("changed", "missing", "added")}
    parts = [f"{counts[kind]} {kind}" for kind in ("changed", "missing", "added") if counts[kind]]
    link = result["snapshot_link"]
    if link["status"] != "ok":
        parts.append(f"snapshot link {link['status']}")
    lines = [f"DRIFT: {', '.join(parts)}"]
    for d in result["differences"]:
        if d["kind"] == "changed":
            lines.append(
                f"  changed  {d['path']}  expected sha256:{d['expected_sha256']} "
                f"({d['expected_size_bytes']} bytes)  actual sha256:{d.get('actual_sha256')} "
                f"({d.get('actual_size_bytes')} bytes)")
        elif d["kind"] == "missing":
            lines.append(f"  missing  {d['path']}  expected sha256:{d['expected_sha256']} "
                         f"({d['expected_size_bytes']} bytes)")
        else:
            lines.append(f"  added    {d['path']}  actual sha256:{d.get('actual_sha256')} "
                         f"({d.get('actual_size_bytes')} bytes)")
    if link["status"] != "ok":
        lines.append(f"  snapshot {link['file']}: {link['status']} "
                     f"(expected sha256:{link['expected_sha256']}, actual sha256:{link.get('actual_sha256')})")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ CLI
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write or verify a run manifest linking a snapshot id to outputs.")
    ap.add_argument("run_dir", nargs="?", help="run folder (omit when using --verify)")
    ap.add_argument("--snapshot", default=None, help="snapshot file inside RUN_DIR (default: RUN_DIR/snapshot.json)")
    ap.add_argument("--out", default=None, help="manifest file to write (default: RUN_DIR/run.manifest.json)")
    ap.add_argument("--refresh", action="store_true", help="replace an existing manifest that differs")
    ap.add_argument("--verify", metavar="MANIFEST", default=None, help="verify outputs against a manifest")
    ap.add_argument("--root", default=None, help="run folder for --verify (default: manifest's folder)")
    ap.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = ap.parse_args(argv)

    if args.verify is not None:
        if args.run_dir is not None or args.refresh or args.snapshot is not None or args.out is not None:
            ap.error("--verify takes MANIFEST and optional --root/--json only")
        try:
            result = verify_manifest(args.verify, args.root)
        except (ManifestError, OSError) as exc:
            print(f"run_manifest: error: {exc}", file=sys.stderr)
            return 2
        if args.json:
            sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        else:
            sys.stdout.write(format_verify(result))
        return 0 if result["status"] == "ok" else 1

    if args.run_dir is None:
        ap.error("RUN_DIR is required unless --verify is used")
    if args.root is not None:
        ap.error("--root is only valid with --verify")
    try:
        manifest, status = write_manifest(args.run_dir, args.snapshot, args.out, refresh=args.refresh)
    except ManifestConflict as exc:
        print(f"run_manifest: refused: {exc}", file=sys.stderr)
        return 3
    except (ManifestError, OSError) as exc:
        print(f"run_manifest: error: {exc}", file=sys.stderr)
        return 2
    out_display = Path(args.out).as_posix() if args.out else (Path(args.run_dir) / MANIFEST_NAME).as_posix()
    if args.json:
        sys.stdout.write(canonical_manifest_bytes(manifest).decode("utf-8"))
    else:
        print(f"snapshot_id: {manifest['snapshot_id']}")
        print(f"outputs: {manifest['output_count']} ({manifest['total_bytes']} bytes)")
        print(f"{status}: {out_display}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
