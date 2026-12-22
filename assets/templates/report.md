<!--
Lorn Equity Research — detailed report template.
Replace every {{PLACEHOLDER}}. Delete rows/sections that do not apply, never the required ones
(executive summary, investment thesis, valuation, risks, sources and gaps, disclaimer).
Keep the title as line 1 and the bold band line directly below: render_pdf.py uses them for the cover.
Every per-share figure must match analysis.json exactly (two decimals). No promotional language.
-->
# {{COMPANY_NAME}} — Detailed Equity Research Report

**Ticker {{TICKER}} ({{EXCHANGE}}) · Research date {{DATE_LONG}} · Rating: {{RATING}} · Value target: {{CURRENCY}} {{TARGET}} vs current price {{CURRENCY}} {{PRICE}} ({{UPSIDE}})**

> {{Initiation | Update | Synthetic example}}: research and educational analysis only — not investment advice. Figures in {{CURRENCY}} {{UNITS}} unless stated per share. Verify all figures against primary filings.

## 1. Executive summary

**{{RATING}} · Value target {{CURRENCY}} {{TARGET}} · Current price {{CURRENCY}} {{PRICE}} · Upside {{UPSIDE}}**

### In plain words

{{THREE_TO_FIVE_SHORT_SENTENCES: 1) what the company does and how it earns money; 2) what the share price already implies; 3) what we assume and why it is reasonable; 4) the target and the rating rule in one clause. Gloss every acronym the first time.}}

**Why this rating.** {{ONE_OR_TWO_STRONGEST_EVIDENCE_POINTS_WITH_NUMBERS}}.

**Main risk.** {{THE_SINGLE_LARGEST_RISK_AND_ITS_CONSEQUENCE_IN_A_NUMBER}}.

**What would change the view.** {{PRICE_TRIGGER_AND_TWO_OPERATING_TRIGGERS}}.

### Key numbers

| Item | Value |
|---|---:|
| Current price | {{CURRENCY}} {{PRICE}} |
| Probability-weighted value target | {{CURRENCY}} {{TARGET}} |
| Implied upside/(downside) | {{UPSIDE}} |
| DCF Base value per share | {{CURRENCY}} {{DCF_BASE}} |
| Bear / Base / Bull value per share | {{BEAR}} / {{BASE}} / {{BULL}} |
| Peer cross-check per share | {{CURRENCY}} {{COMPS}} |
| WACC (discount rate we use) | {{WACC}} |
| Market capitalisation | {{CURRENCY}} {{MKT_CAP}} {{UNITS}} |
| Net debt / (net cash) | {{CURRENCY}} {{NET_DEBT}} {{UNITS}} |
| Enterprise value (company value including debt) | {{CURRENCY}} {{EV}} {{UNITS}} |
| Rating | **{{RATING}}** |

## 2. Company and business model

{{WHAT_IS_SOLD_TO_WHOM_HOW_OFTEN; segment table or bullets; geography; ownership/listing history; source citations S1 p.xx.}}

## 3. Industry and competitive position

{{MARKET_STRUCTURE; COMPETITORS; MOAT_EVIDENCE; PRICING_POWER; REGULATION. Separate evidence from management claims.}}

## 4. Financial analysis

{{HISTORICAL_GROWTH, MARGINS, RETURNS, CASH_CONVERSION, WORKING_CAPITAL, BALANCE_SHEET, LIQUIDITY. Include the three-year table with source citations.}}

![Revenue trend](charts/01_revenue_trend.png)

## 5. Forecast and assumptions

{{DRIVER_TABLE_FOR_THE_FIVE_FORECAST_YEARS; WHY_EACH_DRIVER; SCENARIO_DELTAS; WHAT_IS_NOT_ASSUMED.}}

| Forecast driver | {{FY1}} | {{FY2}} | {{FY3}} | {{FY4}} | {{FY5}} |
|---|---:|---:|---:|---:|---:|
| Revenue growth | | | | | |
| Gross margin | | | | | |
| SG&A % of revenue | | | | | |
| Tax rate | | | | | |
| Capex % of revenue | | | | | |

![Unlevered free cash flow](charts/03_unlevered_fcf.png)

## 6. Valuation

### 6.1 WACC

{{WACC_BUILD_TABLE_AND_WHY_EACH_INPUT; record dates for market inputs.}}

### 6.2 Discounted cash flow

{{PV_FCF, PV_TERMINAL_VALUE, ENTERPRISE_VALUE, EQUITY_VALUE, VALUE_PER_SHARE, TERMINAL_VALUE_SHARE. Note the blended terminal value and the effect of net debt.}}

### 6.3 Sensitivity

{{WACC × g AND WACC × EXIT MULTIPLE GRIDS FROM THE RECALCULATED WORKBOOK; STATE WHAT EACH GRID HOLDS AT BASE.}}

### 6.4 Scenarios and the rating

| Scenario | Probability | Value per share | Upside/(downside) |
|---|---:|---:|---:|
| Bear | {{P_BEAR}} | {{BEAR}} | {{BEAR_UP}} |
| Base | {{P_BASE}} | {{BASE}} | {{BASE_UP}} |
| Bull | {{P_BULL}} | {{BULL}} | {{BULL_UP}} |
| **Weighted target** | **100%** | **{{TARGET}}** | **{{UPSIDE}}** |

{{TARGET_DERIVATION; RATING_RULE: BUY if upside ≥ +15%, SELL if ≤ −10%, otherwise HOLD.}}

### 6.5 Peer cross-check

{{COMPS_TABLE_OR_SUMMARY; WHY_THE_TARGET_TRADES_AT_A_PREMIUM_OR_DISCOUNT; AGREEMENT_OR_GAP_WITH_DCF.}}

![Scenario valuation](charts/04_scenario_valuation.png)

![Valuation football field](charts/07_valuation_football_field.png)

## 7. Investment thesis

{{VARIANT_VIEW_VERSUS_THE_MARKET. THREE_OR_FOUR_PILLARS_EACH_WITH_EVIDENCE.}}

- **Pillar 1 — {{NAME}}:** {{EVIDENCE_AND_NUMBER}}.
- **Pillar 2 — {{NAME}}:** {{EVIDENCE_AND_NUMBER}}.
- **Pillar 3 — {{NAME}}:** {{EVIDENCE_AND_NUMBER}}.

**The bear case stated fairly:** {{WHAT_HAS_TO_BE_TRUE_FOR_THE_BEAR_AND_HOW_LIKELY_IT_IS}}.

## 8. Risks and what would change our mind

{{COMPANY, FINANCIAL, ACCOUNTING, REGULATORY/ESG, VALUATION RISKS — EACH WITH SEVERITY, EVIDENCE, TRIGGER.}}

- **{{RISK_1}} ({{SEVERITY}}).** {{DESCRIPTION_AND_CONSEQUENCE}}.
- **{{RISK_2}} ({{SEVERITY}}).** {{DESCRIPTION_AND_CONSEQUENCE}}.
- **{{RISK_3}} ({{SEVERITY}}).** {{DESCRIPTION_AND_CONSEQUENCE}}.

**Limitations of this analysis:** {{DATA_GAPS_THAT_CONSTRAIN_THE_CONCLUSION}}.

## 9. Catalysts and monitoring

{{EVENTS_DATES_AND_METRICS_TO_WATCH_WITH_THRESHOLDS.}}

## 10. ESG and governance

{{ONLY_MATERIAL_ISSUES_WITH_EVIDENCE; ASSURANCE_STATUS; SAY_IF_NOTHING_MATERIAL.}}

## 11. Valuation summary and rating

{{FOOTBALL_FIELD_SUMMARY_IN_ONE_SENTENCE; FINAL_RATING_AND_RULE.}}

## 12. Sources, gaps and method

**How this document was made** (the skill's workflow, drawn into the PDF):

```mermaid
flowchart TD
    A["Filings and market data"] --> B["Extract and normalise"]
    B --> C["Read the business"]
    C --> D["analysis.json"]
    D --> E["Excel model"]
    E --> F["Value: DCF, comps, scenarios"]
    F --> G["This report, charts, PDF"]
    G --> H{"Output check passes?"}
    H -->|"no"| G
    H -->|"yes"| I["Bundle delivered"]
```

| ID | Source | Date | Locator | Pages used |
|---|---|---|---|---|
| S1 | {{SOURCE_TITLE}} | {{SOURCE_DATE}} | {{LOCATOR}} | {{PAGES}} |

**Gaps**

- {{GAP_AREA}}: {{GAP_DETAIL}} — impact: {{IMPACT}}.

**Model map**

| Tab | What it contains |
|---|---|
| Cover | Title, rating, target, sources |
| Assumptions | Drivers, terminal inputs, thresholds |
| Revenue | Historical and forecast segment revenue, cost of revenue |
| IS | Income statement and EBITDA |
| BS | Balance sheet and balance check |
| CF | Cash flow, working capital, FCF |
| WACC | Cost of equity and debt, capital structure |
| DCF | Unlevered FCF, terminal value, three sensitivity grids |
| Comps | Peer multiples and implied values |
| Scenarios | Bear/Base/Bull blocks and weighted target |
| Checks | Master check cell `Checks!B5` |
| Charts | Native Excel charts |

{{GLOSSARY_OF_IDX_TERMS_IF_APPLICABLE}}

---

*Research and educational analysis only — not investment advice, and not legal, tax or accounting advice. Figures are in {{CURRENCY}} {{UNITS}} unless stated per share. Verify all figures against primary filings before acting on them.*
