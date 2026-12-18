# Filing digest standard

A digest answers one question: what does this filing actually say, and what does it not say? It is a reading aid, not a valuation. One digest per primary filing (or per filing bundle: annual report + sustainability report). Write it in English even when the source is Indonesian; quote the original caption where the mapping matters.

`check_outputs.py` requires the words/sections: filing identity, financial statements, accounting policies, red flags, gap(s), and the disclaimer. `render_pdf.py` expects the file to start with `# Title`.

## Structure

1. **Title:** `# <Company name> — Filing Digest`.
2. **Band line:** form/type, period, filed date, source ID and pages, preparation date.
3. **Status blockquote** with disclaimer wording.
4. **1. Filing identity and scope** — issuer, ticker/exchange, form and period, filing date, source IDs and locators, original language, currency and units, reading priority, what was *not* reviewed. For IDX include the extraction manifest line (pages, text-layer vs OCR, coverage %, unaccounted).
5. **2. Financial statements as filed** — income statement, balance sheet, cash flow over three years with a source page on every line (or every table). Note the opening working-capital balances used for the first-year cash-flow build when relevant. State whether figures are audited, restated or derived.
6. **3. Segment and revenue information** — segment revenue and mix, growth, any margin commentary, what is not broken out. Include customer concentration and geographic mix when disclosed.
7. **4. MD&A and other narrative highlights** — growth drivers, margin commentary, liquidity, capital allocation priorities, guidance, subsequent events. Attribute every claim ("management states", "the filing says") and give the page.
8. **5. Accounting policies, estimates and judgements** — one row per material area with what the filing says and an analyst note. Flag auditor opinion, going concern, changes in estimates, aggressive or unusual policies, off-balance-sheet items.
9. **6. Risks, commitments and related parties** — covenants, contingencies, related-party transactions, tax matters, subsequent events, other material disclosures.
10. **7. Sustainability and ESG disclosures** — material environmental and social matters as disclosed by the company, assurance status, and what is unquantified. Never infer a number the company did not publish.
11. **8. Red flags, follow-up questions and extraction gaps** — a table of watch items (evidence, why it matters, follow-up); numbered open questions for management or the next filing; the extraction and data gaps that affect interpretation.
12. **Disclaimer** final line.

## Rules

- **Every line from the filing carries a page/table citation** in the source's own page numbering (PDF page or printed page — state which when they differ). For IDX state the page and the extraction status (e.g. "OCR page") when relevant.
- **Quote, don't paraphrase, where wording matters**: caption names, auditor qualification, related-party descriptions, litigation.
- **Do not silently correct the filing.** If numbers do not add up, show them as filed and flag the difference.
- **Do not blend in model outputs.** The digest reports what the filing says; a short "analyst note" column is allowed for implications. Valuation belongs in the detailed report.
- **Gaps are first-class.** Every digest ends with gaps: what a reader would need but the reviewed extract does not give (auditor's report, maturity schedule, related-party detail, remuneration, etc.).
- **Signature of completeness**: when the extraction manifest is available, quote total pages, text-layer pages, OCR pages, blank pages, unaccounted pages and coverage %. Coverage below 100% is a stop condition.

## IDX specifics

- Note the unit label on the face of the statements (*dalam jutaan Rupiah* = millions of rupiah; *dalam ribuan Rupiah* = thousands) and whether the statements are consolidated (*konsolidasian*).
- Note the auditor's opinion (*opini*): unqualified (*wajar tanpa pengecualian*) or modified; note the audit firm and partner if disclosed.
- Note the language: if the filing is Indonesian-only, say so and record original captions for the key lines in a small table (see `glossary-id.md`).
- Watch for *kepentingan non-pengendali* (non-controlling interests): state whether net income and equity are attributable to owners of the parent.
- Related-party disclosures in family-controlled or group-affiliated issuers are often the most important part of the digest; read them.
- Scanned pages: cite the PDF page and mark "OCR", and confirm any number used in the model against the rendered page.

## Checklist

- [ ] Identity table complete including what was not reviewed.
- [ ] Three statements tabulated with page citations; audited/unaudited stated.
- [ ] Segment table; concentration; capital allocation.
- [ ] Accounting policy table with at least the material areas; auditor opinion stated.
- [ ] Risk, related-party, tax, subsequent-events items or an explicit "none disclosed".
- [ ] ESG section with assurance status.
- [ ] Red-flags table, open questions, gaps list.
- [ ] Disclaimer verbatim; no placeholders; no banned words; `check_outputs.py` PASS.
