# Lorn Equity Research: Decisions

Project: Lorn Equity Research, a portable equity research Agent Skill.
Plan: `LORN_EQUITY_RESEARCH_IMPLEMENTATION_PLAN.md` (v1.1), kept with the project notes outside this package
Owner of this record: Forge. Sub-agents read this before starting any task.

## Locked 2026-12-20: upgrade from seven finance repositories

Plan: `lorn-equity-research-upgrade-plan.md` (19 Dec 2026). Baseline before any change, recorded in Phase 0:

| Item | Baseline value |
|---|---|
| Test suite | `python -m pytest tests -q`: 156 passed, 1 warning (~4 min) |
| Lint | `python scripts/lint_skill.py`: PASS, 0 errors, 0 warnings |
| Example output check | `python scripts/check_outputs.py examples/acme/Lorn_ACME_20261218`: PASS, 0 critical, 0 warnings |
| Router size | `SKILL.md` 238 lines |
| Reference size | 1,089 lines across `references/**/*.md` |
| Baseline copy | `../lorn-equity-research.baseline-2026-12-20/` (read-only reference) |

Note: the plan's command `check_outputs.py examples/acme/` fails; the script needs the run folder, not the example root.

| # | Topic | Decision | Consequence |
|---|---|---|---|
| 8 | Sub-skill location | Each sub-skill is both a sibling folder (`Finance Skill/lorn-<name>/`) and a folder inside this skill (`subskills/lorn-<name>/`), with a junction in `~/.config/opencode/skills` | The router can point to it by relative path, and the agent can load it. Only the main skill was linked before, so sibling-only folders would never load. |
| 9 | Vendoring | None. Methodology and documentation ideas only, credited in `NOTICE.md` | No third-party source trees; licences checked at writing time. |
| 10 | Runtime libraries | stdlib + numpy/pandas (already present). Qlib, gs-quant or ArcticDB are optional extras, never required | Every new script runs without them. |
| 11 | Sub-skill B (risk analytics) | Stub now with its trigger; build only for a derivatives- or rate-heavy name | No dead weight in the current universe. |
| 12 | Snapshot format | Plain JSON with SHA-256, not ArcticDB | Nothing to install; an ArcticDB backend can be added later behind the same schema. |
| 13 | Pipeline change | Only an optional `--snapshot` flag on `build_model.py`, default off | Output without the flag stays byte-identical to baseline. |
| 14 | Licence verification | Each licence in `NOTICE.md` checked against the repository's own licence file (2026-12-20), not taken from the plan | Qlib MIT, RD-Agent MIT, gs-quant Apache-2.0, ArcticDB BSL 1.1 (to Apache-2.0 per version after its change date), D-Tale LGPL-2.1, JPMorgan python-training Apache-2.0, Jane Street agent_skills MIT. The plan's list was correct for every one. |
| 15 | Router budget | The router grows from 238 to 240 lines, well under the +40 cap and lint's 500-line cap | Two sub-skill rows only; the detail lives in `core-subskills.md` and the sub-skills. |
| 16 | Sub-skill tests | Each sub-skill keeps its own suite beside it (`lorn-factor-eval/tests/`, `lorn-data-versioning/tests/`, also under `subskills/`), run separately; the main `pytest tests` (176) does not collect them | Main-suite coverage of the new work is via `tests/test_peer_screen.py`; the sub-skill suites (81 and 69 tests) must be run explicitly, so CI will not catch a regression in them unless a step is added |
| 19 | Example calc cache drift | `examples/acme/.../Lorn_ACME_Model_20261218.calc.json` is a committed snapshot that differs from a fresh run in `recalculated_at`, `elapsed_seconds`, and cached label strings (DCF period labels say FY2031E/FY2027E-2031E, which is off by two years) | No numeric value differs (51 label-only cells). The cache is a snapshot, not a gate: `validate_model.py` PASS and `check_outputs.py` PASS on a fresh run. The labels in the committed file are stale and should be regenerated when the example is next rebuilt. |
| 17 | ArcticDB licence placement | `NOTICE.md` states BSL 1.1 with the per-version conversion to Apache-2.0 | `references/arcticdb-concepts.md` said only "BSL 1.1 to Apache 2.0"; the verified text is per-version with a two-year change date. No ArcticDB code is used, so no notice obligation arises. |
| 18 | Sub-skill junctions | `~/.config/opencode/skills` has junctions for `lorn-factor-eval` and `lorn-data-versioning` beside the main skill | Without them the sibling folders would never load (see #8). The junctions live outside the repo and are not part of the package. |

## Locked 2026-12-18

| # | Topic | Decision | Consequence |
|---|---|---|---|
| 1 | Market coverage | United States (SEC and company IR) and Indonesia (IDX) in v1 | One schema, two data lanes; IDX lane treats filings as PDF-only, mostly Bahasa, public endpoints best-effort. Task T14. |
| 2 | Request scope | Full bundle by default; lighter paths allowed: update, brief-only, digest-only, model-only, step-by-step | Modes table in plan 4.5. `full` and `update` are the two main paths. |
| 3 | Run style | Run to completion: one request walks all phases, hard gates stop it only on failure or missing critical input | Step-by-step is opt-in. No "one task per request" rule from the source skill. |
| 4 | Output language | English only | Source PDFs in Bahasa are read in original; `glossary-id.md` maps terms; no translated deliverables. |
| 5 | Rating | Include rating (BUY/HOLD/SELL/NOT RATED) and probability-weighted price target | Framed as research, not advice; disclaimer every output; no position sizing. |
| 6 | Build location | The skill's own repository root (this folder) | Self-contained package. The three source folders stay read-only. |
| 7 | Extras in scope | Update mode, chart pack, sector packs (banks, insurers, REITs), peer-screen starter | Built as T15-T18 after the core dry run T12; release v1.0.0 only after T19 passes both markets. |

## Fixed by Forge (design defaults, not asked to the user)

- Skill folder name in kebab-case: `lorn-equity-research`; display title "Lorn Equity Research".
- State lives in one `analysis.json` per run, validated against `assets/schema/analysis.schema.json`, version "1.0".
- Excel produced by Python + openpyxl with live formulas only; recalculated by LibreOffice if available, otherwise flagged `recalculated: false`.
- No paid MCP connector or API key is required. Optional connectors may be used only if the user already has them.
- Distribution: git repository with tagged releases, installed by copying or linking the skill folder into an agent's skills directory.

## Decided 2026-12-19: batched run pipeline (Option C)

Measured cause of the slow run: about 138 minutes and roughly 90 sequential tool calls, dominated by round trips, not by downloads, recalculation or PDF rendering. Decision: collapse the run into five idempotent scripts that do many steps per call, with caching and machine-readable gates. Interface contract: `PIPELINE_SCRIPTS_CONTRACT.md`, kept with the project notes until the scripts exist.

| # | Topic | Decision | Guard |
|---|---|---|---|
| 8 | Run pipeline | `bootstrap.py`, `fetch_sources.py`, `extract_facts.py`, `explore.py`, `pipeline.py build\|docs\|ship` | Each prints one `SUMMARY` JSON line and exits non-zero on a gate failure, so a silent partial pass cannot happen. |
| 9 | Validation repair | `pipeline.py build` never rewrites `analysis.json` from recalculated values on its own | It prints the diff and stops. A modelling error must not become a PASS. |
| 10 | Assumption explorer | `explore.py` replicates the DCF formula chain for sweeps | It must match the workbook DCF to within one cent on the chosen case; a parity test against `validate_model.py` runs in CI. |
| 11 | Setup | `bootstrap.py` checks and reports; it installs only on explicit `--install` | The capability report lists every dependency, its version, and LibreOffice and browser availability. |
| 12 | Speed claim | 45-60 minutes stays a hypothesis until measured | A timing baseline on the NVDA run is recorded before any document repeats the number. |

Existing scripts keep their flags; `extract_pdf.py` remains the tool for a user-supplied PDF and for IDX statement rebuilding. Docs (SKILL.md fast path, README, CHANGELOG, a new `references/batch-pipeline.md`) follow the implementation and are written against the real flags, not the plan.

## Build notes 2026-12-18 (implementation record; no locked decision reversed)

| Topic | What was built |
|---|---|
| Recalculation cascade | LibreOffice headless when present → pure-Python `formulas` fallback → explicit `recalculated: false` / error status in `.calc.json`. In the build environment LibreOffice was absent; the `formulas` fallback recalculated all 1,759 populated cells with 0 error cells in about 8 s. `validate_model.py` recalculates automatically when no cached `.calc.json` is supplied. |
| IDX extraction | Two layers: `scripts/extract_pdf.py` (PyMuPDF + pdfplumber + hybrid RapidOCR cascade, per-page coverage accounting, manifest `lorn.pdf-extract/2.0`, exit 3 on any unaccounted page) and `scripts/idx_layout.py` (word-geometry statement row rebuilder: label / note / value rows from right-aligned money columns, wrapped-label handling, raw text retained verbatim, word-completeness gate, exit 3 on gate failure or scanned pages). Synthetic IDX fixture: 4 pages, 1 OCR page, 100% coverage, language `id`. |
| PDF rendering | Markdown → styled HTML → PDF via headless Chrome, falling back to Edge (`LORN_BROWSER` overrides). WeasyPrint is not required. Tables are kept unsplit; `<div class="pagebreak"></div>` forces a break. |
| `analysis.json` schema | Version 1.0. `history.segments.names` maxItems changed 4 → 3 to match the three segment rows on the Revenue tab. `peers` minimum 1 item. `run.mode` includes all six modes; `run.recalculated` boolean. |
| DCF sensitivity grids | Grid 1 (WACC × g), Grid 2 (WACC × exit multiple), Grid 3 (g × exit multiple), 5×5, all live formulas. Verified after recalculation: all three centre cells equal the base DCF value; WACC +100 bp / g at base gives the same value in Grid 1 and Grid 2 (48.93 in the example); WACC −100 bp = 57.09, +100 bp = 47.93 on the base-g column. No grid formula bug existed; an earlier suspicion came from reading the g+50 bp column as the centre column. |
| Rating and target | Fixed thresholds BUY ≥ +15% probability-weighted upside, SELL ≤ −10%, HOLD otherwise. The target is the probability-weighted average of the three scenario values. Fixed disclaimer: "Research and educational analysis only — not investment advice." |
| Worked example | `examples/acme/Lorn_ACME_20261218/` is entirely synthetic: 3 historical years FY2022–FY2024, 5 forecast years FY2025E–FY2029E, 5 peers. Recalculated: WACC 9.56%, DCF Base 53.37, Bear/Base/Bull 37.02/53.37/72.28, target 54.01, upside +92.9%, rating BUY, comps cross-check 46.50. Balance assertions, `validate_model.py`, `check_outputs.py` and all tests pass. `examples/acme/update/` holds a synthetic second run (date 2027-03-31, price 31.50, beta 1.15, lower growth and margin drivers) and the generated update note (target 54.01 → 52.17, BUY → BUY). |
| Gates and checks | `check_outputs.py` enforces required files, PDF magic bytes, required sections/keywords, no placeholders, banned promotional phrases, target/rating/price/DCF traceability, 7 charts, non-empty `sources/`. `lint_skill.py` enforces SKILL.md ≤ 500 lines, portable frontmatter, no Claude-only slash/MCP/Office JS syntax, required files and resolving relative links. |
| Tests | `python -m pytest tests -q` → 28 passed (IDX word-geometry, extraction coverage, build → recalc → validate, corrupted-cache rejection, auto-recalc, update diff, output checker, lint, PDF render). |
| Not changed | The three source skill folders remain read-only and untouched. No paid connector, MCP server, slash command or Office JS is used. |

## Batch fast path (implemented 2026-12-19)

Implementation notes for the Option C decision above; the frozen interface is `docs/pipeline-contract.md` (commit `a454c5a`).

| # | Topic | Decision | Consequence |
|---|---|---|---|
| Batch scripts | Five scripts plus private `scripts/_step.py`, stdlib-only at import time; each prints one `@@lorn-step {"contract":"lorn.step/1",...}` marker as the last stdout line, human log to stderr; exit 0 ok / 2 bad input / 3 gate failed / 4 partial. | A caller reads one line; failed gates (3) and partial results (4) are never merged into a pass. |
| Sources fetch | `fetch_sources.py` is a deliberate exception to "scripts make no network calls": it downloads only the URLs in the run's `sources.yaml`. Contact UA default `LornEquityResearch/1.0 research@lorn.example` (`LORN_USER_AGENT` overrides), 10 req/s per host, 429/503 backoff, HTTP 304 treated as unchanged. | One polite client shared by all steps. Re-running over unchanged files downloads nothing: the cache key covers URL + SHA-256, and derived text is keyed on the file hash plus `EXTRACTOR_VERSION` (1.1). |
| `sources/index.json` | Written only by `fetch_sources.py`. Implementation wraps the records: `{"extractor_version", "checked_at", "sources": [{id, url, ...}]}`; readers also accept the contract's bare list. `boundary_pages` counts explicit `<hr>` page breaks, `reextracted` counts per-run re-extractions. | Deviation from the contract's bare-list sketch; documented in `references/batch-pipeline.md`. |
| Page splits | A PDF/HTML split is trusted only where the printed page number is found in the page text; fewer than 80 % verified pages ends `partial` (exit 4). | Unverified page numbers are never used as citations. |
| Facts extraction | `analysis.json` declared values are the truth; XBRL is a verification layer. `method` is `xbrl`, `xbrl-aggregate`, `analysis`, `xbrl-mismatch` or `unverified`. A model aggregate equal to the sum of separately reported XBRL lines is tagged `xbrl-aggregate` and checked component by component on the cited page; a missing component is an advisory Warning, never a gate failure. | XBRL disagreement with the declared value is a Warning, not a failure. Gate failures (Critical, exit 3, stale outputs deleted): missing page citation, or a spot-check figure not found on its cited page. The 10-figure sample is fixed before pages are read: the most recent period with page text for each directly reported, non-composite, non-carried, non-nil line item. Critical findings are repeated in the marker `warnings`. |
| Explore parity | `explore.py` reads assumptions only from `analysis.json` (no defaults) and replicates WACC, DCF, scenarios, target and grid centre cells. Any difference over 0.01 per share exits 3 and writes no `--json-out`. | Successful NVDA regression: max diff 0.00 against `Lorn_NVDA_Model_20261219.calc.json`; ACME: exact. |
| Solver `no_solution` | If the value never crosses the target inside the explored domain, the solver reports `solve_status: "no_solution"`, adds a marker warning and the run still exits 0. | The grid/parity part of the call was valid; callers that need a solution must read `counts.solve_status`, not only the exit code. |
| Pipeline build | `pipeline.py build` builds (unless `--no-rebuild`), recalculates and validates every declared valuation field. A mismatch prints a field-level diff and exits 3; `analysis.json` is never modified; the suggestion table goes to `.lorn/build-diff.json`. | No auto-patching of declared values. |
| Pipeline docs | Text lint (banned phrases, placeholders, required sections, target/rating/price traceability) runs before any chart or PDF is written; Critical → exit 3 with nothing written. Then charts, sequential PDF renders (never parallel), page counts, `check_outputs.py`. Missing browser → exit 4, existing PDFs untouched. | The rating check is a whole-word match in both the lint and `check_outputs.py` ("buyback" is not BUY). |
| Pipeline ship | Copies the bundle (excluding `.lorn/`, temporary files) to `~/Downloads/<run>` or `--to DEST`, refuses a non-empty destination without `--force` and an overlapping destination, then runs `check_outputs.py` on the copy. | The check is always against the shipped copy, not the source. |
| Bundle seal | `pipeline.py docs` writes `bundle_manifest.json` (`lorn.bundle/1`, generator version `1`) after the renders and before the check, and removes it if the check fails. The checker is strict by default: no seal, a corrupt seal, a fingerprint mismatch or any unsealed, changed or missing deliverable is Critical. The file map is root `*.md`/`*.pdf`/`*.xlsx` plus `charts/`; `.calc.json` bytes, `.lorn/`, `__pycache__` and `*.recalc.xlsx` are excluded (the calc values are in the fingerprint). | A committed chart, report or PDF can no longer drift from `analysis.json` and the recalculated workbook without the check failing. `--lint-only`, `--dry-run` and `--no-render` never seal. A hash proves provenance, not visual quality, so the charts are still read by eye. |
| Speed claim | Confirmed: the prior manual flow was measured at about 138 minutes and roughly 90 tool calls for one run. No wall-clock promise is made for the batch path until it is timed across several real runs. | The "45-60 minutes" figure from the plan stays a hypothesis; it is not repeated in user-facing docs. |

## Changing a decision

A new decision or a reversal is written here with a date and a one-line reason before tasks in the plan change.
