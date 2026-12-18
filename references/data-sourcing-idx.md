# IDX filing extraction

Indonesian filings are the hardest common case: scans, bilingual documents, mixed units and statements buried after 200 pages of narrative. The workflow below is designed to fail loudly rather than silently miss pages.

## 1. Identify the document

- **Annual report** (*laporan tahunan*) — narrative plus audited statements, often 200–500 pages.
- **Financial statements** (*laporan keuangan*) — the audited or interim statements as a separate PDF; usually the cleanest source.
- **Prospectus** (*prospektus*) — IPO or bond issue; useful for history and risk factors.
- **Sustainability report** (*laporan keberlanjutan*) — ESG, often unassured.
- **Exchange announcement** (*keterbukaan informasi*) — material events, dividends, governance changes.

Record the issuer, period, language, auditor, currency and unit label on the first page. If the PDF has a table of contents, note where the statements start.

## 2. Extract with the cascade

```bash
python scripts/extract_pdf.py "sources/AR2024_BBCA.pdf" --out "sources/extract/AR2024_BBCA" --ocr hybrid --render auto
```

What it does:

1. Reads the text layer with PyMuPDF and pdfplumber.
2. Detects tables with both engines, de-duplicates them and writes CSV per table.
3. Flags pages with no text layer and pages with a high image-area ratio; OCRs both in hybrid mode using RapidOCR.
4. Renders pages to PNG so a human or a vision model can verify tables and footnotes.
5. Writes `manifest.json` with per-page status, language, coverage percentage and a list of unaccounted pages.

Useful flags:

| Flag | When |
|---|---|
| `--ocr hybrid` (default) | Normal case; OCR only where needed |
| `--ocr always` | Entirely scanned document, or OCR quality is better than the text layer |
| `--ocr never` | Born-digital document and speed matters |
| `--max-ocr-pages N` | Bound a very long scan; then inspect what was skipped |
| `--pages 120-180` | Statements only; still record the whole-document page count in the source entry |
| `--render all` | Visual verification of every page (slow) |
| `--no-pdfplumber` / `--no-pymupdf-tables` | Isolate a parser problem |

## 3. Read the coverage report

- `coverage_percent` must be **100%** for a full run.
- Exit code **3** means at least one page is unaccounted. Do not ignore it. Open the page PNG, read it, and add the content manually to the extraction notes; then re-run or document the exception.
- Exit code **2** means the file is encrypted, missing or unreadable. Ask for a readable copy.
- Check `ocr_unavailable`, `ocr_empty`, `sparse_text` and `block_extract_error` flags page by page.
- Language detection: `id` is expected for Indonesian filings; bilingual documents may report either. Do not translate numbers.

## 4. Find the statements

Typical order in an Indonesian annual report:

1. Corporate profile, governance, management discussion (often 50–150 pages).
2. Statement of financial position (*laporan posisi keuangan*).
3. Statement of profit or loss and other comprehensive income (*laporan laba rugi dan penghasilan komprehensif lain*).
4. Statement of changes in equity (*laporan perubahan ekuitas*).
5. Statement of cash flows (*laporan arus kas*).
6. Notes (*catatan atas laporan keuangan*), including segment, related party, debt and commitments.

Read the audited statements, not the highlights section. Highlights are often rounded and sometimes inconsistent with the notes.

## 5. Unit and sign traps

- *dalam jutaan Rupiah* = millions of rupiah; *dalam ribuan Rupiah* = thousands. A 1,000x error is easy and fatal.
- Negative numbers may use parentheses, a minus sign, or a trailing dash. Check the OCR output against the rendered page.
- *Beban* (expense) is positive in the income statement; *pendapatan* (revenue) is positive. Do not flip signs based on English intuition.
- *Laba (rugi) bersih* = net income (loss); *laba (rugi) usaha* = operating income (loss).
- *Kepentingan non-pengendali* = non-controlling interest; decide whether to include it in equity and how to treat it in EPS (use the parent's net income and the parent's share count).
- *Saham treasuri* = treasury shares; subtract from shares outstanding if the filing does.
- *Pinjaman bank jangka pendek/panjang* = short/long-term bank loans; *utang obligasi* = bonds; *utang sewa* = lease liabilities. Decide what counts as debt and disclose it.
- *Kas dan setara kas* = cash and cash equivalents; restricted cash is usually separate.

## 6. Market data and tickers

- IDX prices are in rupiah per share. Use the closing price on a stated date, not an intraday quote.
- Vendor tickers often append `.JK` (e.g. `BBCA.JK`); the model's `ticker` field is the four-letter code (`BBCA`) and `tickerSource` records the vendor form.
- Shares outstanding can differ from the weighted average used in EPS. Use the weighted average for EPS and the latest count for market cap; record both if they differ materially.
- Foreign ownership, free float and liquidity matter for IDX small caps; note them in the risk section if relevant.

## 7. Sector specifics

- **Banks:** use the bank pack. Key lines: net interest income, cost of risk, loan loss coverage, NPL, CAR, LDR, CASA. A generic FCF DCF is inappropriate.
- **Insurers:** use the insurer pack. Key lines: premium income, claims, combined ratio, investment yield, solvency, reserve development.
- **REITs / property:** use the REIT pack. Key lines: rental revenue, occupancy, same-store NOI, cap rate, gearing, NAV.
- **Commodity producers:** normalise prices and costs; a single-year margin is not a through-cycle assumption.

## 8. What to keep

- The original PDF, untouched.
- `manifest.json`, `document.md`, `document.txt`, `pages/page_XXXX.json`, `tables/*.csv`, `layout/*.txt`, `pages_png/*.png`.
- A short extraction note: pages read, OCR pages, tables used, pages requiring manual review, and any figure that had to be typed from a rendered image.
- Citations in `analysis.json` use `S#` + page or table id; the digest quotes the coverage summary.

## 9. Stop conditions

Stop and report if: coverage is below 100%; the statements are missing or illegible; units cannot be confirmed; the auditor's opinion is qualified and you cannot explain why; the share count or currency is ambiguous; or the filing is a draft or an unaudited summary when an audited version exists. A missing page is a finding, not an inconvenience.
