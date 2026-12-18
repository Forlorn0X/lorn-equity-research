<!--
Lorn Equity Research — filing digest template.
Replace every {{PLACEHOLDER}}. Required keywords for check_outputs.py: "Filing identity", "Financial statements",
"Accounting policies", "Red flags", "gap"/"gaps", and the disclaimer. Every figure carries a page citation.
-->
# {{COMPANY_NAME}} — Filing Digest

**{{FORM_AND_PERIOD}} · Filed {{FILED_DATE}} · Source {{SOURCE_ID}}, pages {{PAGES_USED}} · Prepared {{DATE_LONG}}**

> {{Initiation | Synthetic example}}: research and educational analysis only — not investment advice. This digest is a reading aid, not a substitute for the full document.

## 1. Filing identity and scope

| Field | Detail |
|---|---|
| Issuer | {{ISSUER}} |
| Ticker / exchange | {{TICKER}} / {{EXCHANGE}} |
| Form and period | {{FORM_AND_PERIOD}} |
| Filed | {{FILED_DATE}} |
| Source ID, locator, pages | {{SOURCE_ID}}, `{{LOCATOR}}`, pages {{PAGES_USED}} |
| Original language | {{LANGUAGE}} |
| Currency and units | {{CURRENCY}}, {{UNITS}} unless noted |
| Other sources used | {{OTHER_SOURCES}} |
| Reading priority | {{WHICH_SECTIONS_WERE_READ_FIRST}} |
| Extraction manifest | {{For IDX/PDF: total pages, text-layer, OCR, blank, unaccounted, coverage %}} |

{{WHAT_WAS_NOT_REVIEWED_AND_WHY_IT_MATTERS}}

## 2. Financial statements as filed

### 2.1 Income statement ({{CITE}})

| {{CURRENCY}} {{UNITS}} | {{YEAR_1}} | {{YEAR_2}} | {{YEAR_3}} | Page |
|---|---:|---:|---:|---:|
| Revenue | | | | |
| Cost of revenue | | | | |
| Gross profit | | | | |
| Operating expenses | | | | |
| Operating income (EBIT) | | | | |
| Net finance costs | | | | |
| Pre-tax income | | | | |
| Income tax expense | | | | |
| Net income | | | | |
| Diluted shares (millions) | | | | |

{{AUDITED_OR_NOT; EFFECTIVE_TAX_RATE; DISCONTINUED_OPERATIONS; RESTATEMENTS_OR_NONE}}

### 2.2 Balance sheet ({{CITE}})

| {{CURRENCY}} {{UNITS}} | {{YEAR_1}} | {{YEAR_2}} | {{YEAR_3}} | Page |
|---|---:|---:|---:|---:|
| Cash and cash equivalents | | | | |
| Receivables | | | | |
| Inventory | | | | |
| Other current assets | | | | |
| Property, plant and equipment, net | | | | |
| Goodwill and intangibles | | | | |
| Other non-current assets | | | | |
| **Total assets** | | | | |
| Accounts payable | | | | |
| Other current liabilities | | | | |
| Long-term debt | | | | |
| Other non-current liabilities | | | | |
| Share capital and APIC | | | | |
| Retained earnings | | | | |
| Other equity | | | | |
| **Total liabilities and equity** | | | | |

{{OPENING_WORKING_CAPITAL_IF_RELEVANT; NON_CONTROLLING_INTERESTS_IF_ANY}}

### 2.3 Cash flow statement ({{CITE}})

| {{CURRENCY}} {{UNITS}} | {{YEAR_1}} | {{YEAR_2}} | {{YEAR_3}} | Page |
|---|---:|---:|---:|---:|
| Net income | | | | |
| D&A | | | | |
| Change in working capital | | | | |
| Other operating items | | | | |
| **Operating cash flow** | | | | |
| Capex | | | | |
| Other investing | | | | |
| **Investing cash flow** | | | | |
| Dividends | | | | |
| Net debt issued/(repaid) | | | | |
| Other financing | | | | |
| **Financing cash flow** | | | | |
| Net change in cash | | | | |
| Beginning cash | | | | |
| **Ending cash** | | | | |

{{NOTES: D&A_SPLIT, SBC, LEASES, BUYBACKS_OR_NONE}}

## 3. Segment and revenue information ({{CITE}})

| {{CURRENCY}} {{UNITS}} | {{YEAR_1}} | {{YEAR_2}} | {{YEAR_3}} | Latest growth | Latest share |
|---|---:|---:|---:|---:|---:|
| {{SEGMENT_1}} | | | | | |
| {{SEGMENT_2}} | | | | | |
| **Total** | | | | | |

{{MARGIN_COMMENTARY; WHAT_IS_NOT_BROKEN_OUT (segment profit, capex, geography, backlog); CUSTOMER_CONCENTRATION}}

## 4. MD&A and other narrative highlights

- **Growth drivers.** {{WHAT_MANAGEMENT_SAYS_AND_PAGE}}
- **Margin commentary.** {{WHAT_THE_FILING_LINKS_MARGINS_TO_AND_PAGE}}
- **Liquidity.** {{FACILITIES, COVENANTS, HEADROOM_AND_PAGE}}
- **Capital allocation.** {{DIVIDEND_POLICY, BUYBACKS, CAPEX_PLANS, M&A_AND_PAGE}}
- **Guidance or outlook.** {{ANY_QUANTIFIED_GUIDANCE_OR_NONE_DISCLOSED}}
- **Subsequent events.** {{EVENTS_AFTER_YEAR_END_OR_NONE}}

## 5. Accounting policies, estimates and judgements

| Area | What the reviewed extract says | Analyst note |
|---|---|---|
| Revenue recognition ({{CITE}}) | | |
| Receivables / credit losses ({{CITE}}) | | |
| Inventory ({{CITE}}) | | |
| Goodwill and intangibles ({{CITE}}) | | |
| Debt and interest ({{CITE}}) | | |
| Share-based payment ({{CITE}}) | | |
| Leases, pensions, contingencies ({{CITE}}) | | |
| Auditor opinion | {{UNQUALIFIED_OR_MODIFIED_AND_FIRM}} | |

{{CHANGES_IN_ESTIMATES; CRITICAL_JUDGEMENTS; ANYTHING_UNUSUAL}}

## 6. Risks, commitments and related parties

- **Debt covenants.** {{STATUS_AND_TERMS_DISCLOSED_OR_NOT}}
- **Commitments and contingencies.** {{MATERIAL_ITEMS_OR_NONE}}
- **Related-party transactions.** {{MATERIAL_ITEMS_OR_NONE}}
- **Tax.** {{UNCERTAIN_POSITIONS_OR_NONE}}
- **Subsequent events.** {{OR_NONE}}

## 7. Sustainability and ESG disclosures

{{MATERIAL_TOPICS; EMISSIONS_SCOPE_1_2_3; TARGETS_VS_PERFORMANCE; ASSURANCE_STATUS_OR_NONE; WHAT_IS_UNQUANTIFIED}}

## 8. Red flags, follow-up questions and extraction gaps

**Red flags or watch items**

| Item | Evidence | Why it matters | Follow-up |
|---|---|---|---|
| {{ITEM}} | {{S1_PAGE}} | {{WHY}} | {{NEXT_STEP}} |

**Open questions for management or the next filing**

1. {{QUESTION_1}}
2. {{QUESTION_2}}

**Extraction and coverage gaps**

- {{GAP_1}}
- {{GAP_2}}

---

*Research and educational analysis only — not investment advice, and not legal, tax or accounting advice.*
