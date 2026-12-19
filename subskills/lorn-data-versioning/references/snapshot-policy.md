# Snapshot and manifest policy

This is the rulebook for what `lorn-data-versioning` records, what it refuses to record, and how to act when verification fails. It applies to every run folder produced with `lorn-equity-research`.

## 1. What a run folder contains

```text
<run folder>/
  analysis.json                 input record: assumptions, peers, citations, sources list
  sources/                      untouched originals and kept extracts (the cited evidence)
    README.md
    S1_...md
    S2_market-data.json
    extract/                    optional extraction evidence (still inputs by location)
  snapshot.json                 generated: content-addressed snapshot of the inputs above
  run.manifest.json             generated: snapshot_id linked to outputs below
  Lorn_<TICKER>_Model_<date>.xlsx
  Lorn_<TICKER>_Model_<date>.calc.json
  Lorn_<TICKER>_*_<date>.md and .pdf
  charts/*.png + charts/index.json
  .lorn/                        scratch; never snapshotted or listed
```

`analysis.json` plays two roles on purpose: it is the declared input the model is built from, and it is also a recorded run file. It therefore appears in both `snapshot.json` (as input) and `run.manifest.json` (as an output). If anyone edits it after either file was written, both checks notice.

## 2. What must be snapshotted

Put every input under one of these two locations before work starts:

- `analysis.json`: the declared assumptions, scenario probabilities, peer inputs, market data (price, shares, beta, FX if any) and source index for the run.
- `sources/`: original filings and exhibits exactly as retrieved, price and market-data clips, dated FX tables (for example `sources/fx/2026-12-18-fx.json`), peer-set extracts, and notes on clips.

Extraction outputs kept under `sources/extract/` are included because they sit under `sources/`. They are evidence the citations point to; if a re-extraction with a newer extractor changes them, the `snapshot_id` changes, which is the honest outcome. Keep anything you want versioned inside these two places, not loose in the run root.

## 3. What must never be snapshotted or listed as an input

- Derived deliverables: the workbook `.xlsx`, `.calc.json`, charts, `.md` and `.pdf` reports, briefs, digests, update notes, `charts/index.json`.
- Pipeline scratch: `.lorn/`, `__pycache__/`, `*.tmp`.
- The snapshot and manifest files themselves: `snapshot.json`, `snapshots/**`, `run.manifest.json`. Snapshotting a snapshot would recurse and add no information.
- Credentials, API keys, browser profiles, cookies or personal data not needed for the research record. The snapshot is portable JSON and will be copied around; treat it as public-to-the-team.

The scripts enforce this by construction: `snapshot_inputs.py` only reads `analysis.json` and `sources/**`; `run_manifest.py` excludes `sources/**`, `snapshots/**`, `.lorn/**`, `__pycache__/**`, `*.tmp`, the snapshot file and the manifest itself.

## 4. File placement and naming

| Situation | Where the file goes |
|---|---|
| First snapshot of a run | `<run>/snapshot.json` (default) |
| A second input state worth keeping | `<run>/snapshots/<label>.json`, for example `snapshots/inputs-2026-12-18-after-10q.json`; the label is for people, the id is the identity |
| Manifest for the run | `<run>/run.manifest.json` (default) |
| Manifest written elsewhere | Allowed with `--out`, but `--verify` then needs `--root <run folder>`; prefer keeping it in the run |

Snapshot files may live only at `snapshot.json` or under `snapshots/`. A snapshot stored anywhere else, or outside the run folder, is refused by `run_manifest.py` because its path would stop being portable.

## 5. Snapshot rules

1. **Exact inputs:** `analysis.json` plus every regular file under `sources/`, recursively, including empty files. Empty directories are ignored.
2. **Exact identity:** `snapshot_id` is `sha256:` plus the SHA-256 of the canonical payload in [arcticdb-concepts.md](arcticdb-concepts.md). No clock, no absolute path, no host name, no randomness.
3. **Same inputs, same bytes:** for identical inputs the snapshot file is byte-for-byte identical everywhere, so re-running `snapshot_inputs.py` on the same run reports `unchanged` and exits 0.
4. **Nothing is silently replaced:** if the target file exists with different content, the write is refused (exit 3). The same claimed id with different bytes is reported as a collision; a different id is reported as an immutable snapshot conflict. Write the new state to a new `--out` path instead.
5. **Unsafe layouts refused:** missing `analysis.json`, missing or empty `sources/`, symlinks or junctions anywhere in the hashed inputs, missing run folder, or unreadable files (exit 3 or 2 as documented in `SKILL.md`).
6. **No secrets:** never place credentials in snapshotted locations.

A collision with an existing **valid** snapshot file is practically impossible by chance (it would need a SHA-256 collision on the id payload). If the tool reports one, treat the existing file as corrupt or tampered, stop, and investigate before using either file.

## 6. Manifest rules

The manifest records **outputs present at the moment it is written**:

- included: everything in the run folder except `sources/**`, `snapshots/**`, `.lorn/**`, `__pycache__/**`, `*.tmp`, the snapshot file and the manifest itself;
- each entry has `path`, `sha256` (of raw bytes) and `size_bytes`;
- the manifest also stores `snapshot_id`, `snapshot_file` and `snapshot_file_sha256`;
- it is written as canonical JSON (two-space indent, UTF-8, LF) with sorted output paths; two runs with identical inputs and outputs produce identical manifest bytes.

Two ways to create it:

| Command | When | Overwrite behaviour |
|---|---|---|
| `python scripts/run_manifest.py RUN_DIR` | After reports or charts exist; to record the final bundle | Refuses if an existing manifest differs (exit 3); pass `--refresh` only after confirming the difference is intended |
| `python scripts/run_manifest.py RUN_DIR --refresh` | Regenerate after adding later outputs, or after inspecting drift | Replaces a differing manifest; identical content still reports `unchanged` |
| `python build_model.py analysis.json --out RUN_DIR --snapshot` | Optional flag while building the model | Writes `snapshot.json` (never overwrites a different snapshot) and manifests the outputs present right after the build; `--refresh` is implied for the manifest because the build is the explicit intent to record this state |

At build time the manifest normally lists `analysis.json` and the `.xlsx`. After recalculation, reports and charts exist, run `run_manifest.py RUN_DIR --refresh` once to record the full bundle, then `--verify`. Until you do, `--verify` honestly reports `calc.json`, reports and charts as `added`; that is drift between the manifest and the folder, not necessarily tampering.

**Refresh discipline:** never run `--refresh` to make a failing verification go away. First read the drift, decide whether it was expected (new outputs, rebuilt workbook) or an incident (edited report, corrupted workbook), and record the reason in the run notes or update note.

## 7. Reading verification results

`python scripts/run_manifest.py --verify RUN_DIR/run.manifest.json` exits 0 when everything matches and 1 when anything differs. It re-hashes every listed output, scans for outputs that were added, and re-checks the snapshot link.

| Output kind | Meaning | Usual next step |
|---|---|---|
| `changed  <path>` | File exists but its bytes (or size) differ from the manifest | Compare with the prior version; if it was an intended rebuild or edit, regenerate the manifest deliberately with `--refresh`; otherwise treat the run as altered and do not quote it as unchanged |
| `missing  <path>` | Listed output is gone, or was replaced by a symlink | Restore from archive or rebuild; do not refresh until restored |
| `added    <path>` | A new output exists that the manifest does not list | Expected after later pipeline phases; refresh once the outputs are final. Unexpected files need an explanation |
| snapshot link `ok` | `snapshot.json` bytes match the manifest hash, and its files list still hashes to the recorded `snapshot_id` | None |
| snapshot link `missing` | The snapshot file is absent | Restore it from archive; without it the run cannot be tied to inputs |
| snapshot link `hash-mismatch` | `snapshot.json` bytes changed after the manifest was written | Do not trust the link; compare with a kept copy or archive |
| snapshot link `id-mismatch` | The snapshot's own file list hashes to a different id than the recorded one | The snapshot was edited or replaced; treat prior linkage as broken |
| snapshot link `invalid` | The snapshot file is not a valid `lorn.snapshot/1` document | Same as above |

Tampering tests that should be part of any review: change one byte of an output, delete a report, add an unlisted file, edit a hash in `snapshot.json`, delete `snapshot.json`, change an input after snapshotting. Each is detected by `--verify` or by the next `snapshot_inputs.py` run producing a different id or refusing to overwrite.

## 8. Retention and handoff

- **Keep every snapshot and manifest** for the life of the run and for your firm's research-record retention period; they are tiny JSON files. Do not delete prior snapshots when inputs change.
- **Never edit a snapshot or manifest by hand.** If a record is wrong, write a new snapshot to a new name and add a note explaining the correction.
- **Update mode uses a new dated run folder.** The prior folder, its snapshot and its manifest stay untouched; point to the prior folder in the update note.
- **Archive the whole run folder together** (inputs, snapshot, manifest, outputs); a manifest without its snapshot or inputs proves only that outputs have not changed, not what they were built from.
- **Handoff note** should state the `snapshot_id`, the manifest's output count and the last verification result. Do not paste absolute paths; relative paths inside the files are portable.

## 9. Reproducing or auditing a prior run

1. Open `run.manifest.json`; read `snapshot_id`, `snapshot_file` and `snapshot_file_sha256`.
2. Run `run_manifest.py --verify` on the folder. `OK` means outputs and the snapshot link match the record. Any `DRIFT` line is a finding to explain before trusting the run.
3. Check that the snapshot file's own `snapshot_id` equals the manifest's (verification already checks this).
4. To reproduce from inputs, take a copy of the inputs whose `snapshot_inputs.py` run yields the same `snapshot_id`. If it yields a different id, the inputs are not the recorded ones; do not relabel them.
5. Rebuild with the code revision recorded for the run. Compare document content and workbook formulas; for raw workbook bytes note that `openpyxl` embeds the save time, so a fresh rebuild gives a new `.xlsx` hash even when content is unchanged.
6. Record the new manifest separately if you keep the rebuild; do not overwrite the prior run's manifest.

## 10. Limits

A snapshot proves byte identity of inputs, not their truth or completeness. A manifest proves outputs have not changed since it was written, provided the manifest itself is trusted. Neither is encrypted, signed or write-once; someone with write access to everything can rewrite both. For stronger guarantees, commit the run folder to signed version control or archive it externally. See [arcticdb-concepts.md](arcticdb-concepts.md) for the full list.

*Research and educational analysis only, not investment advice.*
