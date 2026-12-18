# Financial model specification

`scripts/build_model.py` implements this layout exactly. Change the script and this file together. The model is deliberately fixed: 3 historical years, 5 forecast years, 12 tabs, one currency and one unit scale.

## Conventions

- **Columns:** A labels, B units/notes, C–E historical (`history.periods`, oldest first), F–J forecast (`history.forecastYears`, nearest first). DCF and scenarios use F–J only.
- **Row 1:** merged dark-navy title band. **Row 2:** subtitle (company, currency, units). **Row 4:** year headers (the builder strips the `FY` prefix for display).
- **Styles:** blue `#0000CC` inputs with a source comment; black same-sheet formulas; green `#008000` cross-sheet links; navy `#1F4E79` section bands; pale blue `#D9E1F2` column headers; `#BDD7EE` check cells; grey notes.
- **Units:** every nominal amount is in `company.units` (units/thousands/millions/billions) of `company.currency`; per-share amounts are in currency units. Never mix scales.
- **Signs:** capex, dividends and debt repayment are negative in the cash flow; costs are positive in the income statement. Working-capital changes are computed from the balance sheet, not typed.

## Cover

Title, company, ticker/exchange, rating, price target, current price, upside, WACC, valuation date, source list, gaps count, disclaimer. No inputs.

## Assumptions

| Row | Driver | Notes |
|---:|---|---|
| 7 | Revenue growth | % |
| 8 | Gross margin | % |
| 9 | SG&A % of revenue | % |
| 10 | R&D % of revenue | % |
| 11 | Other operating expense % of revenue | % |
| 12 | D&A % of revenue | % |
| 13 | Capex % of revenue | positive input; model negates |
| 14 | Tax rate | % |
| 15 | DSO (days) | receivables / revenue × 365 |
| 16 | DIO (days) | inventory / COGS × 365 |
| 17 | DPO (days) | payables / COGS × 365 |
| 18 | Interest rate on debt | % on opening debt |
| 19 | Yield on cash | % on opening cash |
| 20 | Dividend payout ratio | % of net income |
| 21 | Diluted shares (m) | forecast |
| 24 | Terminal growth g | single value in C24 |
| 25 | Exit multiple | C25 |
| 26 | Gordon weight | C26 |
| 27 | Exit weight | C27 |
| 28 | Check: weights sum to 100% | C28 |
| 31 | BUY threshold | C31, default 15% |
| 32 | SELL threshold | C32, default −10% |

Every input in C–J rows 7–21 and C24–C27, C31–C32 is blue and carries a comment naming the source or the judgement.

## Revenue

| Row | Line |
|---:|---|
| 7–9 | Segment revenue (2–3 segments; row 10 is a spacer and must stay blank) |
| 11 | Total revenue = SUM of segment rows |
| 12 | Growth % |
| 15 | Cost of revenue (historical inputs here; forecast = revenue × (1 − gross margin)) |
| 16 | Gross profit |
| 17 | Gross margin % |
| 20–22 | Segment mix % (each segment ÷ total) |
| 23 | Check: mix sums to 100% |

Segment values for history come from `history.segments.values`; forecast segment growth uses the group growth rate unless the user supplies segment-specific drivers (then extend the schema deliberately).

## Income statement (`IS`)

| Row | Line | Forecast formula |
|---:|---|---|
| 6 | Revenue | `=Revenue!C11` |
| 7 | Cost of revenue | `=Revenue!C15` |
| 8 | Gross profit | `=C6-C7` |
| 9 | SG&A | `=C6*Assumptions!C9` |
| 10 | R&D | `=C6*Assumptions!C10` |
| 11 | Other operating expense | `=C6*Assumptions!C11` |
| 12 | Total operating expense | `=SUM(C9:C11)` |
| 13 | EBIT | `=C8-C12` |
| 14 | Interest expense | `=BS!{prev}18*Assumptions!C18` |
| 15 | Interest income | `=BS!{prev}6*Assumptions!C19` |
| 16 | Other income | historical input; forecast `=0` (one-off or non-operating items in the latest actual are not carried forward) |
| 17 | Pre-tax income | `=C13-C14+C15+C16` |
| 18 | Tax | `=C17*Assumptions!C14` |
| 19 | Net income | `=C17-C18` |
| 20 | Net margin | `=C19/C6` |
| 21 | Diluted shares | `=Assumptions!C21` |
| 22 | EPS | `=C19/C21` |
| 23 | DPS | `=-CF!C13/C21` (forecast only) |
| 24 | EBITDA | `=C13+CF!C7` |
| 25 | EBITDA margin | `=C24/C6` |

Historical interest expense/income are inputs from the filing. Forecast interest uses opening balances, which keeps the model circularity-free.

## Cash flow (`CF`)

| Row | Line | Notes |
|---:|---|---|
| 6 | Net income | `=IS!C19` |
| 7 | D&A | historical input; forecast `=Revenue!C11*Assumptions!C12` |
| 8 | Change in working capital | `=-((AR_t−AR_{t−1})+(Inv_t−Inv_{t−1})−(AP_t−AP_{t−1}))`; first historical year uses opening balances in C30–C32 |
| 9 | Operating cash flow | `=C6+C7+C8` |
| 10 | Capex | historical negative input; forecast `=-Revenue!C11*Assumptions!C13` |
| 11 | Other investing | historical input; forecast `=0` (historical balancing aggregate not carried forward) |
| 12 | Investing cash flow | `=C10+C11` |
| 13 | Dividends | historical negative input; forecast `=-IS!C19*Assumptions!C20` |
| 14 | Net debt issuance | historical input; forecast `={prev}*0` |
| 15 | Other financing | historical input; forecast `=0` (historical balancing aggregate not carried forward) |
| 16 | Financing cash flow | `=C13+C14+C15` |
| 17 | Net change in cash | `=C9+C12+C16` |
| 18 | Beginning cash | C18 input; D18 `=C19`; E18 `=D19`; F–J `={prev}19` |
| 19 | Ending cash | `=C18+C17` |
| 20 | Free cash flow | `=C9+C10` |
| 30–32 | Opening AR / inventory / AP | inputs for the first historical working-capital change |

## Balance sheet (`BS`)

| Row | Line | Forecast formula |
|---:|---|---|
| 6 | Cash | `=CF!C19` |
| 7 | Accounts receivable | `=Revenue!C11/365*Assumptions!C15` |
| 8 | Inventory | `=Revenue!C15/365*Assumptions!C16` |
| 9 | Other current assets | `={prev}` |
| 10 | Total current assets | `=SUM(C6:C9)` |
| 11 | PP&E, net | `={prev}-CF!C10-CF!C7` |
| 12 | Goodwill and intangibles | `={prev}` |
| 13 | Other non-current assets | `={prev}` |
| 14 | Total assets | `=C10+C11+C12+C13` |
| 15 | Accounts payable | `=Revenue!C15/365*Assumptions!C17` |
| 16 | Other current liabilities | `={prev}` |
| 17 | Total current liabilities | `=C15+C16` |
| 18 | Long-term debt | `={prev}+CF!C14` |
| 19 | Other non-current liabilities | `={prev}` |
| 20 | Total liabilities | `=C17+C18+C19` |
| 21 | Common stock and APIC | `={prev}` |
| 22 | Retained earnings | `={prev}+IS!C19+CF!C13` |
| 23 | Other equity | `={prev}` |
| 24 | Total equity | `=SUM(C21:C23)` |
| 25 | Total liabilities and equity | `=C20+C24` |
| 26 | Check | `=C14-C25` (must be 0) |
| 27 | Total debt | `=C18` |
| 28 | Net debt | `=C18-C6` |

History is input line by line, and must balance as filed. If it does not, fix the mapping before building anything else.

## WACC

Rows: 6 risk-free, 7 ERP, 8 beta, 9 cost of equity (`=C6+C8*C7`), 10 pre-tax cost of debt, 11 tax (`=Assumptions!F14`), 12 after-tax cost of debt (`=C10*(1-C11)`), 13 share price, 14 diluted shares, 15 market cap (`=C13*C14`), 16 total debt (`=BS!E18`), 17 cash (`=BS!E6`), 18 net debt, 19 enterprise value (`=C15+C18`), 20 equity weight, 21 debt weight, 22 WACC (`=C20*C9+C21*C12`), 23 g, 24 exit multiple, 25–26 terminal weights, 27 check WACC > g, 28 check weights sum to 1.

Use market-value weights and the latest actual balance sheet for debt and cash. If net debt is negative, the debt weight is negative; that is acceptable and should be explained in the report.

## DCF

F–J only. Rows: 6 EBIT, 7 NOPAT (`=C6*(1-Assumptions!C14)`), 8 D&A, 9 capex, 10 change in NWC, 11 unlevered FCF (`=C7+C8+C9+C10`), 12 discount period (1…5), 13 discount factor (`=1/(1+WACC!C22)^C12`), 14 PV of FCF. J-only: 15 Gordon TV, 16 PV Gordon, 17 exit TV (`=IS!J24*Assumptions!C25`), 18 PV exit, 19 weighted blend.

Summary column C: 22 PV of forecast FCF, 23 PV of terminal value, 24 enterprise value, 25 less net debt (`=-WACC!C18`), 26 equity value, 27 diluted shares, 28 implied value per share, 29 current price, 30 upside, 31 implied EV/LTM EBITDA.

Sensitivity grids: grid 1 rows 35–39 × columns C–G (WACC rows, g columns), grid 2 rows 44–48 (WACC × exit multiple), grid 3 rows 53–57 (g × exit multiple). Axis values are formulas around the base; each grid's centre is E37, E46, E55 and must equal C28. The third variable is held at base, and terminal values use the same 50/50 blend.

## Comps

Row 4 headers A–R: Company, Ticker, Exchange, Price, Shares, Market cap, Net debt, EV, Revenue, EBITDA, EPS, BVPS, DPS, P/E, EV/Revenue, EV/EBITDA, P/B, Dividend yield. Row 6 is the target, formula-linked to WACC/IS/BS/CF. Rows 7–16 hold up to ten peers; blue inputs are price, shares, net debt, revenue, EBITDA, EPS, BVPS, DPS; computed cells are market cap, EV, P/E, EV/Revenue, EV/EBITDA, P/B and dividend yield. Rows 18–22 are max, 75th percentile, median, 25th percentile and min across N:R over peer rows only. Rows 26–29 apply the median multiples to FY1 EBITDA/EPS/revenue and latest BVPS; row 30 averages the four methods; rows 31–32 compare with the current price.

## Scenarios

Row 4 headers: Parameter, Bear (B), Base (C), Bull (D). Rows 6–11 are deltas: revenue growth, gross margin, SG&A % of revenue, terminal growth, exit multiple, probability. Row 12 checks that probabilities sum to 100%.

Three blocks start at rows 15 (Bear), 32 (Base), 49 (Bull), 17 rows each: header, column headers, five year rows, then PV of FCF, Gordon TV, PV Gordon, exit TV, PV exit, blended PV, EV, equity value, value per share. Column B holds values; the projection uses the scenario's delta column plus the Assumptions drivers.

Summary rows 68–70: probability, value per share, weighted value for Bear/Base/Bull; row 71 totals; row 72 target; row 73 current price; row 74 upside; row 75 rating (`BUY`/`HOLD`/`SELL` by threshold); rows 76–78 checks (Base = DCF, ordering, probabilities).

## Checks

Rows 6–26 (see `build_checks`): balance sheet balance in all 8 periods, cash tie, net income tie, retained-earnings roll-forward, cash-flow sums, D&A tie, capex tie, tax logic, WACC weights, terminal weights, WACC > g, scenario probabilities, scenario ordering, Base = DCF, three sensitivity centres, positive shares, numeric outputs, segment mix, Base scenario FCF = DCF FCF. Master status `B5 = AND(B6:B31)`.

## Charts

Native Excel charts on the Charts tab (revenue, margins, unlevered FCF, scenario values, EV/EBITDA, P/E). The PNG pack for PDFs is built separately by `scripts/build_charts.py` from `analysis.json` plus the recalculated values.

## Validation contract

`validate_model.py` requires: the 12 tabs in order; year headers; no hard-coded numbers in forecast columns of Revenue/IS/CF/BS/DCF; blue, commented inputs; all checks TRUE; zero error cells; and recalculated DCF, scenarios, target, rating, comps and WACC matching `analysis.json`. A failure is critical and blocks delivery.
