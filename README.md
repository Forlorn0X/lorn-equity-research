# Lorn Equity Research

![CI](https://github.com/Forlorn0X/lorn-equity-research/actions/workflows/ci.yml/badge.svg)
![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)
![Format: Agent Skill](https://img.shields.io/badge/Format-Agent%20Skill-6f42c1.svg)

**Filings in. An auditable equity research bundle out.**

```mermaid
flowchart LR
    A["Markets: US, China, Indonesia<br/>and other listed markets"] --> B["Filings: 10-K, 10-Q, annual report,<br/>laporan keuangan, A-share filings"]
    B --> N["Extract and normalise<br/>one statement model, units confirmed"]
    N --> C["Read the business"]
    C --> D["Build the Excel model"]
    D --> E["Value: DCF, comps, scenarios"]
    E --> F["Write reports, charts, PDFs"]
    F --> G{"Output check passes?"}
    G -->|"no"| F
    G -->|"yes"| H["Bundle ready"]
```

*The whole skill in one line: sources go in at the left, checked research comes out at the right. It is not tied to one market: US, China, Indonesia and other listed markets use the same statement model. Each step is explained in [How a run works](#how-a-run-works) and in [docs/workflow.md](docs/workflow.md).*

The second diagram shows the lineage: the same pipeline serves US, China and Indonesia filings, and the workflow ideas come from Microsoft Qlib and RD-Agent, Goldman Sachs gs-quant, Man Group ArcticDB, JPMorgan python-training and Jane Street agent_skills. Each one informed a part, and none is required at runtime. [NOTICE.md](NOTICE.md) records each source and its licence.

```mermaid
flowchart TD
    M1["US: 10-K, 10-Q, SEC XBRL"] --> P["One statement model<br/>then the Lorn Equity Research pipeline"]
    M2["China: A-share and HK annual reports"] --> P
    M3["Indonesia: IDX annual report,<br/>laporan keuangan"] --> P
    L1["Microsoft Qlib<br/>factor evaluation"] -.-> P
    L2["Microsoft RD-Agent<br/>hypothesis to experiment loop"] -.-> P
    L3["Goldman Sachs gs-quant<br/>date math, scenarios"] -.-> P
    L4["Man Group ArcticDB<br/>versioned snapshots"] -.-> P
    L5["JPMorgan python-training<br/>reviewed, not used"] -.-> P
    L6["Jane Street agent_skills<br/>how a skill is shaped"] -.-> P
    P --> O["Reports, Excel model, PDFs"]
```

## What is it?

Lorn Equity Research is an open-source Agent Skill: a folder of instructions and Python tools that an AI coding agent can load. It turns raw company filings into equity research that you can check line by line.

You give it filings from almost any listed market: a US 10-K or 10-Q, a Chinese A-share annual report, an Indonesian annual report from the Indonesia Stock Exchange (IDX), or documents from another market. It extracts the evidence first, writes one structured `analysis.json`, builds a live 12-tab Excel model, values the business with a scenario-based discounted cash flow (DCF) and a peer cross-check, and packages the result as a detailed report, a plain-language brief, a filing digest, seven charts and black-and-white PDFs.

It runs in any AI agent that can load a skill folder (Markdown instructions plus Python tools), such as Claude Code, Codex, OpenCode, Hermes or Antigravity. No paid connector or API key is required.

## What does it mean?

The output means one thing: a defensible view of a company's value, with every number traceable.

- **Rating:** BUY, HOLD or SELL, from a fixed rule. BUY when the probability-weighted upside is at least +15%, SELL at -10% or below.
- **Value target:** the probability-weighted average of the Bear, Base and Bull per-share values. It is not a promise of the share price.
- **Upside:** the value target compared with the current price.
- **Confidence:** the model's own assumption ranges, shown in the sensitivity grids, not a hidden score.

**The rule that shapes everything:** never invent a number. Historical figures trace to a source page or table. Missing evidence becomes an explicit gap, and a hard gate stops the run rather than filling the hole with a guess.

## What is it used for?

- **Initiating coverage** of a company from its filings, for a first full research pass.
- **Updating a prior run** when a new filing, price or estimate arrives, with a diff note.
- **Screening peers** on aligned, same-currency, same-period metrics.
- **Reading a filing** when you only need the digest: what it says, what it hides, what to ask next.
- **Checking a factor or signal** with the `lorn-factor-eval` sub-skill: does it work, and does the backtest have lookahead?
- **Reproducing a run** with the `lorn-data-versioning` sub-skill: a snapshot id ties the inputs to the outputs.
- **Producing an investment-committee pack** from the detailed report, the model and the charts.

## Benefits

| Benefit | Why it matters |
|---|---|
| Every number is traceable | Each historical figure carries a source ID and a page or table. You can audit the report. |
| No invented data | A missing item becomes a gap. A hard gate stops the run instead of guessing. |
| Deterministic math, AI for language only | The AI writes the narrative from precomputed figures. It never calculates the ratios or the DCF. |
| One analysis object, all outputs | The Markdown report, the dashboard and the Excel model read the same `analysis.json`, so they cannot disagree. |
| Market-neutral by design | US, China, Indonesia and other markets share one statement model. The sector packs add the right method for banks, insurers and REITs. |
| Local and private | It runs on your machine with your files. No account and no hosted service. |
| Works without an AI key | The full numeric pipeline runs without one. A key only adds narrative. |
| Portable | Markdown, JSON and Python only. It runs in most agents that load a skill folder. |

![Page 1 of the NVDA detailed report: rating, probability-weighted target and summary table](docs/screenshots/nvda-detailed-report-page1.png)

*Page 1 of a real run's detailed report (NVDA, 19 December 2026). The full bundle is in [Real sample output](#real-sample-output).*

## What one run produces

Everything lands in `lorn-output/<TICKER>/<YYYY-MM-DD>/`:

| File | What it is |
|---|---|
| `analysis.json` | Single source of truth: company, sources, three-year history, drivers, peers, valuation, gaps |
| `Lorn_<TICKER>_Model_<YYYYMMDD>.xlsx` | 12-tab live workbook: Cover, Assumptions, Revenue, IS, BS, CF, WACC, DCF, Comps, Scenarios, Checks, Charts |
| `Lorn_<TICKER>_Detailed_Report_<date>.md` / `.pdf` | Full research report: thesis, evidence, valuation, risks |
| `Lorn_<TICKER>_Plain_Brief_<date>.md` / `.pdf` | One-to-three page plain-language brief for a general reader |
| `Lorn_<TICKER>_Filing_Digest_<date>.md` / `.pdf` | What the filing says, what it hides, what to ask next |
| `Lorn_<TICKER>_Update_<date>.md` / `.pdf` | Update mode only: a diff against the prior run |
| `charts/*.png` + `index.json` | Seven-chart pack embedded in the reports |
| `sources/` | Original sources, extracts and extraction output; never edited |

All deliverables are written in English. The rating rule is fixed: **BUY** when probability-weighted upside is at least +15%, **SELL** at -10% or below, otherwise **HOLD**. The price target is the probability-weighted average of the Bear, Base and Bull per-share values. These are research conventions, not advice or position sizing.

## See it first

`examples/acme/` is a complete worked run for **Acme Instruments Inc.**, a made-up company with invented filings, prices, peers and forecasts. Read it as a tour of the format, never as research on a real company. Every number is synthetic.

- [Detailed report (PDF)](examples/acme/Lorn_ACME_20261218/Lorn_ACME_Detailed_Report_2026-12-18.pdf) or [Markdown](examples/acme/Lorn_ACME_20261218/Lorn_ACME_Detailed_Report_2026-12-18.md)
- [Plain-language brief (PDF)](examples/acme/Lorn_ACME_20261218/Lorn_ACME_Plain_Brief_2026-12-18.pdf) or [Markdown](examples/acme/Lorn_ACME_20261218/Lorn_ACME_Plain_Brief_2026-12-18.md)
- [Filing digest (PDF)](examples/acme/Lorn_ACME_20261218/Lorn_ACME_Filing_Digest_2026-12-18.pdf) or [Markdown](examples/acme/Lorn_ACME_20261218/Lorn_ACME_Filing_Digest_2026-12-18.md)
- [Live Excel model](examples/acme/Lorn_ACME_20261218/Lorn_ACME_Model_20261218.xlsx) and [analysis.json](examples/acme/Lorn_ACME_20261218/analysis.json)
- [Seven-chart pack](examples/acme/Lorn_ACME_20261218/charts) and the [update note (PDF)](examples/acme/update/Lorn_ACME_Update_2027-03-31.pdf) / [Markdown](examples/acme/update/Lorn_ACME_Update_2027-03-31.md)

![Valuation football field from the synthetic ACME example](examples/acme/Lorn_ACME_20261218/charts/07_valuation_football_field.png)

*One of seven charts from the synthetic run. The figures are invented.*

In the example workbook the master check (`Checks!B5`) reads TRUE, and the model lands on BUY with a $54.01 probability-weighted target against a $28.00 share price. That is a test of the plumbing, not a stock idea.

### Real sample output

A dated demonstration, not a stock pick: **NVIDIA Corporation (NVDA)**, run on **19 December 2026** from public SEC filings and market data as of the 18 December 2026 close. The BUY rating and USD 176.80 probability-weighted target are the model's output at that date, not a current recommendation. It is not investment advice, and figures may be stale.

- [Detailed report (PDF)](examples/nvda/Lorn_NVDA_20261219/Lorn_NVDA_Detailed_Report_2026-12-19.pdf) or [Markdown](examples/nvda/Lorn_NVDA_20261219/Lorn_NVDA_Detailed_Report_2026-12-19.md)
- [Plain-language brief (PDF)](examples/nvda/Lorn_NVDA_20261219/Lorn_NVDA_Plain_Brief_2026-12-19.pdf) or [Markdown](examples/nvda/Lorn_NVDA_20261219/Lorn_NVDA_Plain_Brief_2026-12-19.md)
- [Filing digest (PDF)](examples/nvda/Lorn_NVDA_20261219/Lorn_NVDA_Filing_Digest_2026-12-19.pdf) or [Markdown](examples/nvda/Lorn_NVDA_20261219/Lorn_NVDA_Filing_Digest_2026-12-19.md)
- [Live Excel model](examples/nvda/Lorn_NVDA_20261219/Lorn_NVDA_Model_20261219.xlsx) and [analysis.json](examples/nvda/Lorn_NVDA_20261219/analysis.json)
- [Seven-chart pack](examples/nvda/Lorn_NVDA_20261219/charts)

## Install in your agent

The easiest way: let your agent do it. Paste this into Claude Code, Codex, OpenCode, Hermes or Antigravity:

```text
Clone this skill into your skills folder as lorn-equity-research, then read its SKILL.md and get it ready to use: https://github.com/Forlorn0X/lorn-equity-research.git
```

A coding agent normally clones the repository into the skills directory it reads, installs the Python requirements and checks the install with `scripts/lint_skill.py`. Keep the folder name `lorn-equity-research` with `SKILL.md` at its root. No plugin, slash command or MCP server is involved.

Then ask for research in plain language:

- "Run Lorn Equity Research on BBCA using the annual report in this folder."
- "Use Lorn Equity Research to update NVDA coverage with the latest 10-Q."
- "Digest this IDX financial statement PDF for TLKM."

If your agent does not know where its skills folder is, give it the destination below, or copy the folder there yourself (these are the common locations; any AI agent that reads a skills folder works, and each guide points at `SKILL.md` as the entry point):

| Agent | Copy or clone into | Guide |
|---|---|---|
| Claude Code | `~/.claude/skills/lorn-equity-research/` or `<project>/.claude/skills/lorn-equity-research/` | [claude-code.md](references/install/claude-code.md) |
| Codex | `~/.codex/skills/lorn-equity-research/` or the skills path your build reads | [codex.md](references/install/codex.md) |
| OpenCode | `~/.config/opencode/skills/lorn-equity-research/` or `<project>/.opencode/skills/lorn-equity-research/` | [opencode.md](references/install/opencode.md) |
| Hermes | `~/.hermes/skills/lorn-equity-research/` or the path your Hermes build reads | [hermes.md](references/install/hermes.md) |
| Antigravity | `.agent/skills/lorn-equity-research/` inside your project | [antigravity.md](references/install/antigravity.md) |

Prefer the terminal? `git clone https://github.com/Forlorn0X/lorn-equity-research.git <destination from the table>`. Paths can vary between CLI versions; each guide points at `SKILL.md` as the entry point.

### Requirements

- **Python 3.10+** and `pip install -r requirements.txt`. That installs `openpyxl`, `PyMuPDF`, `pdfplumber`, `matplotlib`, `Markdown`, `Pillow`, `formulas`, `rapidocr_onnxruntime`, `pymupdf4llm` and `pytest`.
- **Chrome, Edge or Chromium** for the PDF step; set `LORN_BROWSER` to point at one explicitly. Without a browser, the Markdown deliverables are still complete.
- **LibreOffice (optional)** for recalculation. If it is missing, `formulas` recalculates the workbook in pure Python; if neither works, the run records an explicit skipped or error status instead of pretending success.
- **The classic scripts make no network calls themselves** (the opt-in batch script `fetch_sources.py` is the one exception: it downloads the sources listed in `sources.yaml`, politely). Otherwise your agent gathers filings and market data with its own tools, or you supply the files.

## Batch fast path (opt-in)

When you want the whole run driven by a few self-checking commands instead of calling each script by hand, ask for the batch path. Five idempotent scripts share one contract (`docs/pipeline-contract.md`), print one `@@lorn-step {...}` marker line each, and exit 0 ok / 2 bad input / 3 gate failed / 4 partial. They never edit `analysis.json`. Full flags and behaviour: [references/batch-pipeline.md](references/batch-pipeline.md).

```bash
RUN=lorn-output/NVDA/2026-12-19
python scripts/bootstrap.py --run "$RUN"            # report capabilities; --install to pip install
python scripts/fetch_sources.py --run "$RUN"        # sources.yaml -> downloads, text, verified page splits, index.json
# ... read the sources, write analysis.json and the Markdown reports ...
python scripts/extract_facts.py --run "$RUN"        # XBRL + page text -> facts.csv, quotes.json (10-figure spot-check gate)
python scripts/explore.py --run "$RUN" --grid beta=1.8,2.1,2.36,2.6
python scripts/explore.py --run "$RUN" --solve exitMultiple --solve-value 150
python scripts/pipeline.py build "$RUN"             # build -> recalc -> validate; mismatch = field diff + exit 3, no auto-patch
python scripts/pipeline.py docs "$RUN"              # text lint first, then charts, sequential PDFs, page counts, check_outputs
python scripts/pipeline.py ship "$RUN"              # copy to Downloads (or --to DIR) and re-check the copy
```

`explore.py` replicates the workbook DCF in Python from the assumptions in `analysis.json` only; its parity gate fails (exit 3) if the recalculated workbook disagrees by more than one cent per share. The step-by-step phases above remain the default when the batch path is not requested.

## Quick start from the command line

Prefer the terminal or want to wire this into a pipeline? The scripts are plain Python. The example assumes a run dated 2026-12-18; the workbook filename follows `run.date` in `analysis.json`.

```bash
# 1. Extract a filing (US or IDX: text, tables, hybrid OCR, page coverage)
python scripts/extract_pdf.py "sources/AR2024.pdf" --out "sources/extract/AR2024" --ocr hybrid --render auto

# Optional for IDX: rebuild borderless statement rows from word geometry
python scripts/idx_layout.py "sources/AR2024.pdf" --out "sources/extract/AR2024_idxlayout"

# 2. Write analysis.json (schema: assets/schema/analysis.schema.json), then build and verify
python scripts/build_model.py analysis.json --out lorn-output/BBCA/2026-12-18
python scripts/recalc.py lorn-output/BBCA/2026-12-18/Lorn_BBCA_Model_20261218.xlsx
python scripts/validate_model.py lorn-output/BBCA/2026-12-18/analysis.json lorn-output/BBCA/2026-12-18/Lorn_BBCA_Model_20261218.xlsx
python scripts/build_charts.py lorn-output/BBCA/2026-12-18/analysis.json --out lorn-output/BBCA/2026-12-18/charts

# 3. Render the Markdown reports to PDF and check the bundle
python scripts/render_pdf.py --all lorn-output/BBCA/2026-12-18
python scripts/check_outputs.py lorn-output/BBCA/2026-12-18

# Update mode: diff a new run against the prior one
python scripts/update_run.py prior/analysis.json new/analysis.json --out Lorn_BBCA_Update_2026-12-18.md
```

## How a run works

```mermaid
flowchart TD
    A["Filings, IR decks, market data"] --> B["1. Intake: ticker, market, currency, units"]
    B --> C["2. Extract: text, tables, OCR, coverage gate"]
    C --> D["3. Read the business: evidence-linked thesis"]
    D --> E["4. Build: analysis.json to live Excel formulas"]
    E --> F["5. Value: scenario DCF, comps, rating"]
    F --> G["6. Write and package: reports, charts, PDFs"]
    G --> H{"check_outputs.py passes?"}
    H -->|yes| I["Bundle ready in lorn-output/TICKER/DATE/"]
    H -->|no| G
```

The same workflow in four questions, with a longer diagram:

| Question | Short answer | Read |
|---|---|---|
| How does it collect information? | You supply files, or the agent finds them on a fixed source ladder. Every source gets an ID. | [docs/workflow.md](docs/workflow.md#how-it-collects-information) |
| How does it process information? | Extract, normalise, read, then build one `analysis.json`. | [docs/workflow.md](docs/workflow.md#how-it-processes-information) |
| How does it analyse numbers? | Deterministic code for ratios, DCF and scenarios, then a one-cent gate against the workbook. | [docs/workflow.md](docs/workflow.md#how-it-analyses-numbers) |
| How does it print results? | It writes the documents, renders black-and-white PDFs, and checks the bundle. | [docs/workflow.md](docs/workflow.md#how-it-prints-the-results) |

1. **Intake and market detection.** Locks ticker, exchange, reporting currency, units, fiscal year end and sources. Source ladder: user files, then official filings and company IR, then public market data, then optional connectors. A lower rung never overrides a higher one.
2. **Extract the filing.** PyMuPDF plus pdfplumber for text and tables; hybrid RapidOCR for pages without a usable text layer and for image-heavy pages; optional page renders. Every page gets a coverage status, and any unaccounted page makes the script exit with code 3. For IDX statements without ruling lines, `idx_layout.py` rebuilds label, note and value rows from word positions and checks word completeness.
3. **Read the business.** An evidence-linked view of the business model, moat, earnings quality, reporting quality, management and capital allocation, material ESG issues, risks, and a bull, base and bear thesis.
4. **Build the model.** `analysis.json` comes first. The workbook has three historical years and five forecast years with forecast cells as formulas, a 20-row Checks tab, a WACC build, a DCF with three 5x5 sensitivity grids, a comps tab and three scenario blocks. It is recalculated and validated against `analysis.json` to within one cent.
5. **Value.** Probability-weighted scenario DCF with a blended terminal value (Gordon growth and exit multiple), sensitivity grids and a peer cross-check, plus sector-specific methods where the sector pack requires them. The rating follows the fixed thresholds above.
6. **Write and package.** Detailed report, plain-language brief, filing digest (and an update note in update mode), seven charts and PDFs. `check_outputs.py` then verifies required files, valid PDFs, required sections, no placeholders or banned promotional phrases, and traceability of target, rating, price and DCF value.

A run continues without asking for approval unless a hard gate fails: missing critical input, unaccounted pages, a failed model check or a bundle that does not validate.

| Mode | Use it when |
|---|---|
| `full` (default) | New coverage or a complete refresh; runs all phases and gates |
| `update` | A new filing, price or estimate set for an existing ticker |
| `brief-only` | The model and `analysis.json` already exist; produce the plain brief |
| `digest-only` | Only a filing needs reading |
| `model-only` | Only the Excel workbook and validation are wanted |
| `step-by-step` | You want to review each phase before the next one |

## Sub-skills (loaded only when the task needs them)

The main router stays the only always-loaded file. A sub-skill is a small, separate skill that loads only when its trigger matches; the full pipeline never loads one by default. The index with triggers and do-not-load conditions is `references/core-subskills.md`.

| Sub-skill | Ask for it when | What it does |
|---|---|---|
| `lorn-factor-eval` | You want to know whether a factor or signal works, or want a backtest config checked | IC, RankIC, ICIR, factor decay and coverage on a tidy panel; PASS/FAIL hygiene rules; an append-only experiment log |
| `lorn-data-versioning` | Runs repeat on the same inputs, or a prior run must be reproduced | SHA-256 snapshot id of the inputs, a run manifest linking it to outputs, `--verify` tamper check |
| Peer screen (`scripts/peer_screen.py`) | You are screening peers or checking a peer set for mixed currencies or periods | Ranks peers on aligned metrics with a tier and reason per peer; refuses mixed currencies without a dated FX table and never imputes |
| `lorn-risk-analytics` | A name has material derivatives or rate exposure | Not built yet: a documented stub with its trigger |

Each built sub-skill lives twice: as a sibling folder (`../lorn-factor-eval/`) and inside this skill (`subskills/lorn-factor-eval/`), so it can be found relative to the router and loaded by the agent. To evaluate a factor, for example, ask "is this momentum factor worth using?" and the agent loads `lorn-factor-eval` instead of the modelling pipeline.

## Repository map

```text
Lorn Equity Research/
|-- SKILL.md                  entry point: phases, gates, modes, non-negotiables
|-- README.md
|-- NOTICE.md                 attribution and third-party licences
|-- CHANGELOG.md
|-- DECISIONS.md
|-- LICENSE                   MIT
|-- requirements.txt
|-- docs/
|   |-- workflow.md           how it collects, processes, analyses and prints
|   `-- pipeline-contract.md  frozen contract for the batch steps
|-- assets/
|   |-- schema/analysis.schema.json
|   `-- templates/            report, brief, digest, update, example JSON
|-- references/
|   |-- data-sourcing.md, data-sourcing-idx.md, glossary-id.md
|   |-- analysis-lenses.md, financial-model-spec.md, valuation-methods.md
|   |-- report-standard.md, brief-standard.md, filing-digest-standard.md, update-standard.md
|   |-- peer-screen.md, risk-and-compliance.md
|   |-- core-subskills.md     index of the sub-skills: triggers, do-not-load rules, status
|   |-- batch-pipeline.md     opt-in batch fast path: flags, gates, exit codes, marker format
|   |-- sector-packs/         banks.md, insurers.md, reits.md
|   `-- install/              claude-code.md, codex.md, opencode.md, hermes.md, antigravity.md
|-- scripts/
|   |-- extract_pdf.py        text, tables, OCR and coverage manifest
|   |-- idx_layout.py         word-geometry row rebuilder for IDX statements
|   |-- build_model.py        analysis.json to 12-tab Excel model
|   |-- recalc.py             LibreOffice or formulas; explicit status if neither runs
|   |-- validate_model.py     structure, formulas, checks and tie-outs
|   |-- build_charts.py       seven-chart PNG pack
|   |-- render_pdf.py         Markdown to styled PDF via headless Chrome, Edge or Chromium
|   |-- update_run.py         diff two analysis.json runs into an update note
|   |-- peer_screen.py       rank peers on aligned metrics; tier + reason per peer
|   |-- check_outputs.py      bundle completeness and traceability check
|   |-- lint_skill.py         portability and structure lint for the skill itself
|   |-- _step.py              private helper shared by the batch steps (marker, cache, polite HTTP)
|   |-- bootstrap.py          batch: report Python/packages/LibreOffice/browser/OCR (--install optional)
|   |-- fetch_sources.py      batch: concurrent polite downloads, SHA-256 skip, HTML->text, verified page splits
|   |-- extract_facts.py      batch: XBRL + page text -> facts.csv / quotes.json with page citations and spot-check
|   |-- explore.py            batch: Python DCF replica, parity gate, assumption grid, solver
|   `-- pipeline.py           batch: build | docs | ship with gates and one @@lorn-step marker per call
|-- subskills/                lorn-factor-eval/, lorn-data-versioning/ (twins of the sibling folders)
|-- tests/                    pytest suite and synthetic fixtures
`-- examples/acme/            synthetic complete run and synthetic update run
```

## Tests and self-checks

```bash
python -m pytest tests -q
python scripts/lint_skill.py
python scripts/check_outputs.py examples/acme/Lorn_ACME_20261218
python scripts/validate_model.py examples/acme/Lorn_ACME_20261218/analysis.json examples/acme/Lorn_ACME_20261218/Lorn_ACME_Model_20261218.xlsx
```

The suite covers extraction, IDX layout rebuilding, model build, recalculation and validation, update diffs, output checks, linting and PDF rendering helpers. `lint_skill.py` also checks portability rules: portable frontmatter, no Claude-only keys, no slash-command style invocation and no Office JS dependency.

CI (GitHub Actions, Linux and Windows) runs all four commands above on every push and pull request. `tests/test_ci_guards.py` guards the pipeline itself: every script must still answer `--help`, and the workflow must keep each gate and both operating systems, so a silently dropped check turns the badge red.

## FAQ

**Do I need an API key or a paid account?** No. Nothing in the package requires a paid MCP connector or API key. Your agent brings its own tools for fetching filings and market data; optional connectors are used only if you already have them.

**Where does my data go?** Outputs stay in `lorn-output/<TICKER>/<YYYY-MM-DD>/` on your machine, and `sources/` keeps originals and extracts read-only. The Python scripts make no network calls.

**Do the example numbers mean anything?** No. ACME is a synthetic company and every figure in `examples/acme/` is invented for testing.

**Does it place trades or give investment advice?** No. It produces documents and a workbook. It is research and educational analysis, not investment advice, and it does not size positions.

**Can it read scanned or Indonesian filings?** Yes. The default extraction cascade runs OCR on pages without a usable text layer and on image-heavy pages, flags missing pages through coverage accounting, and reports OCR quality limits honestly: low-resolution scans are flagged for manual review rather than silently fixed. For IDX statements without ruling lines, `idx_layout.py` rebuilds statement rows and lists pages that need OCR instead of pretending they were captured.

**Does it fully model banks, insurers and REITs in the workbook?** No. The generic 12-tab workbook is built for non-financial corporates. Sector packs supply the right metrics and valuation frameworks in the analysis and report (for example P/TBV and ROTE for banks), and say where the generic model does not fit.

**What happens when data is missing?** It becomes a `gaps` entry, not a guess. A hard gate stops the run if a critical input is missing.

## Licence, credits and disclaimer

MIT for this skill's own code and text; see [LICENSE](LICENSE). [NOTICE.md](NOTICE.md) records the three source skills whose ideas informed this package (`cc-equity-research` by prof-little-bear, `claude-equity-research` by carolinacherry, `financial-services` by Anthropic), the seven finance repositories whose methodology shaped the sub-skills (Qlib, RD-Agent, gs-quant, ArcticDB, D-Tale, JPMorgan python-training, Jane Street agent_skills) with each verified licence, and their declared licences; no source code, prompts or text from them is reproduced verbatim.

Third-party Python packages are not bundled; install them from `requirements.txt`. `NOTICE.md` lists their licences and flags that PyMuPDF is AGPL-3.0 or commercial, which matters if you redistribute software that includes it.

Research and educational analysis only. Not investment advice. Nothing produced by this skill is investment, legal, tax or accounting advice.
