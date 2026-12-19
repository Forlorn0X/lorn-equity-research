# ArcticDB concepts distilled for Lorn data versioning

**Source:** Man Group's ArcticDB (`https://github.com/man-group/ArcticDB`), a library for versioned DataFrames backed by local disk or object storage. It is distributed under the Business Source License 1.1, with a change licence to Apache 2.0 at a published change date; check the `LICENSE` of the version you use.
**What this sub-skill borrows:** four ideas only, listed below. No ArcticDB code, schema, client or data file is vendored, imported or required, so its licence does not reach these files. Attribution is given here; repeat it in the main skill's `NOTICE.md` if this package is redistributed. This plain-JSON implementation was chosen by decision 12 in `DECISIONS.md`.

## The problem ArcticDB names

A research result is only as reproducible as the data version it was computed from. If inputs sit in a mutable folder (the "latest" price file, the "current" peer list, a spreadsheet someone re-saved), then a workbook or target from last week cannot be tied back to the exact bytes behind it. Re-running today silently mixes old conclusions with new inputs.

ArcticDB's answer, in one sentence: **data is stored under named symbols, writes create versions rather than overwriting history, and a reader can pin a version so the result always reads the same bytes.**

## How ArcticDB models it (conceptual, not an API guide)

| Concept | Idea worth keeping |
|---|---|
| Library | A named collection of symbols with a shared configuration and storage location. |
| Symbol | A named series or table (for example one instrument's prices) addressed independently of its contents. |
| Version | Each write, append or update to a symbol creates a new version. Older versions stay readable, so history is append-only from the reader's point of view. |
| `append` vs `update` | Appending extends a series at the end; updating rewrites specific rows and still produces a new version. Neither destroys the previous version. |
| Pinning / time travel | A read can ask for a specific version (or as-of time), so a downstream calculation keeps seeing the same data even after new writes. |
| Storage abstraction | The same logical library can sit on local disk (LMDB) or object storage. The researcher's contract does not depend on the medium. |
| Metadata | Data carries schemas and descriptive metadata; version history is queryable. |

Exact method names, retention behaviour and storage internals vary by ArcticDB release and configuration. Treat the table as orientation, not documentation for the library. If you later install ArcticDB as an optional backend, read its own docs at the version you install.

## What we borrow, and what we built instead

| ArcticDB idea | Lorn `lorn-data-versioning` equivalent (v1, stdlib only) |
|---|---|
| Library | One run folder: `lorn-output/<TICKER>/<YYYY-MM-DD>/` |
| Symbol | The run's input set: `analysis.json` plus every file under `sources/` |
| Version | An immutable `snapshot.json` carrying a content-addressed `snapshot_id` |
| Write / append / update | A new snapshot of the current inputs. It never replaces an older snapshot file; a changed input produces a different id and is written under a new name (for example `snapshots/<label>.json`). |
| Pinned read | The `snapshot_id` recorded in `run.manifest.json`; the manifest also stores the snapshot file's SHA-256 so a later edit to `snapshot.json` is visible. |
| Metadata | Per-file SHA-256 and byte size, schema name, algorithm, file count and total bytes. |
| Cross-symbol consistency | The manifest lists every output byte that existed when it was written, each with its own SHA-256. |

**Deliberately not borrowed:** the storage engine, LMDB or S3 backends, DataFrames, symbol-level schemas, row-level time travel, streaming appends, normalization and deduplication. Those solve storage-scale problems this skill does not have, and requiring the library would break the "nothing extra to install" rule (decision 10).

## Why content-addressed ids rather than version numbers or dates

A dated label is convenient for people ("the 2026-12-18 inputs") but weak as identity: the same label can hide changed bytes, and the same bytes saved under two dates look like two versions. A content address removes the ambiguity:

- Same input bytes, same sorted (path, SHA-256) list, same `snapshot_id` on every machine, independent of folder location, clock or timezone.
- Renaming a file, adding a file or changing one byte changes the id, even if the file size stays the same.
- The id commits to the file list as well as each file's hash, so a missing or extra source cannot hide.
- The snapshot document stores no timestamps, absolute paths or user names, so it is portable and safe to paste into a note.

## Exact id recipe (implemented by `scripts/snapshot_inputs.py`)

1. Hash `analysis.json` and every regular file under `sources/` with SHA-256, streamed over raw bytes.
2. Record each file as `{"path": ..., "sha256": ..., "size_bytes": ...}` with forward-slash relative paths (`analysis.json`, `sources/...`).
3. Sort entries by `path` in ascending Unicode code-point order.
4. Build the payload: for each entry, `path` + NUL byte + lowercase hex `sha256` + LF, encoded UTF-8.
5. `snapshot_id = "sha256:" + SHA-256(payload)`.

The demo run has four input files and `snapshot_id` `sha256:7561e596ba67801cd6b4d8073b216b4216e3c464fbd241017d965bc578b80a84`. Its sorted paths start with `analysis.json` followed by the three `sources/` files. Changing one byte of any of them, or renaming a file, produces a different id. The worked example is in the [demo README](../demo/README.md).

## What "reproducible from its snapshot id" promises, and what it does not

It promises that if you can show a run folder whose inputs produce the same `snapshot_id`, and the manifest's snapshot link verifies, then the inputs are byte-for-byte the ones recorded. It also promises that the output bytes listed in the manifest are unchanged since the manifest was written, and that any edit, deletion or added output is reported.

It does **not** promise:

- that the inputs are correct, complete or free of survivorship bias;
- that rebuilding produces identical workbook bytes: `openpyxl` writes the save time into `docProps/core.xml` and zip entry timestamps, so two builds of the same inputs seconds apart differ in those bytes (the untouched baseline does too). The manifest pins the artefact you actually shipped; a rebuild is a new artefact with a new hash;
- that results are bit-identical across library versions, Python versions or operating systems;
- protection against someone who maliciously rewrites the manifest and snapshot together. SHA-256 detects accidental or casual tampering, not a determined forger with write access to everything. Use signed commits or an external archive if that threat matters;
- that anything is encrypted, access-controlled or legally retained as a write-once record. The files are ordinary JSON.

## Append-only in our terms

`snapshot_inputs.py` keeps the useful part of ArcticDB's history model without a database: once `snapshot.json` exists, its bytes never change. Re-running on the same inputs is acknowledged as `unchanged`; a different input set must go to a new `--out` path; and an existing snapshot file that claims the same id with different bytes is treated as a collision, a hard error. The manifest is a point-in-time record of outputs: it is written once per state and refuses to be replaced with different content unless `--refresh` is passed explicitly.

*Research and educational analysis only, not investment advice.*
