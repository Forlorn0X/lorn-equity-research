---
name: lorn-equity-research
description: Institutional-grade equity research for listed companies in any market (US SEC filings, Chinese A-share and HK filings, Indonesia Stock Exchange (IDX) filings, and others). Builds a live Excel model (3-statement, WACC, DCF, comps, scenarios, checks), a detailed report, a plain-language brief, a filing digest, charts and analysis.json in English, with a rating and probability-weighted price target. Use for initiating coverage, updating a prior run, screening peers, extracting PDF filings, or producing an investment committee pack.
license: MIT
---

# Lorn Equity Research

One skill, one pipeline: filings in, a defensible rating out. It works for listed issuers in any market: US filers (10-K/10-Q, SEC XBRL, IR decks), Chinese A-share and HK filers, Indonesian issuers (IDX annual reports, *laporan keuangan*, scan-heavy PDFs), and others. It never invents a number.

## How it works

```mermaid
flowchart LR
    A["Source documents"] --> B["Router reads the request"]
    B --> C{"Task type?"}
    C -->|"Modelling pipeline"| D["Six phases: intake, extract, read,<br/>build, value, write"]
    C -->|"Factor or signal question"| E["Sub-skill: lorn-factor-eval"]
    C -->|"Reproduce a run"| F["Sub-skill: lorn-data-versioning"]
    C -->|"Peer comparison"| G["Peer screen script"]
    D --> H["analysis.json + Excel model"]
    H --> I["Reports, charts, black-and-white PDFs"]
    E --> J["Factor verdict + experiment log"]
    F --> K["Snapshot id + run manifest"]
    G --> L["Ranked peer table"]
    I --> M["check_outputs.py gate"]
    L --> M
```

The router decides the route first. The six-phase pipeline is the default. A sub-skill loads only when its trigger matches. The longer explanation, with how it collects, processes, analyses and prints, is in [docs/workflow.md](docs/workflow.md).

**Deliverables** for a run in `lorn-output/<TICKER>/<YYYY-MM-DD>/`:

| File | What it is |
|---|---|
| `analysis.json` | Single source of truth: company, sources, 3-year history, drivers, peers, valuation, gaps |
| `Lorn_<TICKER>_Model_<YYYYMMDD>.xlsx` | 12-tab live model: Cover, Assumptions, Revenue, IS, BS, CF, WACC, DCF, Comps, Scenarios, Checks, Charts |
| `Lorn_<TICKER>_Detailed_Report_<date>.md` / `.pdf` | Full research report with thesis, evidence, valuation, risks |
| `Lorn_<TICKER>_Plain_Brief_<date>.md` / `.pdf` | One-to-three page plain-language brief for a general reader |
| `Lorn_<TICKER>_Filing_Digest_<date>.md` / `.pdf` | What the filing says, what it hides, what to ask next |
| `Lorn_<TICKER>_Update_<date>.md` / `.pdf` | Update mode only: diff against the prior run |
| `charts/*.png` + `index.json` | Seven-chart pack embedded in the reports |
| `sources/` | Originals or extracts plus `extract/` output; never edited |

Everything is written in **English**. The rating convention is fixed: **BUY** if probability-weighted upside is at least +15%, **SELL** at −10% or below, otherwise **HOLD**. This is research framing, not advice and not position sizing.

## Choose a mode

| Mode | Use it when | Stops after |
|---|---|---|
| `full` (default) | New coverage or a complete refresh | All six phases, all gates |
| `update` | A new filing, price or estimate set for an existing ticker | Diff note + rebuilt model + refreshed reports |
| `brief-only` | The model and `analysis.json` already exist | Plain brief |
| `digest-only` | Only a filing needs reading | Filing digest |
| `model-only` | Only the workbook is wanted | Excel + validation |
| `step-by-step` | The user wants to review each phase | Every phase, waiting for approval |

If the user does not name a mode, run `full` to completion. Do not stop to ask for permission between phases unless a **hard gate** fails (below).

**Fast path (opt-in):** when the user asks for the batch/fast pipeline, use the
five idempotent scripts in [references/batch-pipeline.md](references/batch-pipeline.md)
(`bootstrap.py`, `fetch_sources.py`, `extract_facts.py`, `explore.py`,
`pipeline.py build|docs|ship`). Each prints one `@@lorn-step {...}` marker line;
read `status` (exit 0 ok, 2 bad input, 3 gate failed, 4 partial). They never edit
`analysis.json`. Without an explicit opt-in the phases below stay the default.

## Quick start

```bash
# 1. Extract a filing (works for any market's PDF: US, China, Indonesia)
python scripts/extract_pdf.py "sources/AR2024.pdf" --out "sources/extract/AR2024"
# IDX statements without ruling lines: rebuild rows from word geometry
python scripts/idx_layout.py "sources/AR2024.pdf" --out "sources/extract/AR2024_idxlayout"

# 2. After writing analysis.json (schema in assets/schema/analysis.schema.json):
python scripts/build_model.py analysis.json --out .
python scripts/recalc.py Lorn_BBCA_Model_20261218.xlsx
python scripts/validate_model.py analysis.json Lorn_BBCA_Model_20261218.xlsx
python scripts/build_charts.py analysis.json --out charts
for f in *.md; do python scripts/render_pdf.py "$f"; done   # one file at a time; never in parallel
python scripts/pipeline.py docs .                          # lint, charts, PDFs, seal (bundle_manifest.json), check
python scripts/check_outputs.py .                          # re-check a sealed bundle
python scripts/lint_skill.py            # only when editing the skill itself
```

The scripts are plain Python 3.10+ and use `openpyxl`, `pdfplumber`, `PyMuPDF`, `matplotlib`, `markdown`, and optionally `formulas` and RapidOCR. LibreOffice is used for recalculation if installed; otherwise the pure-Python fallback runs, and if neither works the run records `recalculated: false` rather than pretending.

## Phase 0 — Intake and market detection

1. Identify **ticker, exchange, fiscal year end, reporting currency and units** before anything else. IDX tickers are four letters (`BBCA`, `TLKM`, `ASII`); file names drop the `.JK` suffix used by data vendors.
2. Detect the market from the user's files and the listing: `exchange: "US"` or `"IDX"`. Never mix currencies, units or accounting conventions in one model.
3. Record every source with an ID (`S1`, `S2`, …), kind, title, language, fiscal year, date, locator, pages used and retrieval date. Store originals in `sources/` untouched.
4. Apply the **source ladder** strictly: user files → official filings and company IR → public market data → optional connectors. A lower rung never overrides a higher one. Missing data becomes a `gaps[]` entry, never a guess.
5. For IDX, confirm the unit label (*dalam jutaan Rupiah* = millions of rupiah; *dalam ribuan* = thousands). A 1,000x unit error is the most common IDX failure.

**Gate 0:** ticker, exchange, currency, units, fiscal year end and at least one primary source are all recorded. Otherwise stop and ask for the missing item.

## Phase 1 — Extract the filing

Use `scripts/extract_pdf.py` for every PDF, especially IDX annual reports. It runs a cascade rather than a single parser:

- **Text layer** via PyMuPDF blocks plus pdfplumber layout text; tables from PyMuPDF `find_tables` and pdfplumber, de-duplicated and exported as CSV.
- **Hybrid OCR** (default `--ocr hybrid`): pages with no usable text layer are OCR'd, and image-heavy pages (`image_area_ratio >= 0.35`) are OCR'd even when a thin text layer exists — this catches scanned statements bound into otherwise digital reports.
- **Rendering**: every page can be rendered to PNG (`--render auto`) for visual verification of tables and footnotes.
- **Coverage accounting**: each page gets a status (`text_layer`, `ocr`, `blank`, `image_only`, `unaccounted`). The manifest reports counts and `coverage_percent`. If any page is unaccounted the script exits **3**; treat that as a hard stop, inspect the pages, and only then continue.
- Language detection records `id` or `en`; Indonesian terms are mapped in `references/glossary-id.md`.

**For IDX statements specifically:** bank and corporate statements on IDX are native PDFs whose tables have almost no ruling lines, so generic table finders miss them or merge two rows into one cell. After `extract_pdf.py` (or alongside it), run `scripts/idx_layout.py` on the statement pages. It reads the text layer word by word, keeps coordinates, and rebuilds `label | note | value` rows by right-aligned money columns, handling wrapped labels and BCA-style note references. It never replaces the raw text: every page keeps its verbatim text, and a completeness gate counts text-layer words against words captured in rows (`PASS`/`FAIL`; exit 3 on failure or scanned pages). OCR'd pages are reported as `scanned_pages` for the OCR pass, not silently dropped.

**Rules**

- Read the primary statements first, then the notes, then MD&A. Never take a number from a news article when the filing has it.
- Tie every historical figure to a page or table. `analysis.json` citations use `{"source": "S1", "page": "84"}` (or a table id).
- If a page is illegible, record it as a gap; do not interpolate.
- Keep the extraction folder: `manifest.json`, `document.md`, `pages/page_XXXX.json`, `tables/*.csv`, `layout/`, `pages_png/`.

**Gate 1:** all pages accounted for, statements extracted, units confirmed, and a citation exists for every historical line used in the model. If coverage < 100%, stop and report which pages are missing.

## Phase 2 — Read the business

Produce the qualitative core in `analysis.json.analysis`, each claim tied to evidence:

- **Business model:** what is sold, to whom, how recurring, segment mix.
- **Moat and industry:** switching costs, scale, regulation, competition; say when evidence is only management's claim.
- **Earnings quality:** cash conversion, accruals, receivables/inventory versus revenue, one-offs, tax rate, goodwill.
- **Reporting quality:** changes in estimates, related-party items, auditor language, segment opacity, unusual adjustments.
- **Management and capital allocation:** dividends, buybacks, capex, debt, acquisitions, incentives if disclosed.
- **ESG:** only material issues with evidence; note assurance status.
- **Risks:** company, financial, accounting, ESG, valuation; severity and evidence.
- **Thesis:** bull, base, bear in one paragraph each; state the variant view versus the market.

Use the lenses in `references/analysis-lenses.md`. For banks, insurers and REITs, switch to the sector pack before choosing metrics — a generic FCF DCF is the wrong tool for a bank.

## Phase 3 — Build the model

Write `analysis.json` first, then build the workbook from it. The schema is fixed; the layout is specified row by row in `references/financial-model-spec.md`.

- **Three historical years** (columns C–E) and **five forecast years** (F–J). Forecast cells are formulas, never hard-coded outputs.
- Blue inputs (`#0000CC`) carry a source comment; black cells are same-sheet formulas; green (`#008000`) cells link across sheets. Navy section headers, pale-blue column headers, `#BDD7EE` check cells.
- The model must include a full balance sheet and cash flow, a WACC build, a DCF with three sensitivity grids, a comps tab with peer statistics and implied values, three scenario blocks with a probability-weighted target, and a Checks tab.
- The Checks tab is the contract: balance sheet balances in all eight periods, cash ties, net income ties, retained earnings rolls, cash-flow sums, driver ties, WACC and terminal weights, WACC > g, scenario probabilities and ordering, Base scenario = DCF, all sensitivity centres = base, positive share counts, numeric outputs. `Checks!B5` must be TRUE.
- Recalculate and validate with `scripts/recalc.py` and `scripts/validate_model.py`. A model that has not been recalculated is **not** a finished model.

**Gate 2:** zero error cells, all checks TRUE, and the recalculated DCF, scenarios, target, rating and comps values match `analysis.json` within one cent.

## Phase 4 — Value

Primary method: **probability-weighted scenario DCF** with a blended terminal value (Gordon growth and exit multiple). Cross-check with peer multiples; use sector-specific methods where the pack requires them (P/TBV and ROTE for banks, P/B and ROE for insurers, P/FFO and NAV for REITs).

- Build WACC from CAPM with market-value weights and an after-tax cost of debt. Record every input and its date.
- Show the sensitivity grids (WACC × g, WACC × exit multiple, g × exit multiple) and the terminal-value share of EV.
- Keep scenario deltas explicit and economically ordered: Bull > Base > Bear. Probabilities sum to 100%.
- The target is the probability-weighted average of the three per-share values. Do not round the target to a convenient number.
- If DCF and comps disagree by more than about 25%, explain why (returns on capital, growth, accounting) rather than averaging blindly.

**Gate 3:** valuation inputs trace to sources; scenarios are internally consistent; the rating follows the fixed thresholds; the workbook and `analysis.json` agree.

## Phase 5 — Write the deliverables

Use the standards and templates:

- `references/report-standard.md` + `assets/templates/report.md` — detailed report.
- `references/brief-standard.md` + `assets/templates/brief.md` — plain brief.
- `references/filing-digest-standard.md` + `assets/templates/filing-digest.md` — filing digest.
- `references/update-standard.md` + `assets/templates/update-note.md` — update note.

Every document opens with a band containing ticker, exchange, date, rating and target. Every factual claim has a source or is labelled an estimate. Tables carry units. Charts come from `charts/` and match the model. End with the fixed disclaimer: research and educational analysis, not investment advice.

**Tone:** direct, specific, verifiable. No promotional language, no adjectives doing the work of evidence, no invented precision. If the data support only a range, give a range.

**Gate 4:** required sections present, no placeholders, no banned phrases, PDFs valid, target/rating/current price appear verbatim, and `check_outputs.py` passes on a bundle sealed by `pipeline.py docs` (`bundle_manifest.json` matches the current analysis.json, the recalculated values and the generator files, and every deliverable hash matches its seal).

## Phase 6 — Package and report

1. Confirm the bundle layout and file names exactly (see the table at the top).
2. Run `pipeline.py docs` (it seals the bundle) and `check_outputs.py`, and keep their reports with the run.
3. Summarise for the user: rating, target, current price, upside, the three scenario values, the two or three evidence points that drive the call, the main risk, data gaps, and where the files are.
4. In `update` mode, also run `update_run.py prior/analysis.json new/analysis.json` and include the diff note.

## Update mode

1. Keep the prior run intact. Create a new dated folder.
2. Refresh price, share count, net debt and the drivers that the new filing actually changes. Do not rewrite history unless it was restated.
3. Rebuild, recalculate and validate. Then diff the two `analysis.json` files and write the update note: what changed, the valuation bridge, driver changes, peer changes, gaps opened/closed, and what to re-read.
4. If the rating changes, say which input or price move caused it. Never let the target drift without a stated reason.

## IDX specifics

- Filings are often scanned, bilingual or Indonesian-only. Use hybrid OCR and check the rendered page for any table the parser flags.
- Units: *dalam jutaan Rupiah* (millions), *dalam ribuan Rupiah* (thousands). State the unit in every table.
- Fiscal year is usually the calendar year; some issuers differ — verify.
- Common captions: *pendapatan* (revenue), *beban pokok penjualan* (cost of revenue), *laba bruto* (gross profit), *laba usaha* (operating profit), *laba bersih* (net income), *ekuitas* (equity), *arus kas operasi* (operating cash flow), *utang bank* (bank debt). Full glossary in `references/glossary-id.md`.
- Market data: IDX prices are in rupiah; Yahoo-style tickers use `.JK`. Record the source and timestamp. Never convert rupiah to dollars inside the model without a dated FX source; keep reporting currency and note the FX assumption separately.
- Sector packs matter more on IDX: banks and insurers dominate, and their statements do not fit the generic model. Use the pack's metrics and say so in the report.

## Sector packs

Read the relevant pack before Phase 2 and follow its metric set and valuation method:

- `references/sector-packs/banks.md` — P/TBV, ROTE, NIM, cost of risk, capital ratios, loan mix.
- `references/sector-packs/insurers.md` — P/B, ROE, combined ratio, solvency, reserve development.
- `references/sector-packs/reits.md` — P/FFO, NAV, occupancy, same-store NOI, cap rates, gearing.

If the company is a conglomerate or a hybrid, use the closest pack for the core and disclose the mismatch. Do not force a bank into an unlevered FCF DCF.

## Non-negotiables

1. **No fabricated data.** Missing means missing; record a gap.
2. **Every number traceable.** Source ID and page/table, or an explicit estimate label.
3. **Forecasts are formulas.** No hard-coded forecast outputs in the workbook.
4. **The balance sheet balances and cash ties** in every period.
5. **The workbook is recalculated** before it is called finished.
6. **The rating follows the fixed thresholds**; no discretion without disclosure.
7. **English deliverables**, even when the source is Indonesian.
8. **Originals are read-only.** Never edit a filing or a prior run.
9. **The disclaimer is fixed** and appears in every PDF.
10. **The model and the documents agree.** If they do not, the model wins and the document is fixed.

## Quality bar

A run is finished when a sceptical reader can: find the source for any historical figure; change a driver and watch the statements, DCF, scenarios and checks update; reproduce the target from the three scenario values and probabilities; see why the rating follows; and list the data gaps without reading between the lines. If any of those fails, the run is not finished.

## File map

```
SKILL.md                     this router
README.md                    install and quick start
NOTICE.md                    attribution for the source skills
DECISIONS.md                 locked design decisions
docs/workflow.md             how the skill collects, processes, analyses and prints
assets/schema/               analysis.json schema
assets/templates/            report, brief, digest, update, example JSON
references/                  sourcing, IDX, lenses, model spec, valuation, standards, packs, install
scripts/                     extract, idx_layout, model, recalc, validate, charts, PDF, checks, update, lint; batch steps: bootstrap, fetch_sources, extract_facts, explore, pipeline (+ private _step)
tests/                       fixtures and pytest suite
examples/acme/               synthetic end-to-end worked example
```

## Reference index

Read the reference that matches the phase before doing the work; do not load all of them at once.

| When | Read |
|---|---|
| Sourcing, citations, units, missing data | [data-sourcing.md](references/data-sourcing.md) |
| Any IDX issuer or scanned filing | [data-sourcing-idx.md](references/data-sourcing-idx.md), [glossary-id.md](references/glossary-id.md) |
| Phase 2 analysis and red flags | [analysis-lenses.md](references/analysis-lenses.md) |
| Building or changing the workbook | [financial-model-spec.md](references/financial-model-spec.md) |
| Valuation method, rating rule | [valuation-methods.md](references/valuation-methods.md) |
| Writing documents | [report-standard.md](references/report-standard.md), [brief-standard.md](references/brief-standard.md), [filing-digest-standard.md](references/filing-digest-standard.md), [update-standard.md](references/update-standard.md) |
| Banks, insurers, REITs | [banks.md](references/sector-packs/banks.md), [insurers.md](references/sector-packs/insurers.md), [reits.md](references/sector-packs/reits.md) |
| Peer screens | [peer-screen.md](references/peer-screen.md) |
| Compliance, data safety, disclaimers | [risk-and-compliance.md](references/risk-and-compliance.md) |
| Installing in another agent | [install notes](references/install/claude-code.md) |
| The whole workflow: collect, process, analyse, print | [docs/workflow.md](docs/workflow.md) |
| Batch fast path (opt-in): bootstrap, fetch, facts, explore, build/docs/ship | [batch-pipeline.md](references/batch-pipeline.md), contract in [docs/pipeline-contract.md](docs/pipeline-contract.md) |
| Evaluating a factor or signal (IC, RankIC, ICIR, decay, backtest hygiene, experiment log) | [core-subskills.md](references/core-subskills.md), [lorn-factor-eval](subskills/lorn-factor-eval/SKILL.md) |
| Reproducible runs: input snapshot id, output manifest, tamper check | [core-subskills.md](references/core-subskills.md), [lorn-data-versioning](subskills/lorn-data-versioning/SKILL.md) |

## Portability

The skill uses Markdown, JSON and Python only. No slash commands, no Claude-only frontmatter, no MCP requirement, no Office JS. It runs in any AI agent that can load a skill folder; setup notes for Claude Code, Codex, OpenCode, Hermes and Antigravity are in `references/install/`. The same folder works as a repository skill or a personal skill; keep the directory name `lorn-equity-research`.

*Research and educational analysis only — not investment advice.*
