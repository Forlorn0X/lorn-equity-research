# Worked demo (synthetic data)

Every company name, number, brief and source in `demo/run/` is invented to make a reproducible fixture. "Demo Synthetic Co" and ticker `DEMO` are not a real issuer, and nothing here is a valuation or evidence about any security. All files are committed script output or synthetic inputs, produced offline with no clock or network input.

## Files

| File | Kind | What it shows |
|---|---|---|
| `run/analysis.json` | input | Synthetic run record with a minimal assumptions block. Includes a note that it is fixture-only. |
| `run/sources/README.md` | input | Label for the synthetic source folder. |
| `run/sources/S1_demo-2024-annual-extract.md` | input | Synthetic filing extract. |
| `run/sources/S2_market-data.json` | input | Synthetic price/share data. |
| `run/Lorn_DEMO_Plain_Brief_2026-12-18.md` | output | Synthetic plain brief, recorded in the manifest. |
| `run/notes/run_notes.md` | output | Synthetic run note, recorded in the manifest. |
| `run/snapshot.json` | generated | Snapshot of the four inputs; read-only once written. |
| `run/run.manifest.json` | generated | Links the snapshot id to the three outputs (`Lorn_DEMO_Plain_Brief_2026-12-18.md`, `analysis.json`, `notes/run_notes.md`). |
| `verify.txt` | generated | Exact stdout of the verification command. |

## Snapshot identity (hand-checked)

The snapshot id is `sha256:` plus SHA-256 of the UTF-8 payload `path + NUL + sha256 + LF` for each file sorted by path:

| Path | Bytes | SHA-256 |
|---|---:|---|
| `analysis.json` | 409 | `4c891a658e2af2477c87df9e89556bd15eff086a1bf3bd114b71bc27db9c0caf` |
| `sources/README.md` | 151 | `cdf82248cecd975c5670391b16611e48bab5bfe78f38aaa1db9208c30d529bf7` |
| `sources/S1_demo-2024-annual-extract.md` | 163 | `39f09468356391af63859024ecf26d2af92a2e1623a9de09036ff8b830f8e5b7` |
| `sources/S2_market-data.json` | 171 | `ae59b2d95aa2227896498e4741b20e2e92afc7596c6a6b3b067b4eb7e01f881e` |

Total 4 files, 894 bytes. `snapshot_id` = `sha256:7561e596ba67801cd6b4d8073b216b4216e3c464fbd241017d965bc578b80a84`.

## Reproduce

Run from this sub-skill's root. Re-running in place is idempotent: the same snapshot and manifest bytes are recognised and reported as `unchanged`.

```bash
python scripts/snapshot_inputs.py demo/run --out demo/run/snapshot.json
python scripts/run_manifest.py demo/run
python scripts/run_manifest.py --verify demo/run/run.manifest.json
```

Expected results: `snapshot_inputs.py` prints the id, `files: 4 (894 bytes)`, and `unchanged: demo/run/snapshot.json`; `run_manifest.py` prints `outputs: 3 (...)`, and `unchanged: demo/run/run.manifest.json`; verification exits 0 and prints exactly what is in `verify.txt`:

```text
OK: 3 outputs verified, snapshot link ok (sha256:7561e596ba67801cd6b4d8073b216b4216e3c464fbd241017d965bc578b80a84)
```

Two fresh copies of the inputs and outputs in different folders produce byte-identical `snapshot.json` and `run.manifest.json`, because no absolute path, timestamp or host detail enters either file. `tests/test_skill_contract.py` checks this against the committed files.

## Tamper check on a scratch copy

Do this on a copy so the committed demo stays intact:

```bash
python -c "import shutil; shutil.copytree('demo/run', 'demo_tamper')"
python -c "from pathlib import Path; p = Path('demo_tamper/notes/run_notes.md'); p.write_bytes(p.read_bytes() + b'!')"
python scripts/run_manifest.py --verify demo_tamper/run.manifest.json
```

The verify command exits 1 and starts with `DRIFT: 1 changed`; the `changed` line names `notes/run_notes.md` with the expected SHA-256 and size (350 bytes) and the new SHA-256 and size (351 bytes). Editing one byte of a `sources/` file has a different effect: the old `snapshot.json` cannot be overwritten with the new id, and running `snapshot_inputs.py` on that folder refuses with an immutable-snapshot error.

## What the demo does and does not show

- It shows a stable id for identical inputs, a new id for changed inputs, a manifest that links both inputs and outputs, clean verification, and detection of a one-byte tamper (the unit tests cover each of these plus collisions and refusals).
- The manifest here is written after all three demo outputs exist, so verification is clean. In a real build, `build_model.py --snapshot` writes the manifest right after the workbook; later reports and charts appear as `added` until `run_manifest.py --refresh` records the final bundle.
- These files prove mechanics on a tiny fixture. They say nothing about any real security, market or investment.
