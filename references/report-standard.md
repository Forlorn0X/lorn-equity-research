# Detailed report standard

The detailed report is the full research document. It is written in English, in Markdown first, then rendered to PDF with `scripts/render_pdf.py`. The PDF is black and white by design (black, white and grey only, and chart images are printed in grayscale). Every number must match `analysis.json` and the recalculated workbook.

## Required opening

1. First line: `# <Company name> — Detailed Equity Research Report`.
2. Second block: a bold band line with ticker, exchange, date, rating, price target, current price and upside, e.g.  
   `**Ticker ACME (US) · Research date 18 December 2026 · Rating: BUY · Value target: USD 54.01 vs current price USD 28.00 (+92.9%)**`
3. A short blockquote carrying the status (initiation, update or synthetic example) and the fixed disclaimer phrase: research and educational analysis only — not investment advice.

`render_pdf.py` turns the first line into the cover title and the bold band into the cover metadata; do not precede the `#` line with anything.

## Required sections (use these headings)

| # | Heading | Content |
|---|---|---|
| 1 | Executive summary | Rating, target, price and upside in one line; then a short "In plain words" part for a non-specialist: what the company does, why the rating, the main risk, and what would change the view; then the key-numbers table (price, target, upside, DCF Base, Bear, Base, Bull, comps, WACC, market cap, net debt, EV) and the triggers |
| 2 | Company and business model | What it sells, to whom, segment mix and margins, geography, history, ownership if relevant |
| 3 | Industry and competitive position | Market structure, moat evidence, pricing power, competitors, regulation. Separate evidence from management claims |
| 4 | Financial analysis | Growth, margins, returns, cash conversion, working capital, balance sheet and liquidity, with the three-year history and the bridge to the forecast |
| 5 | Forecast and assumptions | Driver table for the five forecast years; why each driver; scenario deltas; what is not assumed |
| 6 | Valuation | WACC build, DCF summary, terminal-value share, sensitivity grids, scenario values and the probability-weighted target, rating derivation, peer cross-check, where methods disagree |
| 7 | Investment thesis | Variant view versus the market; three or four pillars each with evidence; the bear case stated fairly |
| 8 | Risks and what would change our mind | Company, financial, accounting, regulatory/ESG, valuation risks, each with a trigger or monitorable; limitations of the data |
| 9 | Catalysts and monitoring | Events, dates (if known) and the specific metrics to watch |
| 10 | ESG and governance | Only material matters, with assurance status and evidence; say when there is nothing material |
| 11 | Valuation summary and rating | Football-field chart or table, final numbers, sensitivity, rating rule applied |
| 12 | Sources, gaps and method | Source table with IDs and locators, gaps list, model map (tabs and key cells), glossary when IDX terms are used |
| — | Disclaimer | Fixed wording (below) |

Adapt or merge sections for the company, but never drop: executive summary, investment thesis, valuation, risks, sources and gaps, and the disclaimer.

## Executive summary: detailed, but easy to read

The executive summary is for a busy reader who may not be an analyst. It must be complete and short at the same time. Use this order:

1. **Three or four sentences.** Say what the company does, what the price implies, what we assume, and the target with the rating.
2. **One key-numbers table.** Use plain labels in the left column and the exact value in the right column, for example "Value target" and "Upside vs. price". Put the unit in the label or the value (USD, %, x).
3. **Why the rating.** Two or three sentences with the one or two numbers that do most of the work (the multiple the market pays, the margin, the growth).
4. **What would change the view.** The price trigger and the operating triggers.

Rules:

- Keep the summary under about one page.
- Do not use an acronym without a short gloss the first time. Write "discount rate (WACC)".
- Do not add a new number that is not in `analysis.json`.
- One idea per paragraph. Prefer short sentences.

## Numbers and traceability
- Quote the rating, target, current price, DCF Base value and the three scenario values exactly as in `analysis.json` (two decimals for per-share values; keep the rating in capitals).
- Quote the WACC to two decimals.
- Historical figures: "as filed" from `history.periods`; tag derived ratios (EBITDA margin, FCF conversion) as derived and show the inputs.
- Every forward-looking statement is an assumption or an estimate; say so once per section and in the tables' captions. Do not write "will" where you mean "we assume".
- When a number is an approximation (a sensitivity computed outside the model), say "about" or "roughly" and ensure it matches the workbook or the sensitivity in `analysis.json`.
- Charts: embed the PNGs from `charts/` with relative paths (`charts/04_scenario_valuation.png`); the renderer resolves them relative to the Markdown file. Use the standard pack: `01_revenue_trend.png`, `02_margin_trend.png`, `03_unlevered_fcf.png`, `04_scenario_valuation.png`, `05_comps_ev_ebitda.png`, `06_dcf_sensitivity.png`, `07_valuation_football_field.png`.
- Diagrams: a fenced `mermaid` flowchart is drawn into the PDF by `render_pdf.py`. Use it for the workflow in section 12 (`flowchart TD` or `LR`, plain node labels, no subgraphs, no styling). The PDF is black and white, so do not rely on color to carry meaning in a diagram; put the meaning in the label.
- Tables: include units in the column header or caption ("USD millions", "%", "x"). For IDX companies keep rupiah and state *dalam jutaan Rupiah* → "IDR billions" (or whatever scale was used) consistently.

## Executive summary rules

The executive summary is the part most readers read first, and often the only part. Write it so that a reader who knows the company but not the model can understand the call in two minutes. Keep it about one page.

1. **Start with the decision.** One line with the rating, the target, the current price and the upside.
2. **Then "In plain words".** Three to five short sentences, in this order:
   - What the company does and how it earns money.
   - What the share price already implies.
   - What we assume, and why the assumption is reasonable.
   - The target and the rating, with the fixed rule in one clause.
3. **Explain, do not repeat.** Each sentence adds a reason or a number. Do not restate the table.
4. **Then the key-numbers table.** Every value comes from `analysis.json`.
5. **Then the short blocks** (each one to three lines, bold lead-in):
   - **Why this rating:** the one or two strongest evidence points.
   - **Main risk:** the single largest risk and its consequence in a number.
   - **What would change the view:** the price trigger and the operating triggers.
6. **Plain words for jargon.** The first time you use WACC, DCF, EV or a multiple, add a short gloss: "the discount rate we use", "the value of the future cash", "the whole company's value including debt".
7. **One idea per sentence.** Active voice. No promotional words (the banned list below applies).

The rest of the report carries the detail. The summary must stay short, and it must stay complete: rating, target, price, upside, reason, risk and trigger.

## Tone and language

Write like an analyst to a portfolio manager: direct, specific, verifiable. Short sentences. Numbers and evidence do the persuading. Distinguish clearly between fact (with source), management claim (with "management states"), estimate ("we assume"), and opinion ("we think", with the reason).

**Banned:** promotional or market-hype language, including: robust, seamless, unlock, game-changer, skyrocket, guaranteed, explosive, deep dive, holistic, synergy, cutting-edge, world-class, best-in-class, paradigm, transformative, revolutionary, disruptive, dominant, unprecedented, torrid, blistering, crushing, soar, plummet, meltdown, euphoria, frenzy, must-own, no-brainer, hidden gem, tenbagger, multibagger, moonshot, runaway, can't miss, sure thing, easy money, pound the table, shoot the lights out, to the moon. `check_outputs.py` flags them. Also avoid "leverage" as a verb; prefer "operating leverage" only in its technical sense.

No placeholder text: no TBD, TODO, XXX, lorem ipsum, `{{…}}`, `[insert …]`. If a fact is missing, write the gap in the gaps section.

## Fixed disclaimer

End every document with this sentence, verbatim:

> Research and educational analysis only — not investment advice.

The detailed report may add: "not legal, tax or accounting advice; figures are in [currency] [units] unless stated; verify all figures against primary filings." The disclaimer must appear in the Markdown (so it is in the PDF) and the PDF must be valid and non-empty.

## Length and structure

- Detailed report: typically 2,500–6,000 words; long enough to carry the evidence, not padded. For a synthetic or small example, 2500+ words is still expected.
- Use `<div class="pagebreak"></div>` on its own line before a major section when a table would otherwise be split awkwardly (the renderer keeps tables unsplit but honours this break).
- Tables wider than about six columns may render small in A4 portrait; split or transpose them.

## Gate 4 checklist

- [ ] Title and band line present; rating, target, price, DCF Base value appear verbatim.
- [ ] All 12 sections or an explained equivalent; disclaimer verbatim.
- [ ] Every chart embedded exists in `charts/`.
- [ ] No banned words, no placeholders, no unresolved source references (S3 exists if cited).
- [ ] WACC, terminal-value share and sensitivity numbers match the recalculated workbook.
- [ ] PDF rendered and at least one page visually checked for layout.
- [ ] `python scripts/pipeline.py docs <run_dir>` sealed the bundle, and `python scripts/check_outputs.py <run_dir>` reports PASS.
