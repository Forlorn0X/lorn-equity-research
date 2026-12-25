<div align="center">

<img src="docs/assets/readme/hero.jpg" alt="A coding agent asks Lorn to start coverage on ASII from AR2024.pdf. Lorn answers with a BUY, a Rp 6,120 target, and a 12-tab Excel model whose Checks tab reads TRUE on every row." width="900" />

# Lorn Equity Research

**Filings in. An auditable equity research bundle out.**

Ask your AI agent to research a company. Lorn reads the filings, builds a live Excel
model, values the business, and hands back a report where every number has a source.

[![CI](https://github.com/Forlorn0X/lorn-equity-research/actions/workflows/ci.yml/badge.svg)](https://github.com/Forlorn0X/lorn-equity-research/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-f4c430?style=flat-square)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/downloads/)
[![Format: Agent Skill](https://img.shields.io/badge/format-agent%20skill-6f42c1?style=flat-square)](SKILL.md)

</div>

## What Lorn does

Lorn is an **Agent Skill**: a folder of Markdown instructions and plain Python tools
that an AI coding agent loads. Give it a company and its filings, and it produces a
full research pass: a three-statement model with a WACC build and a scenario DCF, a
detailed report, a plain-language brief, a filing digest, seven charts and black-and-white
PDFs.

The rule that shapes everything: **never invent a number.** Historical figures trace to a
source page or table. Missing evidence becomes an explicit gap, and a hard gate stops the
run rather than filling the hole with a guess.

It runs inside Claude Code, Codex, OpenCode, Hermes, Antigravity or any agent that reads a
skill folder. No paid connector, no API key, no account.

## Get started

The easiest way: let your agent do it. Paste this into your agent:

```text
Clone this skill into your skills folder as lorn-equity-research, then read its SKILL.md and get it ready to use: https://github.com/Forlorn0X/lorn-equity-research.git
```

Approve the install, then ask for research in plain language:

- "Run Lorn Equity Research on BBCA using the annual report in this folder."
- "Use Lorn Equity Research to update NVDA coverage with the latest 10-Q."
- "Digest this IDX financial statement PDF for TLKM."

Prefer the terminal? Clone it into the folder your agent reads:

| Agent | Copy or clone into | Guide |
|---|---|---|
| Claude Code | `~/.claude/skills/lorn-equity-research/` | [claude-code.md](references/install/claude-code.md) |
| Codex | `~/.codex/skills/lorn-equity-research/` | [codex.md](references/install/codex.md) |
| OpenCode | `~/.config/opencode/skills/lorn-equity-research/` | [opencode.md](references/install/opencode.md) |
| Hermes | `~/.hermes/skills/lorn-equity-research/` | [hermes.md](references/install/hermes.md) |
| Antigravity | `.agent/skills/lorn-equity-research/` inside your project | [antigravity.md](references/install/antigravity.md) |

Keep the folder name `lorn-equity-research` with `SKILL.md` at its root. No plugin, slash
command or MCP server is involved.

**Requirements:** Python 3.10+ and `pip install -r requirements.txt`. Chrome, Edge or
Chromium is needed for the PDF step (Markdown deliverables are complete without it), and
LibreOffice is optional for recalculation; the pure-Python fallback runs if it is missing.

## Showcase

Each example starts with one request to an agent. Open the output to see what came back
and check it yourself.

### NVIDIA: a full initiation you can audit

<img src="docs/assets/readme/valuation.jpg" alt="The valuation panel for a three-scenario DCF: Bear at USD 162.40 (20%), Base at USD 214.80 (55%), Bull at USD 258.20 (25%), a probability-weighted target of USD 215.17 against a USD 181.00 price, and a BUY rating from the fixed +15% rule." width="800" />

Find the scenarios, the probabilities, the target and the rating rule in one place.
[Read the detailed report](examples/nvda/Lorn_NVDA_20261219/Lorn_NVDA_Detailed_Report_2026-12-19.pdf) ·
[Open the model](examples/nvda/Lorn_NVDA_20261219/Lorn_NVDA_Model_20261219.xlsx) ·
[See the chart pack](examples/nvda/Lorn_NVDA_20261219/charts)

### IDX: from a scan-heavy annual report to cited figures

<img src="docs/assets/readme/extraction.jpg" alt="Four extraction steps in a row: a cascade parser for text and tables, row geometry that rebuilds borderless IDX statements, a coverage gate that stops the run if any page is unaccounted, and cited truth where every figure carries a source ID and page." width="800" />

Indonesian annual reports often have no ruling lines, so Lorn rebuilds each statement row
from word positions and counts every page. [How collection works](docs/workflow.md#how-it-collects-information) ·
[Indonesian glossary](references/glossary-id.md)

### The bundle: four documents, one model, seven charts

<img src="docs/assets/readme/deliverables.jpg" alt="A deliverables panel showing the detailed report, plain brief, filing digest and model for TLKM on IDX, with a BUY rating and a Rp 3,650 target, and a gate bar reading 100% PASS." width="800" />

One run leaves everything in `lorn-output/<TICKER>/<YYYY-MM-DD>/`. Nothing in the folder
is a draft: the gate checks the seal before the run is called finished.

<details>
<summary><b>Synthetic example: ACME, every figure invented</b></summary>

`examples/acme/` is a complete worked run for **Acme Instruments Inc.**, a made-up company
with invented filings, prices, peers and forecasts. It exists to test the plumbing and to
show the file format, and it is never research on a real company.

- [Detailed report](examples/acme/Lorn_ACME_20261218/Lorn_ACME_Detailed_Report_2026-12-18.pdf) · [Markdown](examples/acme/Lorn_ACME_20261218/Lorn_ACME_Detailed_Report_2026-12-18.md)
- [Plain brief](examples/acme/Lorn_ACME_20261218/Lorn_ACME_Plain_Brief_2026-12-18.pdf) · [Filing digest](examples/acme/Lorn_ACME_20261218/Lorn_ACME_Filing_Digest_2026-12-18.pdf)
- [Live Excel model](examples/acme/Lorn_ACME_20261218/Lorn_ACME_Model_20261218.xlsx) · [analysis.json](examples/acme/Lorn_ACME_20261218/analysis.json)
- [Update note](examples/acme/update/Lorn_ACME_Update_2027-03-31.pdf): the same company one quarter later

</details>

## How it works

![Animated walkthrough of a Lorn run: inputs (10-K, IDX annual report, IR decks, market data) pass through six gated phases, from intake and extraction to a sealed bundle, while the coding agent panel narrates each phase and ends with the NVDA initiation: BUY rating, USD 176.80 target, 25.2% upside](docs/assets/readme/lorn-workflow.gif)

*A 14-second loop of one run: six gated phases from filings to a sealed bundle. The NVDA
figures are the dated run shown above.*

Six phases, each with a gate. A run continues without asking for approval unless a hard
gate fails.

| Phase | What happens | The gate |
|---|---|---|
| 0. Intake | Locks ticker, exchange, reporting currency, units, fiscal year end and sources on a fixed source ladder | Every field recorded, or the run stops and asks |
| 1. Extract | PyMuPDF and pdfplumber for text and tables, hybrid OCR on scans, page-by-page coverage accounting | All pages accounted for and every historical line cited |
| 2. Read | Business model, moat, earnings and reporting quality, management, ESG, risks, bull/base/bear thesis | Each claim tied to evidence |
| 3. Build | `analysis.json` first, then a 12-tab workbook with forecast cells as formulas | All checks TRUE, DCF and scenarios match to one cent |
| 4. Value | Probability-weighted scenario DCF with a blended terminal value, sensitivity grids, peer cross-check | Inputs trace to sources, rating follows the fixed rule |
| 5. Write | Report, brief, digest, seven charts, black-and-white PDFs, then the seal | No placeholders, no promotional language, seal matches |
| 6. Package | Bundle check and a short summary with rating, target, risks and gaps | `check_outputs.py` passes on the sealed bundle |

The AI writes the narrative from precomputed figures. It never calculates the ratios or the
DCF, so the same inputs always give the same numbers. The same flow as a full diagram, with the
questions it answers, is in [docs/workflow.md](docs/workflow.md).

## What one run produces

<img src="docs/screenshots/nvda-detailed-report-page1.png" alt="Page 1 of the NVDA detailed report: a black title band with the rating and probability-weighted target, an initiation note, an executive summary and a valuation table." width="760" />

*Page 1 of a real dated run: NVIDIA Corporation (NVDA), 19 December 2026. A demonstration
of the output, not investment advice.*

Everything lands in `lorn-output/<TICKER>/<YYYY-MM-DD>/`:

| File | What it is |
|---|---|
| `analysis.json` | Single source of truth: company, sources, three-year history, drivers, peers, valuation, gaps |
| `Lorn_<TICKER>_Model_<YYYYMMDD>.xlsx` | 12-tab live workbook: Cover, Assumptions, Revenue, IS, BS, CF, WACC, DCF, Comps, Scenarios, Checks, Charts |
| `Lorn_<TICKER>_Detailed_Report_<date>.md` / `.pdf` | Full research report: thesis, evidence, valuation, risks |
| `Lorn_<TICKER>_Plain_Brief_<date>.md` / `.pdf` | One-to-three page brief for a general reader |
| `Lorn_<TICKER>_Filing_Digest_<date>.md` / `.pdf` | What the filing says, what it hides, what to ask next |
| `Lorn_<TICKER>_Update_<date>.md` / `.pdf` | Update mode only: a diff against the prior run |
| `charts/*.png` + `index.json` | Seven-chart pack embedded in the reports |
| `bundle_manifest.json` | The seal: source fingerprint plus a SHA-256 and size for every deliverable |
| `sources/` | Original sources, extracts and extraction output; never edited |

All deliverables are written in English. The rating rule is fixed: **BUY** when the
probability-weighted upside is at least +15%, **SELL** at -10% or below, otherwise **HOLD**.
The price target is the probability-weighted average of the Bear, Base and Bull per-share
values. These are research conventions, not advice or position sizing.

### A real run, in numbers

| Item | Value |
|---|---|
| Company | NVIDIA Corporation (NVDA), US |
| Run date | 19 December 2026, market data at the 18 December close |
| Current price | USD 141.22 |
| Bear / Base / Bull | USD 107.50 (30%) / USD 177.00 (50%) / USD 280.23 (20%) |
| Probability-weighted target | USD 176.80, implied upside 25.2% |
| Peer cross-check | USD 239.01 |
| WACC | 16.79% |
| Sources / peers / gaps | 12 sources, 7 peers, 6 recorded gaps |

The BUY rating and the target are the model's output on that date. They are a dated
demonstration, not a current recommendation, and the figures may be stale.

## What you can analyze

US SEC filings (10-K, 10-Q, XBRL), Chinese A-share and HK filings, Indonesian Stock
Exchange (IDX) annual reports and financial statements, and other listed markets. One
statement model covers all of them, so a US filer and an IDX issuer are read the same way.

For banks, insurers and REITs, a sector pack switches the metric set and the valuation
method: P/TBV and ROTE for banks, P/B and ROE for insurers, P/FFO and NAV for REITs. The
generic workbook is built for non-financial corporates, and the packs say where it does not
fit.

## Also in the box

- **Sub-skills that load only when needed.** `lorn-factor-eval` scores a factor or signal
  (IC, RankIC, ICIR, decay, backtest hygiene, an append-only experiment log).
  `lorn-data-versioning` takes a SHA-256 snapshot of the inputs, links it to the outputs and
  can verify later that nothing changed. The index with triggers is
  [core-subskills.md](references/core-subskills.md).
- **A peer screen.** `scripts/peer_screen.py` ranks peers on aligned metrics with a tier and
  a reason each, refuses mixed currencies without a dated FX table, and never imputes.
- **A batch fast path.** Five idempotent scripts with one exit contract, for when you want
  the run driven by a few self-checking commands. See
  [references/batch-pipeline.md](references/batch-pipeline.md).
- **A command line.** The same steps from a terminal, with no agent:

```bash
python scripts/extract_pdf.py "sources/AR2024.pdf" --out "sources/extract/AR2024" --ocr hybrid
python scripts/build_model.py analysis.json --out lorn-output/BBCA/2026-12-18
python scripts/validate_model.py lorn-output/BBCA/2026-12-18/analysis.json \
  lorn-output/BBCA/2026-12-18/Lorn_BBCA_Model_20261218.xlsx
python scripts/pipeline.py docs lorn-output/BBCA/2026-12-18   # seal and check
```

## Why it is different

| Principle | What it means for you |
|---|---|
| Every number is traceable | Each historical figure carries a source ID and a page or table, so you can audit the report |
| No invented data | A missing item becomes a gap, and a hard gate stops the run instead of guessing |
| Deterministic math | Code does the ratios, DCF and scenarios; the AI only writes the narrative |
| One analysis object | The report, the charts and the workbook read the same `analysis.json`, so they cannot disagree |
| Market-neutral | US, China and Indonesian issuers share one model, and sector packs add the right method |
| Local and private | It runs on your machine with your files, and the scripts make no network calls |

## Documentation

- [docs/workflow.md](docs/workflow.md): the whole workflow with a diagram, in four questions.
- [SKILL.md](SKILL.md): the entry point with phases, gates, modes and non-negotiables.
- [references/](references/): sourcing, IDX notes, analysis lenses, model spec, valuation
  methods, report standards, sector packs and install guides.
- [docs/pipeline-contract.md](docs/pipeline-contract.md): the frozen contract for the batch steps.
- [CHANGELOG.md](CHANGELOG.md) and [DECISIONS.md](DECISIONS.md): what changed and why.

## Tests

```bash
python -m pytest tests -q
python scripts/lint_skill.py
python scripts/check_outputs.py examples/nvda/Lorn_NVDA_20261219
python scripts/validate_model.py examples/nvda/Lorn_NVDA_20261219/analysis.json \
  examples/nvda/Lorn_NVDA_20261219/Lorn_NVDA_Model_20261219.xlsx
```

CI runs the suite, the lint and both example checks on every push and pull request, on Linux
with Python 3.10, 3.11 and 3.12, and on Windows with 3.12. `check_outputs.py` is a freshness
gate: it fails if a source value, a generator script, or any chart, report or PDF changed
after the bundle was sealed. `tests/test_ci_guards.py` fails the build if a script stops
answering `--help` or the workflow drops a gate or an operating system.

## FAQ

**Do I need an API key or a paid account?** No. Nothing here needs a paid connector or key.
Your agent brings its own tools for fetching filings and market data.

**Where does my data go?** Outputs stay in `lorn-output/` on your machine, and `sources/`
keeps originals read-only. The scripts make no network calls; the opt-in
`fetch_sources.py` is the one exception.

**Can it read scanned or Indonesian filings?** Yes. Pages without a usable text layer are
OCR'd, missing pages are flagged, and IDX statements without ruling lines are rebuilt from
word positions. Low-resolution scans are flagged for manual review rather than silently
fixed.

**What happens when data is missing?** It becomes a `gaps` entry, not a guess. A hard gate
stops the run if a critical input is missing.

**Does it place trades or give advice?** No. It produces documents and a workbook, and it
does not size positions.

## Licence, credits and disclaimer

MIT for this skill's own code and text; see [LICENSE](LICENSE). [NOTICE.md](NOTICE.md)
records the credits in full. The three source skills whose ideas informed this package are
`cc-equity-research` by prof-little-bear, `claude-equity-research` by carolinacherry and
`financial-services` by Anthropic. The seven finance repositories whose methodology shaped
the sub-skills are Qlib and RD-Agent (Microsoft), gs-quant (Goldman Sachs), ArcticDB and
D-Tale (Man Group), JPMorgan Chase python-training, and Jane Street agent_skills, each with
its verified licence. No source code, prompts or text from them is reproduced verbatim.

Third-party Python packages are not bundled, and PyMuPDF is AGPL-3.0 or commercial, which
matters if you redistribute software that includes it.

Research and educational analysis only. Not investment advice.
