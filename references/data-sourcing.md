# Data sourcing and provenance

## The ladder

Use the highest rung that answers the question. Never let a lower rung silently override a higher one.

1. **User-supplied files.** The annual report, interim statements, model, data room or notes the user provides. Treat as authoritative for what they contain; if they conflict with the filing, investigate.
2. **Official filings and company IR.** SEC EDGAR (10-K, 10-Q, 8-K, proxy, XBRL), IDX/company websites (annual report, *laporan keuangan*, prospectus, sustainability report), exchange announcements. Primary.
3. **Public market data.** Price, shares outstanding, net debt and peer multiples from a named source with a timestamp. Secondary; label the date.
4. **Optional connectors.** APIs, terminals, scraped data. Convenience only. If a connector disagrees with a filing, the filing wins and the discrepancy is a gap.

## What to record for every source

- `id` (S1, S2, …), `kind`, `title`, `originalLanguage`, `fiscalYear`, `date`, `locator`, `pagesUsed`, `retrievedAt`.
- The exact page or table for each historical line, in `history.citations` or a `defaultCitation`.
- Whether the figure is **as reported**, **restated**, **derived** or **estimated**. Derived figures (e.g. EBITDA) must show the formula in a note.

## Unit and currency discipline

- Confirm the filing's unit label before typing a number: *in millions*, *in thousands*, *dalam jutaan Rupiah*, *dalam ribuan Rupiah*.
- Keep one currency and one scale per model. If the company reports in USD and the listing is in IDR, model in the reporting currency and state the FX assumption separately with a dated source.
- Per-share data are always in currency units, not scaled.
- Round for presentation only, never in the model inputs.

**Column-profile tip (3 lines).** Before trusting any peer or vendor table, profile each column: `python -c "import pandas as pd; d=pd.read_csv('peers.csv'); print(d.dtypes); print(d.describe(include='all').T)"`. Check `dtype` per column (a number read as `object` means a stray label or a thousands separator), `min`/`max` for a scale error (IDR million vs billion is a 1,000x jump), and `count` for blanks before any ranking runs.

## Missing data

A missing item is a `gaps[]` entry with three fields: `area`, `detail`, `impact`. Examples:

- Quarterly data unavailable → near-term catalyst analysis limited to annual figures.
- Debt maturity schedule not disclosed → interest-rate sensitivity approximated at one rate.
- Market share unavailable → moat evidence relies on management commentary.
- Segment profitability not disclosed → margin analysis at group level only.

Never fill a gap with a peer average, a trend extrapolation or a "reasonable" number unless you label it explicitly as an estimate and give the range. Never fabricate a page number or a citation.

## Conflicts and restatements

- If two sources disagree, prefer the later official filing; if the later filing restates, use the restated figures and say so.
- Keep a short reconciliation note for material differences (revenue recognition, capitalised costs, one-offs).
- Do not adjust historical figures for "clean" or "adjusted" metrics in the base model; put adjustments in the analysis and, if needed, a separate sensitivity.

## Retention

Copy originals into `sources/` unchanged. Keep extraction output in `sources/extract/<name>/` (manifest, page JSON, tables, rendered pages). Keep the prior run intact when updating. File names should identify the source and date; never rely on a URL alone, which can change.

## Minimum evidence for a full run

- Three historical fiscal years of income statement, balance sheet and cash flow, tied to the filing.
- The latest share count and price with dates.
- A peer set with a named source.
- At least one primary document for the business description and risks.
- An explicit list of what was not available.

If the minimum is not met, run a lighter mode (`brief-only`, `digest-only`) or stop and ask for the missing document. Do not produce a full rating from secondary summaries alone.
