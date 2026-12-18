# Changelog

All notable changes to the Lorn Equity Research skill. Format follows Keep a Changelog; versions follow SemVer.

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
