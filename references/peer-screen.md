# Peer screen

A data-driven way to rank a list of companies before committing to a full `full` run. It needs one tidy table of metrics and produces a ranked table where every peer gets a tier and a reason. It does not produce ratings or targets. Run it with `scripts/peer_screen.py`; save the note as `lorn-output/_screens/<theme>_<YYYY-MM-DD>.md` next to the input CSV.

## The contract

**Input** (CSV file, or pasted text via `-` on stdin), one row per ticker and metric:

| Column | Meaning |
|---|---|
| `ticker` | Identifier, upper-cased by the script. One peer can span many rows. |
| `exchange` | Venue code (`JK`, `NYSE`, `SET`). Carried into the output. |
| `currency` | Currency of `value`. Must be the same for every row of one ticker. |
| `period_end` | The fiscal period the value refers to (`YYYY-MM-DD`). |
| `metric` | A named metric, the same name and unit for every peer (`ev_ebitda` as a multiple, `roe` in percent). |
| `value` | The number, in the peer's own currency and the metric's unit. Already scaled: the script never rescales. |
| `source` | Where it came from (vendor, filing, model tab). Kept per row for the audit trail. |

**Output:** a ranked table (Markdown by default, JSON with `--json`) with, per peer: rank, tier, composite score, per-metric ranks, the raw values, and the reason for the tier. The header states the as-of date, the base currency, whether FX was applied, and the period tolerance.

## Tiers

Each tier has one reason, printed in the table:

| Tier | Meaning |
|---|---|
| `pass` | Every metric present, period aligned, composite in the best `--pass-pct` (default 33%). |
| `near-miss` | Every metric present, composite in the next `--near-pct` (default 33%). |
| `fail` | Every metric present, composite lower. |
| `insufficient-data` | Something is missing: a metric, a period within tolerance, or an FX rate. The reason names it. |

The composite is an equal-weight average of the per-metric ranks, rescaled to 0-100 (0 = best rank in every metric, 100 = worst). Ranks are shown next to it so the user can re-weight by hand. Lower metric values rank better by default; use `--higher-is-better roe,net_margin` for metrics where more is better.

## Alignment rules (enforced, not suggested)

- **One currency.** Mixed currencies are refused unless a dated FX table is supplied (`--fx`, columns `currency,date,idr_per_unit`). Every rate must be dated within the period tolerance of the data as-of date, or it is refused as stale. Values in the table stay in their own currency; the composite ranks on converted values.
- **One period.** Period ends may differ by at most `--period-tolerance` days (default 45). A peer outside the window is `insufficient-data`, the rest still screen, and the header names the period used (the latest `period_end`). Do not widen the tolerance to hide a stale peer: widening is a documented choice, and the report should say it.
- **No imputation.** A blank or unreadable value is never filled from a peer average or a trend. That peer is `insufficient-data` with the metric named.
- **One definition per metric.** Same formula, same unit, same sign convention for every peer. If two sources define ROE differently (average vs year-end equity), pick one and label it, or list them as different metrics (`roe_avg`, `roe_end`).
- **No duplicates.** The same ticker and metric twice is refused (two vintages from two vendors is a decision, not a merge the script should make).
- **Deterministic.** Peers are ordered by tier, then composite, then ticker. The same input gives the same table.

## Metric selection by sector pack

Pick the metrics that the sector makes meaningful; the sector packs say what each one means for that industry.

| Sector | Starter metrics | Why |
|---|---|---|
| Consumer / retail | `ev_ebitda`, `pe`, `fcf_yield`, `roe` | Margin and cash matter; net debt is meaningful. |
| Banks | `pb`, `pe`, `roe` | EV/EBITDA and net debt are not meaningful; use equity multiples and returns from `sector-packs/banks.md`. |
| Insurers | `pb`, `pe`, `combined_ratio_style` | Embedded value and combined ratios per `sector-packs/insurers.md`. |
| REITs | `p_ffo`, `cap_rate`, `dividend_yield` | Per `sector-packs/reits.md`; EV/EBITDA is a secondary check. |

Never mix a bank and a manufacturer in one EV/EBITDA ranking. Screen within one industry and say which pack you used.

## The screen universe and its cut-off

Every screen note starts with one line stating the universe and its cut-off: which names were considered, how they were chosen (index, sector, a user list), the as-of dates for prices and fundamentals, and the count. A ranking is only as good as the set it ranks; a peer left out without a reason is a silent bias.

## Worked example

`tests/fixtures/peer_screen/clean_set.csv` (five Indonesian retailers, FY2025, IDR, default metrics `ev_ebitda,pe,roe`, lower is better):

```text
python scripts/peer_screen.py tests/fixtures/peer_screen/clean_set.csv --pass-pct 35 --near-pct 25
```

| Rank | Ticker | Tier | Composite % | ev_ebitda | pe | roe |
|---:|---|---|---:|---:|---:|---:|
| 1 | MIDI | pass | 33.3 | 4.2 | 14.1 | 21 |
| 2 | RALS | pass | 33.3 | 5.1 | 16.9 | 14.8 |
| 3 | ACES | near-miss | 58.3 | 6.8 | 22.5 | 12.4 |
| 4 | AMRT | near-miss | 58.3 | 5.51 | 18.4 | 17.6 |
| 5 | MAPI | fail | 66.7 | 7.4 | 25.2 | 9.9 |

MIDI and RALS tie at 33.3 (both total rank 7 of 15) and are ordered alphabetically. AMRT has the middle value of every metric, so it ranks 3/3/4.

## Before trusting a screen

- Check the units (IDR million vs billion, percent vs fraction) with the column-profile tip in `data-sourcing.md`.
- Look at the counts line: a screen where half the peers are `insufficient-data` is a data problem, not a ranking.
- Keep the input CSV with the note so the screen is reproducible.
- No ratings or price targets from a screen; a screen ranks, a full run values.
