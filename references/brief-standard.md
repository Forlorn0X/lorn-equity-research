# Plain-language brief standard

The brief is for a smart reader who is not a professional analyst: a board member, a founder, a journalist, a friend. It must be readable in three to five minutes and contain the same conclusion and numbers as the detailed report. Target 700–1,000 words, maximum three PDF pages.

## Structure

1. **Title:** `# <Company name> — Plain-Language Brief`.
2. **Band line:** ticker, exchange, date, rating, value target and current price with upside, in one bold line.
3. **Status blockquote:** "synthetic example" or "initiation" plus the fixed sentence: research and educational analysis only — not investment advice.
4. **The one-paragraph version** — the heading must contain the word "one-paragraph". Five or six sentences: what the company does, the record, the price versus value, the target, the rating rule. It is the executive summary of the brief: keep it short, and gloss every acronym the first time ("the discount rate we use" for WACC, "the value of the future cash" for DCF).
5. **What the company does** — plain description, two or three bullets, no jargon.
6. **Why we like it (or don't)** — three or four numbered points, each with one number a non-specialist can hold onto (cash conversion, margin, net debt, what the price implies).
7. **What we assume** — one small table of the key Base-case drivers for the forecast years and two sentences on why they are reasonable.
8. **The three scenarios** — table: scenario, chance, value per share, upside versus today, what has to be true in plain words. Optional scenario chart (`charts/04_scenario_valuation.png`).
9. **A second opinion from peer multiples** — two to three sentences; numbers from the comps cross-check.
10. **What could go wrong** — four or five bullets, each with the consequence in a number where possible (the Bear value, the margin sensitivity, the discount-rate sensitivity).
11. **What would change our mind** — price trigger for the rating band, business triggers, use-of-cash triggers.
12. **Where the numbers come from** — sources, and the gaps in one paragraph.
13. **Disclaimer:** final line italic: *Research and educational analysis only — not investment advice. The value target is the probability-weighted average of three scenario values and is not a promise of future share prices.*

`check_outputs.py` looks for: "one-paragraph", "why", "scenario", "what could go wrong", "not investment advice"; the rating, target, price and DCF value verbatim; no banned words; no placeholders; at least ~700 characters.

## Rules

- **Plain words first.** "The shares trade at 6.2x last year's EBITDA" needs a gloss ("six times what the company earns before interest, tax and depreciation") the first time. No unexplained acronyms (WACC, DCF, EBIT) — write "the discount rate we use", "the value of the cash the business is expected to generate", "operating profit".
- **Same numbers as the model.** Target and scenario values to the cent; percentages to one decimal unless the detailed report says otherwise.
- **No new numbers.** Everything in the brief must be in `analysis.json` or directly computable from it; derive in the Markdown and label "about".
- **Honest about the bear case.** The "what could go wrong" section must not be a token list; each bullet names the consequence.
- **No promotional tone** (see the banned list in `report-standard.md`).
- **Synthetic examples** must carry a visible "Synthetic example — not a real company" warning near the top, not only in the disclaimer.
- **No investment recommendation language beyond the fixed rating** ("we rate it BUY under the fixed convention"), no portfolio sizes, no expected returns as promises.

## Checklist

- [ ] One-paragraph version stands alone.
- [ ] Every number traced to `analysis.json` or the workbook.
- [ ] All required keywords present; disclaimer verbatim.
- [ ] PDF rendered (1–3 pages) and first page visually checked.
- [ ] `check_outputs.py` PASS.
