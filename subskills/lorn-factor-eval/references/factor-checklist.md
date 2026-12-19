# Factor review checklist (two minutes)

Use this before a factor, signal or backtest claim is allowed to influence a screen, rating or target. Any unchecked item blocks the claim; it does not need a debate. Tick the box or say plainly what is missing.

## Data and labels

- [ ] The panel has the required tidy columns `date, ticker, factor, forward_return` and states any `factor_name`, `horizon` and `window_days`.
- [ ] Each factor value was knowable on its decision date; no restated or later-vintage figure is mixed in.
- [ ] The universe is point-in-time with a written `as_of` on or before the period start.
- [ ] Delisted names are retained; the ticker count does not fall monotonically without an explanation.
- [ ] No ticker has an unexplained gap between its first and last appearance.
- [ ] `factor_stats.py` ran with no refused input and the `warnings[]` list has been read, not skipped.
- [ ] Coverage per date is reported and acceptable; missing factor or return values were excluded, never filled.
- [ ] `window_days` is at least the horizon for every row used; short windows were excluded by the script, not hand-waved.
- [ ] Labels and features do not share a future-looking expression.

## Statistics

- [ ] IC and RankIC are both reported; a gap between them is explained (outliers or non-linearity).
- [ ] Mean IC is shown per horizon, with the number of dates used (`n_dates`).
- [ ] ICIR is labelled raw and not annualised; it is not quoted without `n_dates`.
- [ ] The t-stat is treated as descriptive; overlapping labels are disclosed when decision dates are closer than the horizon.
- [ ] A panel with only a handful of dates is described as short, not significant.
- [ ] The decay table is shown: mean IC and RankIC by horizon, change and ratio against the base horizon.
- [ ] Dates with constant factor or constant return were excluded with a warning, not patched.
- [ ] Nothing in the write-up claims an economic reason the data do not test.

## Backtest hygiene

- [ ] `backtest_hygiene.py` returns PASS on the config that will be used; every FAIL is fixed before running anything.
- [ ] `period_defined`: period start is before period end.
- [ ] `data_history_covers_lookback`: data spans the period and starts early enough for the lookback.
- [ ] `rebalance_within_data_frequency`: rebalance is not finer than the data and `every_bars` is a positive integer.
- [ ] `costs_declared`: commission and slippage are explicit, finite, non-negative and the total is above zero.
- [ ] `no_same_bar_trade`: `execution_lag_bars` is an integer of at least 1.
- [ ] `universe_point_in_time`: point-in-time flag is true, `as_of` is valid and not after the period start, definition is non-empty.
- [ ] `delisted_names_retained`: `retain_delisted` is true.
- [ ] Turnover and costs are discussed together; a gross IC is never presented as a net return.

## Experiment discipline

- [ ] The hypothesis was written as one falsifiable sentence before running the trial.
- [ ] One change from the baseline is named in `change`.
- [ ] The metric, horizon and success criterion were fixed before the numbers were seen.
- [ ] The entry has all eight fields: `id, date, hypothesis, change, data_snapshot, metrics, verdict, notes`.
- [ ] `verdict` is exactly `promising`, `rejected` or `inconclusive`.
- [ ] The entry was appended with `experiment_log.py append`; older entries were not edited.
- [ ] `experiment_log.py verify` passes and `list` shows the rejected entries still present.
- [ ] Every failed trial is still in the log with a useful note.
- [ ] An `inconclusive` result is not counted as support.

## The claim test

Say the claim out loud in one sentence. If it uses "strong", "significant", "robust" or "works" without the number of dates, IC, RankIC, coverage and costs beside it, rewrite it until it does, or drop the adjective. Claim only what the stats support.
