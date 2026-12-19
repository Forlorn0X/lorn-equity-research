#!/usr/bin/env python3
"""Lorn Data Versioning: content-addressed snapshot of a run's input files.

A snapshot covers exactly two locations inside a run folder:

    RUN_DIR/analysis.json        the run's declared input record (assumptions, peers, sources)
    RUN_DIR/sources/**           originals and extracts kept untouched under sources/

Every regular file is hashed with SHA-256. The snapshot_id is the SHA-256 of the
sorted (path, hash) list in one canonical form, so the same input tree gives the
same id on any computer and any one-byte change gives a new id. Snapshots hold
no timestamps, absolute paths or machine details. Existing snapshot files are
never overwritten with different content.

Usage:
    python snapshot_inputs.py RUN_DIR [--out FILE] [--json]

Exit codes: 0 ok (written or unchanged); 3 refused (bad run layout, symlink,
snapshot collision or immutable existing snapshot); 2 unreadable path or bad
usage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

SCHEMA = "lorn.snapshot/1"
ALGORITHM = "sha256"
ID_PREFIX = "sha256:"
HEX64 = re.compile(r"^[0-9a-f]{64}$")
ID_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
ENTRY_KEYS = {"path", "sha256", "size_bytes"}
DOC_KEYS = {"schema", "algorithm", "snapshot_id", "file_count", "total_bytes", "files"}
CHUNK = 1024 * 1024


class SnapshotError(Exception):
    """Refused snapshot operation: bad run layout, collision or immutable file."""


# ------------------------------------------------------------------ shared helpers
def is_link(path: Path) -> bool:
    """True for a symlink or Windows junction; links are never followed or hashed."""
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        return bool(is_junction and is_junction())
    except OSError:
        return False


def check_relative_path(path: object, what: str = "path") -> str:
    """Validate a forward-slash relative path used inside snapshots and manifests."""
    if not isinstance(path, str) or not path:
        raise SnapshotError(f"{what} must be a non-empty string")
    if "\\" in path or "\x00" in path or "\n" in path or "\r" in path:
        raise SnapshotError(f"{what} must use forward slashes and no control characters: {path!r}")
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        raise SnapshotError(f"{what} must be relative: {path!r}")
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise SnapshotError(f"{what} has an empty or traversal segment: {path!r}")
    return path


def digest_file(path: Path) -> tuple[str, int]:
    """Return (sha256 hex, byte count) read in one pass."""
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(CHUNK)
            if not chunk:
                break
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


# ------------------------------------------------------------------ snapshot id
def compute_snapshot_id(files: list[dict]) -> str:
    """Hash the sorted (path, sha256) list in its documented canonical form.

    Payload = for each file in ascending path order: path + NUL + sha256 + LF,
    UTF-8 encoded. The id is 'sha256:' + SHA-256(payload) in lowercase hex.
    """
    ordered = sorted(files, key=lambda entry: entry["path"])
    payload = "".join(f"{entry['path']}\0{entry['sha256']}\n" for entry in ordered)
    return ID_PREFIX + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_snapshot_structure(doc: object) -> str:
    """Validate shape, ordering and counts; return the recomputed id (ignores stored id)."""
    if not isinstance(doc, dict):
        raise SnapshotError("snapshot must be a JSON object")
    if set(doc.keys()) != DOC_KEYS:
        raise SnapshotError(f"snapshot keys must be exactly {sorted(DOC_KEYS)}")
    if doc["schema"] != SCHEMA:
        raise SnapshotError(f"snapshot schema must be {SCHEMA!r}")
    if doc["algorithm"] != ALGORITHM:
        raise SnapshotError(f"snapshot algorithm must be {ALGORITHM!r}")
    files = doc["files"]
    if not isinstance(files, list) or len(files) < 2:
        raise SnapshotError("snapshot files must list analysis.json and at least one file under sources/")
    previous = None
    total = 0
    for i, entry in enumerate(files):
        if not isinstance(entry, dict) or set(entry.keys()) != ENTRY_KEYS:
            raise SnapshotError(f"files[{i}] must have exactly {sorted(ENTRY_KEYS)}")
        path = check_relative_path(entry["path"], f"files[{i}].path")
        if path != "analysis.json" and not path.startswith("sources/"):
            raise SnapshotError(f"files[{i}].path must be analysis.json or under sources/: {path!r}")
        if previous is not None and path <= previous:
            raise SnapshotError("snapshot files must be strictly sorted by path with no duplicates")
        previous = path
        if not isinstance(entry["sha256"], str) or not HEX64.match(entry["sha256"]):
            raise SnapshotError(f"files[{i}].sha256 must be 64 lowercase hex characters")
        size = entry["size_bytes"]
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise SnapshotError(f"files[{i}].size_bytes must be a non-negative integer")
        total += size
    if files[0]["path"] != "analysis.json":
        raise SnapshotError("snapshot files must include analysis.json as the first path")
    if not any(entry["path"].startswith("sources/") for entry in files):
        raise SnapshotError("snapshot files must include at least one file under sources/")
    if doc["file_count"] != len(files) or isinstance(doc["file_count"], bool):
        raise SnapshotError("snapshot file_count does not match files length")
    if doc["total_bytes"] != total or isinstance(doc["total_bytes"], bool):
        raise SnapshotError("snapshot total_bytes does not match the sum of file sizes")
    return compute_snapshot_id(files)


def validate_snapshot_doc(doc: object) -> str:
    """Validate a complete snapshot document and return its verified snapshot_id."""
    computed = validate_snapshot_structure(doc)
    stored = doc.get("snapshot_id")  # type: ignore[union-attr]
    if not isinstance(stored, str) or not ID_RE.match(stored):
        raise SnapshotError("snapshot_id must look like sha256:<64 lowercase hex>")
    if stored != computed:
        raise SnapshotError("snapshot_id does not match the hash of the sorted (path, sha256) list")
    return stored


# ------------------------------------------------------------------ snapshot build/write
def snapshot_run(run_dir: Path | str) -> dict:
    """Hash RUN_DIR/analysis.json and every file under RUN_DIR/sources/."""
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        raise SnapshotError(f"run folder not found: {run_dir}")
    analysis = run_dir / "analysis.json"
    sources = run_dir / "sources"
    if is_link(analysis) or not analysis.is_file():
        raise SnapshotError("run folder needs a regular file analysis.json (symlinks are not accepted)")
    if is_link(sources) or not sources.is_dir():
        raise SnapshotError("run folder needs a sources/ directory (symlinks are not accepted)")

    entries: list[dict] = []
    hexd, size = digest_file(analysis)
    entries.append({"path": "analysis.json", "sha256": hexd, "size_bytes": size})

    source_count = 0
    for dirpath, dirnames, filenames in os.walk(sources, followlinks=False):
        dirnames.sort()
        filenames.sort()
        here = Path(dirpath)
        for name in dirnames:
            child = here / name
            if is_link(child):
                rel = child.relative_to(run_dir).as_posix()
                raise SnapshotError(f"symlinks are not allowed inside sources/: {rel}")
        for name in filenames:
            child = here / name
            rel = child.relative_to(run_dir).as_posix()
            if is_link(child):
                raise SnapshotError(f"symlinks are not allowed inside sources/: {rel}")
            if not child.is_file():
                raise SnapshotError(f"only regular files are allowed inside sources/: {rel}")
            check_relative_path(rel)
            hexd, size = digest_file(child)
            entries.append({"path": rel, "sha256": hexd, "size_bytes": size})
            source_count += 1

    if source_count == 0:
        raise SnapshotError("sources/ contains no files; a snapshot with no sources is refused")

    files = sorted(entries, key=lambda entry: entry["path"])
    return {
        "schema": SCHEMA,
        "algorithm": ALGORITHM,
        "snapshot_id": compute_snapshot_id(files),
        "file_count": len(files),
        "total_bytes": sum(entry["size_bytes"] for entry in files),
        "files": files,
    }


def canonical_snapshot_bytes(snapshot: dict) -> bytes:
    """The single canonical byte form of a snapshot document (LF newlines, UTF-8)."""
    return (json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def write_snapshot(snapshot: dict, out_path: Path | str) -> str:
    """Write the snapshot, refusing to replace different content. Returns 'written' or 'unchanged'."""
    validate_snapshot_doc(snapshot)
    out_path = Path(out_path)
    data = canonical_snapshot_bytes(snapshot)
    if out_path.exists():
        existing = out_path.read_bytes()
        if existing == data:
            return "unchanged"
        try:
            existing_doc = json.loads(existing.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise SnapshotError(f"refusing to overwrite {out_path}: existing file is not a JSON snapshot")
        if not isinstance(existing_doc, dict) or "snapshot_id" not in existing_doc:
            raise SnapshotError(f"refusing to overwrite {out_path}: existing file is not a lorn snapshot")
        try:
            existing_id = validate_snapshot_doc(existing_doc)
        except SnapshotError as exc:
            raise SnapshotError(
                f"refusing to overwrite {out_path}: existing snapshot is invalid or tampered ({exc})")
        if existing_id == snapshot["snapshot_id"]:
            raise SnapshotError(
                f"collision: {out_path} already claims snapshot_id {existing_id} with different content; "
                "refusing to overwrite")
        raise SnapshotError(
            f"immutable snapshot: {out_path} holds {existing_id}; refusing to overwrite it with "
            f"{snapshot['snapshot_id']}. Write the new snapshot to a new --out path (for example "
            "snapshots/<name>.json).")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, out_path)
    return "written"


# ------------------------------------------------------------------ CLI
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write a content-addressed SHA-256 snapshot of a run's inputs.")
    ap.add_argument("run_dir", help="run folder holding analysis.json and sources/")
    ap.add_argument("--out", default=None, help="snapshot file to write (default: RUN_DIR/snapshot.json)")
    ap.add_argument("--json", action="store_true", help="print the snapshot JSON document to stdout")
    args = ap.parse_args(argv)
    run_dir = Path(args.run_dir)
    out_path = Path(args.out) if args.out else run_dir / "snapshot.json"
    try:
        snapshot = snapshot_run(run_dir)
        status = write_snapshot(snapshot, out_path)
    except SnapshotError as exc:
        print(f"snapshot_inputs: refused: {exc}", file=sys.stderr)
        return 3
    except OSError as exc:
        print(f"snapshot_inputs: error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        sys.stdout.write(canonical_snapshot_bytes(snapshot).decode("utf-8"))
    else:
        print(f"snapshot_id: {snapshot['snapshot_id']}")
        print(f"files: {snapshot['file_count']} ({snapshot['total_bytes']} bytes)")
        print(f"{status}: {out_path.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
