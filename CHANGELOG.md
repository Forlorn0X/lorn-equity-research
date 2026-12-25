# Changelog

All notable changes to the Lorn Equity Research skill. Format follows Keep a Changelog; versions follow SemVer.

## [Unreleased]

### Added

- Bundle seal: `pipeline.py docs` writes `bundle_manifest.json` (schema `lorn.bundle/1`): a source fingerprint (SHA-256 over `analysis.json`, the recalculated `values`, and `scripts/build_charts.py`, `scripts/render_pdf.py`, `requirements.txt`) plus the SHA-256 and size of every deliverable. `check_outputs.py` verifies it, so a changed source value, a generator edit, an edited, deleted or added chart, report or PDF, or an incomplete seven-chart pack now fails with the repair command `python scripts/pipeline.py docs <RUN_DIR>`. Both example bundles were regenerated and re-sealed.
- `tests/test_ci_guards.py`: each script's command-line entry point must answer `--help`, and the CI workflow must keep its gates (lint, tests, output check, model validation) and both Linux and Windows runners. A dropped check now fails CI instead of passing silently.
- README: a note on what CI runs and what the new guard covers.
- README rebuilt around four illustrations in `docs/assets/readme/` (hero, IDX extraction, valuation, deliverables): a showcase with the NVDA run, an IDX extraction example and the output bundle, a six-phase table with the gate for each phase, a real-run numbers table, and shorter sections for start, analysis scope, extras, docs and FAQ. Every figure quoted is taken from `examples/nvda/Lorn_NVDA_20261219/analysis.json`.
- README: the "How it works" Mermaid flowchart is replaced by `docs/assets/readme/lorn-workflow.gif`, a 14-second animated walkthrough of the six gated phases ending on the NVDA run. The full diagram remains in `docs/workflow.md`.
- README: the credits line names the three source skills and all seven finance repositories again, so a reader sees them without opening `NOTICE.md`, which was never changed.
- Batch fast path (opt-in), built to the frozen contract in `docs/pipeline-contract.md`: `scripts/bootstrap.py` (capability report; installs only with `--install`), `scripts/fetch_sources.py` (concurrent polite downloads, SHA-256 skip on rerun, HTML to text, page splits verified against printed page numbers, `sources/index.json`), `scripts/extract_facts.py` (`facts.csv` with page citations and `quotes.json` verbatim passages; XBRL verification layer with aggregate rows checked component by component; 10-figure spot-check gate), `scripts/explore.py` (Python replica of the workbook DCF with a one-cent parity gate, assumption grids, solver for the input that makes value equal price), `scripts/pipeline.py build|docs|ship` (field-level tie-out diff with no auto-patch; text lint before any chart or PDF; ship re-checks the copy). All five print one `@@lorn-step` marker on stdout (exit 0 ok, 2 bad input, 3 gate failed, 4 partial) and share `scripts/_step.py`. Documented in `references/batch-pipeline.md`; `SKILL.md` / README route to it only when the user opts in.
- Tests: `tests/test_step.py`, `tests/test_bootstrap.py`, `tests/test_fetch_sources.py`, `tests/test_extract_facts.py`, `tests/test_explore.py`, `tests/test_pipeline.py`.
- Four core sub-skills indexed in `references/core-subskills.md`, registered by two rows in the router: `lorn-factor-eval` (IC, RankIC, ICIR, decay, backtest hygiene, append-only experiment log), `lorn-data-versioning` (SHA-256 input snapshot, run manifest, `--verify` tamper check), the peer screen upgrade (`scripts/peer_screen.py`, data-driven tiers), and `lorn-risk-analytics` (documented stub with its trigger). Each built sub-skill exists as a sibling folder and as `subskills/<name>/`.
- `scripts/peer_screen.py` and its reference rewrite: refuses mixed currencies without a dated FX table, flags periods beyond 45 days, never imputes, and gives every peer a tier and a reason.
- Optional `build_model.py --snapshot`: writes a snapshot id and run manifest after a build. Off by default; the workbook bytes without the flag are unchanged.
- `NOTICE.md`: verified licence lines for the seven finance repositories the sub-skills drew on. No code is vendored.
- `docs/workflow.md`: the whole workflow in one place, with a Mermaid diagram: how the skill collects information, processes it, analyses the numbers and prints the results.
- `scripts/render_pdf.py` draws fenced `mermaid` flowchart blocks as inline SVG, so a diagram in a Markdown report prints inside the PDF with no JavaScript, network access or extra fonts. Supported: `flowchart`/`graph` with `LR`, `RL`, `TD`, `TB`; node shapes `[]`, `()`, `(( ))`, `{}`; labelled edges.

### Changed

- `scripts/check_outputs.py` is now a freshness gate, not only a presence check. Existing bundles without a seal fail until re-sealed once with `pipeline.py docs`.
- Chart 04 (scenario valuation) puts the Current and Target values in a legend below the axes, so the label can no longer overlap a bar label.
- PDF layout is now black and white. The cover band, headings, table headers and rules use black, white and grey instead of the navy palette.
- README: starts with a workflow diagram and adds four plain sections (what it is, what it means, what it is used for, benefits). The market wording is general: US, China, Indonesia and other listed markets, not IDX only.
- `SKILL.md`: adds a routing diagram and the exchange-agnostic description; both point to `docs/workflow.md`.
- Executive summary: the report standard now asks for a detailed but short summary with plain labels, a gloss for each acronym, and no new number.
- `scripts/check_outputs.py` and the `pipeline.py docs` text lint match the declared rating as a whole word, so "buyback" can no longer satisfy a BUY traceability check. The text lint also checks the declared rating and price target before rendering instead of after.
- `SKILL.md`: the quick-start render loop calls `render_pdf.py` one file at a time (parallel browser launches are not supported); the batch fast path is opt-in beside the step-by-step phases.
- README and the five install guides now lead with a one-line prompt to paste into your agent ("Clone this skill into your skills folder as lorn-equity-research, then read its SKILL.md and get it ready to use: https://github.com/Forlorn0X/lorn-equity-research.git"). The per-agent table and each guide's clone command stay as the manual fallback. Guides now say `pip install -r requirements.txt` instead of listing a partial core set, and the Codex guide notes that the opt-in `fetch_sources.py` is the only script that uses the network.

## [1.0.1] - 2026-12-18

Post-review fixes found in the final check before publishing.

### Fixed

- `scripts/recalc.py`: the `.calc.json` cache stored absolute paths (`xlsx`, `calc_json`). It now stores file names only, so no local build path leaks into committed output.
- `scripts/validate_model.py`: a missing declared tie-out value (DCF, scenario values, target, comps) silently skipped validation; it is now a Critical finding. Fewer than three scenarios no longer raises `IndexError`.
- `scripts/build_charts.py`: without a recalculated workbook the target EV/EBITDA could be plotted as 0.0x. It is now computed from the workbook EV and EBITDA, or the chart says the multiple is unavailable. Valuation-summary labels no longer overlap the title or each other.
- `scripts/render_pdf.py`: if the browser run failed while an older PDF sat at the output path, render reported success with the stale file. Any existing PDF is removed before rendering.
- `scripts/check_outputs.py`: `valuation: null` or `sources: null` raised instead of producing a finding.
- `DECISIONS.md`: local build paths removed; the README was rewritten for GitHub.

### Added

- `tests/test_regressions.py`: five tests that pin each fix above.

## [1.0.0] — 2026-12-18

First complete release.

### Added

- `SKILL.md` router: six-phase workflow with hard gates, five lighter modes (`update`, `brief-only`, `digest-only`, `model-only`, `step-by-step`), US + IDX coverage, fixed rating convention, sector pack routing, portability rules.
- `scripts/extract_pdf.py`: full-fidelity PDF evidence extractor (schema `lorn.pdf-extract/2.0`). PyMuPDF + pdfplumber text layer and tables, hybrid RapidOCR (missing text layer and image-heavy pages), optional page rendering, per-page coverage accounting, manifest with coverage percentage and exit code 3 on any unaccounted page.
- `scripts/idx_layout.py`: IDX word-geometry statement row rebuilder for borderless financial tables; rebuilds label/note/value rows from word coordinates, keeps the raw text layer, and proves completeness by word count (exit 3 on failure). Addresses the failure mode where generic table finders merge IDX statement rows.
- `scripts/build_model.py`: `analysis.json` → 12-tab Excel workbook with live formulas throughout the forecast columns, styled inputs with source comments, cross-sheet links, 20-row Checks tab (master `Checks!B5`), DCF with Gordon/exit blended terminal value and three 5×5 sensitivity grids, comps with quartile statistics and implied values, three scenario blocks and probability-weighted target/rating.
- `scripts/recalc.py`: recalculation cascade — LibreOffice headless when installed, pure-Python `formulas` fallback, otherwise explicit skipped/error status; dumps a `.calc.json` cache with error-cell detection.
- `scripts/validate_model.py`: structure, forecast-formula integrity, input styling/comments, checks, error cells, and tie-outs of DCF, scenarios, target, rating, comps and WACC to `analysis.json`.
- `scripts/build_charts.py`: seven-chart PNG pack plus `index.json` (revenue, margins, unlevered FCF, scenario values, comps EV/EBITDA, DCF sensitivity heat map, valuation football field).
- `scripts/render_pdf.py`: Markdown → styled HTML → PDF via headless Chrome/Edge, with tables, callouts and embedded charts.
- `scripts/update_run.py`: diffs two `analysis.json` runs (rating, target, price, WACC, scenarios, drivers, peers, gaps) and writes the update note.
- `scripts/check_outputs.py`: bundle check — required files, PDF validity, required sections, placeholders, banned promotional phrases, valuation traceability, charts and sources.
- `scripts/lint_skill.py`: portability and completeness lint for the skill itself.
- `references/`: data sourcing (incl. IDX guide and Indonesian glossary), analysis lenses, financial model spec, valuation methods, report/brief/digest/update standards, peer screen starter, risk and compliance, sector packs (banks, insurers, REITs), install notes for Claude Code, Codex, OpenCode, Hermes, Antigravity.
- `assets/templates/`: detailed report, plain brief, filing digest, update note, example assumptions JSON, IDX company example JSON.
- `examples/acme/`: complete synthetic end-to-end worked example (analysis.json, recalculated workbook, Markdown + PDF reports, charts, source extracts) and a synthetic update example.
- `tests/`: pytest suite covering extraction, IDX layout rebuilding, model build/validate, update diff, output checks, lint and renderer helpers, with synthetic fixtures.

### Changed from the source skills

- Single fixed schema (`analysis.json`) owns all numbers; documents and workbook derive from it.
- One request runs all phases to completion; hard gates stop only on failure.
- IDX extraction is a multi-engine cascade with coverage accounting and a separate word-geometry rebuilder, instead of a single PDF text dump.
- Excel recalculation falls back to a pure-Python engine when LibreOffice is absent, and records its status instead of assuming success.
- Rating and target are mandatory outputs under a fixed rule (BUY ≥ +15% probability-weighted upside, SELL ≤ −10%, else HOLD).
- Added update mode, chart pack, sector packs and peer-screen starter.

### Known limitations

- Generic model layout is built for non-financial corporates; banks, insurers and REITs use sector frameworks in the report and are not fully modelled inside the generic tabs.
- OCR quality depends on scan resolution; low-quality scans are flagged for manual review rather than corrected automatically.
- PDF rendering requires Chrome or Edge on the machine; without a browser the Markdown deliverables remain complete.
