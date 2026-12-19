# NVIDIA (NVDA) sample run, 19 December 2026

This folder is a real output bundle from Lorn Equity Research: an initiation of coverage on **NVIDIA Corporation (NASDAQ: NVDA)**, run on **2026-12-19**. Every figure was produced by the skill's pipeline from the sources recorded in `Lorn_NVDA_20261219/analysis.json` and `Lorn_NVDA_20261219/sources/README.md`. For the synthetic test fixture (Acme Instruments Inc., invented numbers), see [`../acme/`](../acme/).

**Dated demonstration, not investment advice.** This is a snapshot of what the skill produced on that date, not a stock pick, not current research, and not investment, legal, tax or accounting advice. Verify figures against primary filings (SEC EDGAR) before relying on them.

## What was run

- **Company:** NVIDIA Corporation (NVDA), United States, USD millions.
- **Run:** full initiation, English, run date 2026-12-19.
- **Market data as of:** the 2026-12-18 close (share price USD 141.22).
- **Latest filing used:** Q3 FY2027 Form 10-Q for the quarter ended 25 October 2026 (filed 9 December 2026), with annual figures from the FY2026 Form 10-K and the Q3 FY2027 earnings release and CFO commentary.
- **Output on that date:** BUY rating, probability-weighted target USD 176.80 (Base-case DCF USD 177.00; Bear / Base / Bull USD 107.50 / USD 177.00 / USD 280.23; WACC 16.79%; peer-multiple cross-check USD 239.01).

## What is in this folder

| Path under `Lorn_NVDA_20261219/` | What it is |
|---|---|
| `analysis.json` | Single source of truth: company, sources, three-year history, drivers, peers, valuation and gaps |
| `Lorn_NVDA_Model_20261219.xlsx` | Live 12-tab Excel model |
| `Lorn_NVDA_Model_20261219.calc.json` | Cached calculation results used to validate the workbook (the name comes from the workbook, as the scripts expect) |
| `Lorn_NVDA_Detailed_Report_2026-12-19.md` / `.pdf` | Full research report (19 pages) |
| `Lorn_NVDA_Plain_Brief_2026-12-19.md` / `.pdf` | Plain-language brief (3 pages) |
| `Lorn_NVDA_Filing_Digest_2026-12-19.md` / `.pdf` | Filing digest (6 pages) |
| `charts/` | Seven chart PNGs plus `index.json` |
| `sources/README.md` | Register of the twelve sources (S1 to S12) |

The raw source files downloaded for the run (SEC filings, XBRL, market and statistics data, about 20 MB) are not redistributed here. Their locators, pages used and retrieval dates are recorded in `analysis.json` and summarized in `sources/README.md`.

## What is stale

- Prices, market multiples, analyst consensus and any other market data are as of the **2026-12-18 close** and have moved since.
- The valuation, rating and price target are outputs of the stated assumptions on **2026-12-19**. They are not updated automatically and later events are not reflected.
- Filings and company releases after 2026-12-19, and any later quarters, are not included. The latest filing in this run is the Q3 FY2027 Form 10-Q.

## Verify it

From the repository root, offline:

```bash
python scripts/check_outputs.py examples/nvda/Lorn_NVDA_20261219
python scripts/validate_model.py examples/nvda/Lorn_NVDA_20261219/analysis.json examples/nvda/Lorn_NVDA_20261219/Lorn_NVDA_Model_20261219.xlsx
```

`validate_model.py` recalculates the workbook and refreshes `Lorn_NVDA_Model_20261219.calc.json` (`recalculated_at` and `elapsed_seconds` change; the values do not).
