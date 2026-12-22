# Batched pipeline: interface contract (v1)

Status: frozen for implementation. Owner: Forge (architecture).
Decision record: `DECISIONS.md` rows 9-12. This file fixes the *shapes*; it does not change any
locked decision. If an implementation needs a different shape, change this file in the same PR.

## Why a contract at all

Five scripts are being written in parallel by different people. The failure mode that costs the
most is not a slow script, it is two scripts disagreeing about a filename, an exit code, or who
owns a number. Every item below is chosen so that a script can be built and tested alone.

## 1. Shared module (the only new seam)

`scripts/_step.py` — private helper, imported by every new script, never invoked directly.

| Function | Contract |
|---|---|
| `emit(script, status, counts, warnings, artifacts, duration_s)` | Prints one marker line to stdout and returns the exit code |
| `cache_key(*parts)` | `sha256` of the joined parts, hex, 16 chars — the only cache key format allowed |
| `get_json(path, default)` / `write_json(path, obj)` | Atomic write (temp file + replace), UTF-8, `sort_keys=True` |
| `polite_get(url, ...)` | 10 req/s cap per host, `User-Agent` with contact, 429/503 backoff, returns bytes + headers |

Rationale: four copies of "print a summary" would drift within a week, and the cache key rule is
the thing most likely to be re-invented wrongly. One module, one test file.

## 2. Exit codes (all five scripts)

| Code | Meaning | Who acts |
|---|---|---|
| 0 | Everything requested was done | Continue |
| 2 | Bad input: missing `sources.yaml`, unreadable run folder, bad flag | Agent fixes input, does not retry blindly |
| 3 | A gate ran and failed: coverage, parity, validation, output check | Stop. Print the diff. Human decides |
| 4 | Partial: some items skipped with a warning (offline, no browser, 429 after retries) | Continue, record the gap in `analysis.json gaps[]` |

Code 3 and code 4 must never be merged. "I could not fetch it" and "the model does not tie out"
are different events and the report must say which one happened.

## 3. The marker line

Last line on stdout, exactly one per run:

```
@@lorn-step {"contract":"lorn.step/1","script":"fetch_sources","status":"ok","counts":{"sources":12,"downloaded":2,"cached":10},"warnings":[],"artifacts":["sources/index.json"],"duration_s":41.2}
```

- Human progress goes to **stderr**. Stdout carries only the marker, so `pipeline.py` can parse it
  without guessing.
- `--help` still prints usage to stdout and exits 0: `tests/test_ci_guards.py` already pins this for
  every file in `scripts/`.
- `status` is `ok | partial | failed` and must agree with the exit code (0 / 4 / 2 or 3).

## 4. Artifact ownership

Nothing is written by two scripts. Existing convention is kept: originals live in `sources/` as
retrieved, derived files sit alongside, and `sources/README.md` still explains the folder.

| Path | Owner | Notes |
|---|---|---|
| `sources/S*_*` | `fetch_sources.py` | Bytes exactly as served. Never edited, never re-encoded |
| `sources/index.json` | `fetch_sources.py` | `[{id, url, filename, sha256, bytes, fetched_at, etag, status}]` |
| `sources/extract/<id>/` | `fetch_sources.py` (text + `PAGES_*.json`), `extract_pdf.py` (PDF path) | Same page-number semantics as today |
| `facts.csv` | `extract_facts.py` | One row per statement line per year, columns `line_item, period, value, unit, source_id, page, method, gap` |
| `quotes.json` | `extract_facts.py` | `{topic: [{text, source_id, page}]}` |
| `charts/`, PDFs, `analysis.json` | existing scripts | Unchanged by this work |
| `.lorn/cache.json` | `_step.py` helpers, one entry per `cache_key` | Disposable. Deleting it must only cost time |

`facts.csv` rows with no citation are written with `method="unverified"` and a `gap` reason. They
are never dropped: a missing figure that disappears silently is how a wrong number reaches a report.

## 5. Cache rules

- **Sources:** key is the URL. A cached file is reused only when its `sha256` matches the file on
  disk *and* the extractor version matches. ETag / Last-Modified revalidation when the server
  offers it; on network failure, reuse and mark the run `partial`.
- **Derived (text, pages, facts):** key is `sha256(original bytes)` + extractor version string.
- **Market data:** filename carries the date (`S2_market-data-2026-12-19.json`). Reusing a file from
  an earlier date is allowed only with a warning naming the date, because price and beta move.
- A cache never stores a partial result. If a step exits 3 or 4, its outputs are removed or left
  unwritten.

## 6. Gates, in the order they must fire

1. `fetch_sources.py`: every requested source resolves to a file with a matching `sha256`; a
   requested source that cannot be fetched is `partial` (exit 4) and named in the marker line.
2. `extract_facts.py`: every historical model input has `source_id` + `page`. Spot-check 10 figures
   against the filing text before the PR is opened.
3. `explore.py`: reproduces the workbook DCF on the chosen case to within **0.01**. This is a CI
   test against `examples/acme`, not a manual check, because it is a second formula chain and the
   one thing here that can quietly disagree with the model.
4. `pipeline.py build`: prints the recalculated-vs-`analysis.json` diff and exits 3. It does **not**
   rewrite `analysis.json`. A modelling error must not become a PASS.
5. `pipeline.py docs`: text lint before rendering, then render, then the seal
   (`bundle_manifest.json`), then `check_outputs.py`. Tone and placeholder fixes happen once,
   not three times. The seal is the freshness gate: a changed analysis.json value, a changed
   recalculated value, a generator edit, an edited or missing deliverable, or an extra unsealed
   file fails the check. A failed run never leaves a valid new seal.

`explore.py` reads its assumptions from `analysis.json`. It never carries its own defaults, or the
sweep silently answers a different question than the model.

## 7. Build order (one PR each, CI green before the next)

| # | PR | Depends on | Why this order |
|---|---|---|---|
| P1 | `scripts/_step.py` + tests | nothing | Everything else imports it |
| P2 | `bootstrap.py` | P1 | No dependencies, unblocks the capability report |
| P3 | `fetch_sources.py` | P1, P2 conventions | Largest new surface; needs the cache rule |
| P4 | `extract_facts.py` | P3 page split | Needs real pages to test against |
| P5 | `explore.py` + parity test | P1 only | Parallel to P3/P4; parity test can be written first |
| P6 | `pipeline.py build` | P1, existing scripts | Thin wrapper over build/recalc/validate |
| P7 | `pipeline.py docs` + `ship` | P6 | Same wrapper, second and third stage |
| P8 | docs: `references/batch-pipeline.md`, SKILL.md fast path, README, CHANGELOG | P2-P7 | Written against real flags, per `DECISIONS.md` |

P8 stays last on purpose: documentation of an unbuilt flag is how the last three review rounds
found wrong statements.

## 8. Rollback

- Every new file is additive. No schema change, no `analysis.json` version bump, no migration.
- SKILL.md keeps the current step-by-step path. If a script misbehaves, the agent falls back to the
  manual calls it uses today; nothing is lost but the time saving.
- Reverting a PR deletes one script and its test. Caches are per run folder and disposable, so no
  data has to be unwound.
- The 45-60 minute figure stays a hypothesis (`DECISIONS.md` row 12) until a baseline on the NVDA run
  is recorded. Docs must not repeat it before then.

## 9. Risks

| Risk | Guard |
|---|---|
| Two formula chains drift (`explore.py` vs workbook) | Parity test in CI on the example workbook, 0.01 tolerance |
| A batched step hides a failure | Marker line + distinct exit codes 3 / 4; `pipeline.py` never downgrades 3 |
| Stale cache serves an old filing | Key includes URL + `sha256` + extractor version; market data is dated |
| SEC rate limiting or a block | 10 req/s cap, contact `User-Agent`, backoff, cached ETag |
| Disk growth | Originals + text + page JSON are roughly 3-5x the PDF; document it, do not silently prune |
| Windows path and encoding bugs | `pathlib` only, no shell strings, UTF-8 explicit; CI already runs `windows-latest` |
| Parallel edits by several agents | One script + one test per PR; `scripts/` touched one file at a time |

## 10. Deliberately not building

- No daemon, queue, server or scheduler. The caller is the agent, once per phase.
- No database. JSON and CSV in the run folder are enough and stay inspectable.
- No parallel Chrome renders: one browser instance, sequential, because that is where the crashes
  come from today.
- No automatic repair of a validation mismatch, and no automatic rating or target adjustment.
- No retry storm: three attempts with backoff, then `partial` with the reason.
- No new required dependency. `requirements.txt` gains nothing unless a PR argues for it and pins it.
