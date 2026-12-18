# Valuation methods

## Triangulation rule

Use the DCF as the primary engine for companies with meaningful, forecastable free cash flow; use the relevant sector pack as the primary engine for banks, insurers and REITs. Always produce a second, independent cross-check (peer multiples, dividend discount, P/TBV, NAV). When the two disagree by more than about 25%, explain the gap (returns on capital, growth, accounting, cycle position) before choosing a target. Do not average methods blindly.

## 1. WACC

`WACC = E/V × (Rf + β × ERP) + D/V × Kd × (1 − t)`

| Input | Source / convention |
|---|---|
| Risk-free rate | 10-year government yield for the reporting currency (US Treasury; Indonesia SBN 10Y in IDR). Record the date. |
| Equity risk premium | Mature-market ERP plus country risk premium for Indonesia where the reporting currency is IDR. State the source and value. |
| Beta | Peer or regression beta, relevered to the target's capital structure. State the window and frequency. |
| Cost of debt | Weighted-average interest rate on the filing's debt, or the marginal yield on a comparable bond. |
| Tax rate | Forecast effective tax rate, not the statutory rate if they differ materially. |
| Weights | Market value of equity and net debt (total debt less cash) at the latest balance sheet. |

If net debt is negative (net cash), the debt weight is negative. Explain it in a footnote; do not floor it at zero. The model checks that the weights sum to 100% and that WACC exceeds terminal growth.

Sanity checks: WACC should be plausible for the currency (roughly 7–13% in USD, 9–16% in IDR for most listed non-financials). A WACC below the risk-free rate is a data error. A WACC above about 18% usually means the beta or the country premium is double-counted in one currency.

## 2. Unlevered discounted cash flow

- **Unlevered FCF** = EBIT × (1 − tax) + D&A − capex − increase in net working capital. This is what the model computes on `DCF!F11:J11`.
- **Forecast horizon:** five years. The terminal value carries everything after FY2029E; keep the explicit forecast honest about the fade to the terminal state.
- **Terminal value (blended):** `w_g × [FCF_2029 × (1+g) / (WACC − g)] + w_m × [EBITDA_2029 × exit multiple]`, both discounted at WACC for the full five years. Default weights 50/50 (`Assumptions!C26:C27`); the weights are inputs and must sum to 100%. The model requires WACC > g.
- **Equity bridge:** `EV = PV(FCF) + PV(TV)`; `equity = EV − net debt`; `value per share = equity / diluted shares`. For a non-controlling interest, subtract it from EV before the bridge and disclose.
- **Terminal-value share:** the PV of terminal value divided by EV. Above ~80% means the valuation rests on the terminal assumption; say so in the report and lean on the sensitivity grids.
- **Terminal exits:** the exit multiple should be at or below the peer median and defensible against the company's own history; terminal growth must not exceed long-run nominal GDP growth in the reporting currency.

## 3. Sensitivity grids (on the DCF tab)

| Grid | Rows | Columns | Held at base |
|---|---|---|---|
| 1 | WACC ±100 bp, ±50 bp | g −50 bp, −25 bp, base, +25 bp, +50 bp | exit multiple |
| 2 | WACC ±100 bp, ±50 bp | exit multiple ×0.8, ×0.9, ×1.0, ×1.1, ×1.2 | g |
| 3 | g −100 bp, −50 bp, base, +50 bp, +100 bp | exit multiple ×0.8 … ×1.2 | WACC |

Each grid's centre cell equals the base DCF value (`DCF!C28`) and the Checks tab enforces it. The axis values are formulas around the base inputs, so changing an input moves the whole grid; quote figures from the recalculated workbook (`*.calc.json`), not from memory.

## 4. Scenario DCF and the probability-weighted target

Three scenarios — Bear, Base, Bull — each with the same model structure and a delta to five drivers: revenue growth, gross margin, SG&A % of revenue, terminal growth and exit multiple. Probabilities (default 25% / 50% / 25%) must sum to 100% and the ordering must be Bull > Base > Bear unless a documented reason exists.

`price target = Σ p_i × value_i`; `upside = target / current price − 1`.

**Rating convention (fixed):**

| Rating | Condition |
|---|---|
| BUY | probability-weighted upside ≥ +15% |
| HOLD | upside between −10% and +15% |
| SELL | upside ≤ −10% |
| NOT RATED | a hard gate failed or required primary evidence is missing |

The rating is mechanical given the target and the price. If judgement says otherwise, change the inputs and the probabilities, not the threshold. Do not present the target as a price forecast for the next twelve months unless the horizon is stated: it is the probability-weighted value of the scenarios as modelled, on the run date.

## 5. Peer multiples cross-check

The Comps tab computes market cap, enterprise value and four multiples for the target and up to ten peers, then quartiles across peers only: P/E, EV/Revenue, EV/EBITDA, P/B, dividend yield. It applies the peer medians to the target's FY1 EBITDA, EPS and revenue and latest book value per share, and shows the average of the four implied values as the cross-check ("comps per share" in `analysis.json`).

Rules:
- Enterprise value = market cap + net debt (total debt − cash). Use the latest reported balance for net debt, not a forecast.
- Use FY1 (first forecast year) earnings metrics for the target, but trailing metrics for peers unless forecast peer data is sourced. Record which period each peer figure refers to.
- Exclude peers with negative earnings or negative book value from the median for that multiple (leave the cell blank or n/a) rather than letting a meaningless ratio distort the statistics.
- If fewer than three peers are available, show the multiples but say the quartiles are not meaningful.
- Explain why the target trades at a premium or discount; "the peer median" is evidence, not an answer.

## 6. Sector-specific primary methods

| Sector | Primary method | Cross-check | Go to |
|---|---|---|---|
| Banks | Dividend discount or residual income (P/TBV framework) | P/TBV and P/E versus ROTE | `sector-packs/banks.md` |
| Insurers | P/B versus sustainable ROE, or dividend discount | P/E, combined ratio and solvency | `sector-packs/insurers.md` |
| REITs / property | P/FFO and NAV (or P/NAV) | Dividend yield, cap rate | `sector-packs/reits.md` |
| Commodity producers | Normalised-margin DCF | EV/EBITDA versus peers | `sector-packs/` not included; state normalisation |
| Loss-making growth companies | Revenue multiple or rule-of-40 DCF | EV/Sales, gross-margin-adjusted | Explain why P/E is not meaningful |

For a sector using a non-DCF primary method, still fill the DCF tab if a forecast FCF is meaningful; otherwise set the DCF aside explicitly in the report and use the sector valuation as the `valuation.perShare` basis, with the method named. Never force a bank into an unlevered FCF DCF and call the output a value.

## 7. Reverse DCF and what is priced in

Before writing the thesis, ask what the current price implies. For a simple, defensible shortcut: the market enterprise value divided by the terminal-year unlevered FCF gives the FCF yield the market accepts today. Compare that with the DCF's implied terminal FCF yield at the same price; a large gap shows where the variant view lies. More precisely, solve for the growth or margin that sets the DCF value equal to the price, holding WACC and exit multiple constant. Present the result as "the price implies…", not as a prediction.

## 8. Presenting the valuation

- State the per-share value to the cent, but remember inputs are estimates: do not imply precision beyond the evidence.
- Show Bear, Base, Bull and the weighted target together, with probabilities.
- Show the WACC build and the terminal-value share.
- Show at least Grid 1 (WACC × g) and Grid 2 (WACC × exit) or refer to the model.
- State which method drives the target and which only cross-checks.
