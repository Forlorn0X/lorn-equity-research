# Sector pack — Banks (any market)

Banks are leveraged businesses: interest is cost of goods sold, deposit funding is raw material, and regulation sets the capital rules. An unlevered FCF DCF is meaningless here (interest is an operating cost, and "debt" is the business model). Use this pack **before** Phase 2 whenever the issuer's primary business is banking (IDX: *bank umum*; US: commercial/regional banks, bank holding companies). If the issuer is a diversified financial with insurance or fintech arms, use this pack for the banking core and disclose the mismatch.

## What to read in the filing

| IDX caption (Bahasa) | English | Where |
|---|---|---|
| Pendapatan bunga | Interest income | P&L |
| Beban bunga | Interest expense | P&L |
| Pendapatan bunga bersih | Net interest income (NII) | P&L |
| Pendapatan operasional lainnya | Other operating income (fee, FX, trading) | P&L |
| Beban operasional / beban umum dan administrasi | Operating expenses | P&L |
| Laba operasional | Pre-provision operating profit (PPOP) | P&L |
| Beban cadangan kerugian penurunan nilai / beban penyisihan | Provision / impairment expense | P&L |
| Laba bersih | Net income | P&L |
| Total kredit / pinjaman yang diberikan | Gross loans | Balance sheet |
| Kredit bermasalah / non-performing loans | NPL | Notes |
| Dana pihak ketiga (DPK) | Third-party funds (deposits) | Balance sheet |
| Giro, tabungan, deposito berjangka | Demand, savings, time deposits | Balance sheet |
| Modal inti / CET1 | Core capital / CET1 | Notes (capital adequacy) |
| Rasio kecukupan modal (CAR/KPMM) | Capital adequacy ratio | Notes |
| Rasio kredit terhadap dana pihak ketiga (LDR) | Loan-to-deposit ratio | Notes |
| Rasio NPL, rasio cadangan kerugian | NPL ratio, coverage ratio | Notes |
| ROA, ROE, NIM | Published ratios (check the denominator) | Notes / MD&A |

US banks: read the call report / 10-K items — net interest income (taxable-equivalent basis where disclosed), provision for credit losses (CECL), noninterest income and expense, efficiency ratio, net charge-offs, allowance for credit losses / non-performing loans, CET1 ratio, ROTCE, tangible book value per share, loan and deposit mix, AOCI impact on capital, uninsured deposits.

## Core metrics and formulas

| Metric | Formula | Note |
|---|---|---|
| Net interest margin (NIM) | NII (annualised) / average earning assets | Use average balances; state annualisation for interim periods |
| Loan yield / cost of deposits | Interest income / average loans; interest expense / average interest-bearing deposits | Compare with policy rate and peer funding mix |
| Cost of risk (CoR) | Provision expense / average gross loans | Through-cycle: do not extrapolate a single benign year |
| NPL ratio | Non-performing loans / gross loans | Note the definition (90 days; restructured loans) |
| Loan loss coverage | Allowance / NPLs | Below ~100% is a watch item |
| Cost-to-income / efficiency ratio | Operating expenses / operating income | Lower is better; 40–55% typical for strong banks |
| Pre-provision operating profit (PPOP) | NII + other operating income − operating expenses | The engine before credit costs |
| LDR | Loans / third-party funds | Above ~100% signals funding tightness |
| CASA ratio | (Demand + savings) / total deposits | Cheap funding franchise |
| ROE / ROA | Net income / average equity; net income / average assets | Use average balances; check whether the company uses averages |
| CAR / CET1 | Regulatory capital / risk-weighted assets | From the notes; compare with the regulator's minimum |
| EPS / BVPS | Net income to parent / weighted avg shares; equity to parent / period-end shares | Use parent-attributable figures |
| P/E, P/B, P/TBV | Price / EPS, BVPS, tangible BVPS (exclude goodwill and intangibles) | P/TBV is the anchor for banks |
| Dividend payout | DPS / EPS | Regulatory caps may apply |

## Valuation framework

1. **Primary: P/TBV versus sustainable ROTE.** For a bank earning a sustainable return on tangible equity `ROTE` above its cost of equity `COE`, fair P/TBV ≈ `(ROTE − g) / (COE − g)`. Value per share = fair P/TBV × tangible BVPS. Apply to a normalised ROTE (through-cycle cost of risk), not the latest year's. Where ROTE ≈ COE, fair P/TBV ≈ 1.0.
2. **Cross-check: dividend discount model.** `P = DPS_1 / (COE − g)` with a payout consistent with capital ratios and growth. Banks return most earnings; this is often the simplest sound model.
3. **Cross-check: P/E versus peer median** for the same currency and comparable market (IDX banks among IDX banks; US regional among US regionals).
4. **Still fill the model where meaningful:** build the Revenue/IS/BS/CF tabs from the income statement and balance sheet as reported (interest expense on the income statement, deposits as a funding line), but **do not present the unlevered DCF as the value**. Set the valuation method note accordingly and document the sector method used; a generic FCF DCF on a bank will be wrong and the Checks/validator tie-outs still need to hold (use the generic tabs only as a data-consistent record if the user asks for the Excel template, and clearly override the target).

## Scenario design

- **Bear:** cost of risk rises (e.g. +50–100 bp), NIM compresses (deposit competition / policy-rate cuts), loan growth slows, fee income falls; ROTE falls below COE → fair P/TBV below 1.
- **Base:** loans grow with nominal GDP + share gains, NIM stable ±10 bp, CoR through-cycle, cost growth in line with inflation.
- **Bull:** NIM expansion from CASA/rate cycle, lower CoR, fee income growth, ROTE improvement without excess risk.

Probabilities sum to 100%; the same fixed rating thresholds apply to the probability-weighted value.

## IDX-specific notes

- **Units:** IDX bank statements are usually in *jutaan Rupiah* (millions); some foreign-currency books in *ribuan* USD or IDR — check.
- **KPMM/CAR:** minimum is set by OJK (Basel III-aligned); note the bank's tier and buffers.
- **Government/BI regulation:** policy rate (BI-Rate), reserve requirements (GWM), LDR-linked reserve requirements, and macroprudential loan-to-value rules affect NIM and loan growth; source and date them.
- **Family/group ownership:** many IDX banks sit inside conglomerate groups; related-party lending and group funding must be read in the notes.
- **Foreign-currency loans in USD books:** model in the reporting currency; state the FX assumption separately.
- **Auditor opinion and restatements:** treat any modification as a flag.

## Report requirements for banks

Add a one-page "bank scorecard": NIM, CoR, NPL, coverage, LDR, CASA, CAR, ROE, ROTE, P/TBV versus peers, with the year-over-year trend. State explicitly that the DCF is not the valuation basis and show the primary method's inputs (ROTE, COE, g).
