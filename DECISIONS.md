# Lorn Equity Research: Decisions

Project: Lorn Equity Research, a portable equity research Agent Skill.
Plan: `LORN_EQUITY_RESEARCH_IMPLEMENTATION_PLAN.md` (v1.1), kept with the project notes outside this package
Owner of this record: Forge. Sub-agents read this before starting any task.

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

## Changing a decision

A new decision or a reversal is written here with a date and a one-line reason before tasks in the plan change.
