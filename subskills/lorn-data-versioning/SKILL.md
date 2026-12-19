---
name: lorn-data-versioning
description: Give an equity research run a content-addressed SHA-256 snapshot of its inputs, link that snapshot id to the run's outputs in a manifest, and verify later that nothing changed. Use when runs repeat on the same inputs, a prior run must be reproduced from its inputs, or inputs and outputs need tamper-evident linkage. Does not value companies, write reports, or require ArcticDB, a database or a network connection.
license: MIT
---

# Lorn Data Versioning

**One job:** make a run reproducible from a snapshot id and make later changes to its inputs or outputs visible. A run's inputs are hashed into one `snapshot_id`; a manifest ties that id to the outputs on disk; verification re-hashes both and prints what differs, if anything.

This is a sub-skill of `lorn-equity-research` (it lives at `subskills/lorn-data-versioning/` and as a sibling folder `../lorn-data-versioning/`) and also works standalone. It distills four ideas from Man Group's ArcticDB (versioned, pinned, append-only data) into plain JSON with the Python standard library. No ArcticDB or third-party code is vendored or installed; see [references/arcticdb-concepts.md](references/arcticdb-concepts.md).

## Use when

- Runs repeat on the same inputs, or a prior run must be tied to the exact input bytes behind it.
- You need a snapshot id for a run's `analysis.json` and `sources/` tree, and the same tree must always give the same id.
- You want a manifest linking the snapshot id to the workbook, reports or charts, and a `--verify` check that catches edited, deleted or added outputs or a changed snapshot.
- An optional `--snapshot` flag is wanted on `build_model.py` to record the snapshot and manifest during a build.

## Do not use when

- One-off analysis of a single new filing where nothing will be revisited and no record is needed.
- The task is a factor or signal evaluation: use `lorn-factor-eval`.
- You need peer screening, the workbook, charts, report wording or a rating: use `lorn-equity-research` itself; no script here modifies those outputs.
- You want a database, row-level time travel, a cloud service or an ArcticDB installation. This works on ordinary files only.
- You need signatures, encryption, write-once storage or legal records management. SHA-256 content addresses detect drift and casual tampering, not a determined forger with write access to every file.

## Input and output contract

| Item | Contract |
|---|---|
| Run folder | `RUN_DIR` containing `analysis.json` (a regular file) and `sources/` (a directory with at least one regular file). Symlinks and junctions are refused. |
| Snapshot inputs | `analysis.json` plus every regular file under `sources/` recursively. Derived outputs (workbook, reports, charts, `.lorn/`, snapshots, manifest) are never part of the snapshot. |
| `snapshot.json` | Schema `lorn.snapshot/1`; keys `schema, algorithm, snapshot_id, file_count, total_bytes, files`; each file `path, sha256, size_bytes`; sorted by path; LF JSON, no timestamps or absolute paths. Schema: [assets/snapshot.schema.json](assets/snapshot.schema.json). |
| `run.manifest.json` | Schema `lorn.run-manifest/1`; keys `schema, snapshot_id, snapshot_file, snapshot_file_sha256, output_count, total_bytes, outputs`; each output `path, sha256, size_bytes`; sorted; lists every output in the run folder except `sources/**`, `snapshots/**`, `.lorn/**`, `__pycache__/**`, `*.tmp`, the snapshot file and the manifest. Schema: [assets/run-manifest.schema.json](assets/run-manifest.schema.json). |
| Snapshot placement | Default `RUN_DIR/snapshot.json`; further states go under `RUN_DIR/snapshots/<label>.json`. Any other location is refused by the manifest script. |
| Manifest placement | Default `RUN_DIR/run.manifest.json`. A `--out` elsewhere is allowed, but `--verify` then needs `--root RUN_DIR`. |

## Commands

Run from this folder (inside the main skill: `subskills/lorn-data-versioning/`). Every script is deterministic and offline; no network, clock or randomness is used.

```bash
# 1. Snapshot a run folder's inputs (default out: RUN_DIR/snapshot.json)
python scripts/snapshot_inputs.py demo/run
python scripts/snapshot_inputs.py demo/run --out snapshots/inputs-2026-12-18.json --json

# 2. Write the manifest linking snapshot_id to outputs present now
python scripts/run_manifest.py demo/run
python scripts/run_manifest.py demo/run --refresh          # replace a differing manifest deliberately

# 3. Re-check every output hash, additions, and the snapshot link; prints a diff
python scripts/run_manifest.py --verify demo/run/run.manifest.json
python scripts/run_manifest.py --verify demo/run/run.manifest.json --json

# 4. Optional: record snapshot + manifest during a model build (default off)
python scripts/build_model.py analysis.json --out RUN_DIR --snapshot   # path: main skill scripts/
```

| Script | Exit codes |
|---|---|
| `snapshot_inputs.py` | 0 written or unchanged; 3 refused (bad run layout, symlink, empty `sources/`, collision, immutable existing snapshot, invalid existing file); 2 unreadable path or bad usage. |
| `run_manifest.py` (write) | 0 written or unchanged; 3 existing manifest differs and `--refresh` was not given; 2 bad usage, missing/invalid snapshot or input. |
| `run_manifest.py --verify` | 0 everything matches; 1 drift found (diff still printed); 2 bad usage or unreadable/invalid manifest. |

`build_model.py --snapshot` prints the workbook path first as usual, then `snapshot_id: ...` and `manifest: run.manifest.json`. It exits 3 if the run folder lacks `sources/` (the workbook is still written, but no snapshot or manifest is), 3 if `--out` is not the folder holding `analysis.json`, and 2 if `subskills/lorn-data-versioning/scripts/` is missing. Without the flag the builder behaves exactly as before: same stdout, no snapshot files.

## How the snapshot id is computed

1. SHA-256 every file in `analysis.json` plus `sources/**`; record relative forward-slash path, lowercase hex hash and byte size.
2. Sort entries by path (Unicode code points).
3. Payload: for each entry, `path` + NUL + `sha256` + LF, UTF-8.
4. `snapshot_id = "sha256:" + SHA-256(payload)`.

Same content gives the same id in any folder and on any machine. One byte changed, a file added, removed or renamed gives a new id. No timestamps, absolute paths or machine names are stored.

## How the manifest is verified

`--verify` re-hashes every output listed in the manifest, scans the run folder for unlisted outputs, and checks the snapshot link (file bytes against `snapshot_file_sha256`, then the snapshot's files list against `snapshot_id`).

| Diff line | Meaning |
|---|---|
| `changed  <path>` | Output bytes or size differ from the manifest. |
| `missing  <path>` | Listed output is absent or is now a symlink. |
| `added    <path>` | An output exists that the manifest does not list (for example a report written after the manifest). |
| `snapshot <file>: hash-mismatch` / `missing` / `id-mismatch` / `invalid` | The snapshot file no longer matches what the manifest recorded, or its file list no longer hashes to the recorded id. |

A clean run prints `OK: N outputs verified, snapshot link ok (sha256:...)` and exits 0. Anything else prints `DRIFT: ...` with the expected and actual SHA-256 values and exits 1. Expected later-phase outputs show as `added` until the manifest is refreshed once the bundle is final.

## Rules

1. Inputs live in `analysis.json` and `sources/`; outputs never go there. Do not put secrets in either.
2. Snapshots are immutable: never overwrite a different snapshot; write changed inputs to a new `snapshots/<label>.json`. A claimed id collision is a hard error.
3. Never refresh a manifest to hide a failed verification. Read the drift, decide whether it is an expected new output/rebuild or an incident, and record the reason.
4. `--snapshot` on `build_model.py` is opt-in and records outputs present right after the build. Run `run_manifest.py RUN_DIR --refresh` after charts and reports exist to record the final bundle.
5. A snapshot proves byte identity of inputs, not their truth; a manifest proves outputs match the record, not that the inputs were good research. Quote them as provenance, not as a quality grade.
6. Do not claim a run is unchanged unless `--verify` exited 0 on the exact manifest you are quoting.

## References

- [references/arcticdb-concepts.md](references/arcticdb-concepts.md): what ArcticDB models, the four ideas borrowed, the exact id recipe, and what reproducibility does not promise.
- [references/snapshot-policy.md](references/snapshot-policy.md): what to snapshot and what never to, placement, immutability, verification triage, retention, reproduction steps.
- [demo/README.md](demo/README.md): worked example on synthetic fixtures with reproducible commands.
- [assets/snapshot.schema.json](assets/snapshot.schema.json), [assets/run-manifest.schema.json](assets/run-manifest.schema.json): JSON Schema 2020-12 contracts.

## File layout

```text
lorn-data-versioning/
  SKILL.md                              this file
  references/                           arcticdb-concepts.md, snapshot-policy.md
  scripts/                              snapshot_inputs.py, run_manifest.py
  assets/                               snapshot.schema.json, run-manifest.schema.json
  demo/run/                             worked synthetic run: inputs, outputs, snapshot, manifest, verify.txt
  tests/                                test_snapshot.py, test_run_manifest.py,
                                        test_build_model_snapshot.py, test_skill_contract.py
  tests/helpers/frozen_build.py         freezes the clock so workbook bytes can be compared
  tests/fixtures/run_clean/             hand-checked input fixture
```

*Research and educational analysis only, not investment advice.*
