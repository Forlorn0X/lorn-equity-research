# Peer-screen starter

A lightweight way to rank a list of companies before committing to a full `full` run. It needs only public market data and one year of reported financials per company; it does not produce ratings or targets. Output: `lorn-output/_screens/<theme>_<YYYY-MM-DD>.md` plus the CSV used.

## Inputs

One row per company with a source for each field:

| Field | Meaning | Source |
|---|---|---|
| ticker, name, exchange | Identification | Exchange / vendor |
| price, currency, asOf | Close on a stated date | Market data |
| sharesDiluted | Latest diluted count (market cap uses latest count; EPS uses weighted average — note the difference) | Latest filing |
| marketCap | price × shares | Derived |
| netDebt | Total debt − cash and equivalents (latest balance sheet). For banks and insurers this is not meaningful; see sector packs | Latest filing |
| ev | marketCap + netDebt | Derived |
| revenue, ebitda, ebit, netIncome, eps, bvps, dps | Latest reported fiscal year (or FY1 estimate if sourced) | Filing / data vendor |
| equity, totalAssets | For ROE, ROA, P/B | Latest filing |
| sector, country, fiscalYearEnd | Classification and comparability | Exchange / vendor |

## Metrics to compute (with code)

| Metric | Formula | Use |
|---|---|---|
| P/E | price / eps | Earnings multiple; exclude if EPS ≤ 0 |
| EV/EBITDA | ev / ebitda | Capital-structure neutral; exclude if EBITDA ≤ 0 |
| EV/EBIT | ev / ebit | Cross-check when D&A differs |
| EV/Sales | ev / revenue | Useful when margins are nil or negative |
| P/B | price / bvps | Banks, insurers, asset-heavy |
| Dividend yield | dps / price | Income screen |
| ROE | netIncome / average equity | Quality |
| Net margin | netIncome / revenue | Profitability |
| Net debt / EBITDA | netDebt / ebitda | Solvency; not for banks/insurers |
| FCF yield (where CFO and capex available) | (cfo − |capex|) / marketCap | Cash generation |
| PEG-style growth ratio (optional) | P/E ÷ expected EPS growth % | Only with a sourced growth estimate |

Use simple, documented formulas. Quartiles: median is the 50th percentile; 25th and 75th as in the Comps tab. With fewer than five peers say so.

## Screen output

1. **Universe table** — ticker, name, country, market cap, EV, P/E, EV/EBITDA, P/B, dividend yield, ROE, net debt/EBITDA; units stated; as-of date.
2. **Ranking table** — composite rank (for example equal-weight rank on EV/EBITDA, P/E, ROE, FCF yield) with the method stated; show the individual ranks so the user can re-weight.
3. **Exclusions and data gaps** — every company dropped and why (negative earnings, missing data, different fiscal year).
4. **Short list** — three to five names that merit a full run, one sentence each on why.
5. **Save the raw data** as CSV next to the note so the screen is reproducible.

## Template (Markdown)

```
# <Theme> — Peer Screen
**Screen date <date> · Data as of <date> · Source: <vendor/filings> · <N> companies**

## Universe
| Ticker | Company | Exch | Mkt cap (USD m) | EV (USD m) | P/E | EV/EBITDA | P/B | Div yield | ROE | Net debt/EBITDA |
...
## Ranking (equal-weight composite of EV/EBITDA, P/E, ROE, FCF yield)
| Rank | Ticker | Composite | EV/EBITDA rank | P/E rank | ROE rank | FCF yield rank |
...
## Exclusions and gaps
## Short list for full coverage
```

## Rules

- No ratings or price targets from a screen; a screen ranks, a full run values.
- State the as-of date for prices and the fiscal year for fundamentals; do not mix FY2024 fundamentals for one company with FY2025 for another without labelling it.
- Different currencies: convert to one currency with a dated FX rate, or present separate tables; do not compare rupiah EV with dollar EV.
- Sector mixes: a bank and a manufacturer do not belong in one EV/EBITDA ranking. Screen within an industry.
- IDX small caps: check free float and liquidity (average daily value traded, if sourced) and flag names where the price may not be investable at scale.
