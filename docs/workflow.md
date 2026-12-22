# How Lorn Equity Research works

One diagram of the whole skill: what comes in, how it is processed, and what comes out.
The router (`SKILL.md`) runs the main pipeline. The sub-skills load only when the task matches their trigger.

```mermaid
flowchart TD
    A["Inputs<br/>filings, IR decks, market data"] --> B["1. Intake<br/>ticker, market, currency, units"]
    B --> C["2. Extract<br/>text, tables, OCR, page coverage"]
    C --> D["3. Read the business<br/>thesis, risks, ESG"]
    D --> E["4. Build<br/>analysis.json to Excel"]
    E --> F["5. Value<br/>DCF, comps, scenarios"]
    F --> G["6. Write<br/>reports, charts, PDFs"]
    G --> S["Seal<br/>bundle_manifest.json"]
    S --> H{"check_outputs.py<br/>passes?"}
    H -->|"no"| G
    H -->|"yes"| I["Output bundle<br/>lorn-output/TICKER/DATE"]

    E -.-> S1["Sub-skill: lorn-data-versioning<br/>snapshot id + run manifest"]
    F -.-> S2["Sub-skill: peer screen<br/>aligned peer ranks"]
    G -.-> S3["Sub-skill: lorn-factor-eval<br/>does a signal work?"]
    S1 -.-> T1["Reproduce a run from its inputs"]
    S2 -.-> T2["A second opinion on value"]
    S3 -.-> T3["IC, RankIC, ICIR, decay,<br/>backtest hygiene, experiment log"]
```

## How it collects information

1. **You supply the sources.** You give the agent filing PDFs, or the agent finds them.
2. **The source ladder is fixed:** your files, then official filings and company IR, then public market data, then optional connectors. A lower rung never overrides a higher one.
3. **Every source gets an ID** (`S1`, `S2`, ...) with its title, date, pages used and retrieval date. Originals stay read-only in `sources/`.

## How it processes information

1. **Extract:** PyMuPDF and pdfplumber read text and tables. OCR runs on scanned pages. Each page gets a coverage status, and an unaccounted page stops the run.
2. **Normalise:** the data becomes one `FinancialStatement` shape, so US, IDX and other markets use the same model. Units are confirmed before any math.
3. **Read:** the text of the business, moat, earnings quality, management and ESG is tied to evidence.
4. **Build:** the numbers become `analysis.json`, then a live Excel workbook with formulas.

## How it analyses numbers

1. **Deterministic math only.** Ratios, DCF, scenarios and checks are code, not an AI guess.
2. **Value:** a probability-weighted scenario DCF, a peer cross-check, and a sector method when the sector pack needs one (for example P/TBV for banks).
3. **Gate:** the workbook is recalculated and compared with `analysis.json` to within one cent.

## How it prints the results

1. **Write:** the detailed report, the plain brief, the filing digest, seven charts and PDFs.
2. **Render:** `render_pdf.py` turns Markdown into a black-and-white PDF. Mermaid diagrams in the Markdown are drawn as inline images.
3. **Seal:** `pipeline.py docs` writes `bundle_manifest.json`: a source fingerprint (analysis.json, the recalculated values and the generator scripts) plus the SHA-256 and size of every deliverable.
4. **Check:** `check_outputs.py` verifies the seal, the files, the required sections, the PDFs, and that the target, rating, price and DCF value appear exactly. A changed source value, an edited or missing chart, or an extra unsealed file fails the check with the repair command `python scripts/pipeline.py docs <RUN_DIR>`.
