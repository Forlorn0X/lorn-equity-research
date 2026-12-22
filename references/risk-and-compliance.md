# Risk, compliance and data safety

## What the skill is and is not

Lorn Equity Research produces research and educational analysis. It is not investment, legal, tax or accounting advice; it does not execute trades, manage portfolios, size positions or recommend that any person buy or sell a security. Every deliverable carries this sentence verbatim:

> Research and educational analysis only — not investment advice.

The rating (BUY / HOLD / SELL / NOT RATED) is a transparent, rule-based label applied to the probability-weighted value target against the stated price on the stated date. It is not a solicitation. Do not frame it as advice to the reader ("you should buy"); frame it as the output of the convention ("on our fixed convention this is a BUY") and show the arithmetic. No position sizing, no expected twelve-month return promises, no performance guarantees.

## Fabrication and accuracy

- **Never fabricate** a figure, a page number, a citation, a source, a quote or a date. If a test uses synthetic data, label it plainly as synthetic in every document and file name context.
- **Never present a secondary number as primary.** If an estimate is used (for example a consensus figure or a peer's forward multiple), label it as an estimate and name its source and date.
- **Never invent precision.** Round estimates honestly; use "about" or a range when the input is uncertain.
- **Never misstate the model's status.** If `recalc.py` did not succeed, the workbook is unverified; say so. Do not quote values from a model that has not been recalculated as if they were calculated.

## Source handling

- Treat source folders (user files, filings, prior runs, the three source skills) as **read-only**. Copy into the run's `sources/` folder; never move, edit or delete originals.
- Respect copyright: storing a filing for personal analysis is normal; do not republish proprietary excerpts beyond short quotations needed for analysis.
- Personal data: do not collect or reproduce personal information about employees, directors or customers beyond what is necessary and already public in the filing.
- Optional connectors (market data for IDX or US endpoints) are optional: if a request is blocked or rate-limited, fall back to user files or record a gap. Do not bypass paywalls, logins or access controls.

## Data quality flags

Standards that must be respected:

- IDX/US filings in Indonesian/English may be scanned: OCR output can misread digits. Any figure used in the model must be checked against the rendered page (pdf PNG) and flagged if it needed manual correction.
- OCR and extraction artifacts are recorded (`flags`, `gaps`), not hidden. Coverage below 100% is a stop.
- Model inputs are typed once and referenced by formula; never duplicate a hard-coded number in two tabs.
- Any change to the model layout is made in `scripts/build_model.py` and `references/financial-model-spec.md` together; the validator and tests must still pass.

## Security of the skill itself

- The scripts make **no network calls** by default. No telemetry, no uploads. Optional market data is the caller's choice and is fetched by the agent with its own tools, not by these scripts.
- No credentials, API keys or personal data are stored in `analysis.json` or in the skill folder.
- Scripts execute locally on user-provided files. Treat PDFs and inputs as untrusted: `extract_pdf.py` reads them with PyMuPDF/pdfplumber and writes only inside the stated `--out` directory; it does not execute macros or JavaScript from PDFs. Do not pass shell metacharacters in paths; the agent calls the scripts with explicit arguments.
- Large PDFs are processed page by page; use `--pages` or `--max-ocr-pages` to bound time. If a file is huge or password-protected, the extractor records an error and exits non-zero.

## Tone and communications

- Follow `report-standard.md`: no promotional language, no hype, no invented buzzwords.
- Be explicit about data limitations and the strongest counter-argument to the call (the bear case is presented fairly).
- Never present a research output as a guarantee, a promise or a certainty.
- In the final message to the user: state the rating, target, price, the key evidence, the main risk, the gaps, and where the files are; keep it concise.

## Update and retention

- Prior runs are immutable. Update mode writes a new dated folder and a diff note.
- Every run folder is self-describing: `analysis.json`, model, documents, charts, sources, validation and check reports. Keep `check_outputs.py` and `validate_model.py` output with the run for audit.
- `bundle_manifest.json` (written by `pipeline.py docs`) records the source fingerprint and a SHA-256 for every deliverable. A hash proves where a file came from, not that it looks right: read the charts and the PDF pages too.
- If an error is found in a delivered run, do not silently edit it: issue a new dated run and record the correction in the update note.
