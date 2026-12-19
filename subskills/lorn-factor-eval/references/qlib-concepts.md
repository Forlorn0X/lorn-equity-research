# Qlib-style factor evaluation concepts

Distilled from the methodology of Microsoft Qlib (MIT licence). No Qlib code is vendored and Qlib is not a dependency: `scripts/factor_stats.py` and `scripts/backtest_hygiene.py` implement the checks below with numpy and the standard library. The goal is the discipline Qlib's research workflow enforces, not its engine.

## 1. Point-in-time data

A factor is scored only with what was knowable on the decision date.

- Use the values as first reported for that date. A later restatement is a new vintage and must be labelled as such.
- Freeze the universe as of the decision date. A list of today's index members applied to last year is a lookahead; `backtest_hygiene.py` checks `universe.point_in_time` and `universe.as_of`.
- Keep delisted names and their last available price. Dropping names that later left the index removes the losers and flatters returns.
- Never backfill a missing factor or return from a later filing, a peer average or a model. Missing stays missing and shows up as lower coverage.

## 2. Label and horizon alignment

The forward return is the label. It must start after the decision and end exactly `horizon` days later.

- The factor is computed from data available at the close of date `t`; the return is measured from that point forward, for example close `t` to close `t + h`.
- The trade cannot fill on the same bar that produced the signal. Require at least one bar of execution lag; the hygiene check fails `execution_lag_bars < 1`.
- A return window that is shorter than the stated horizon is not the label you think it is. Rows with `window_days < horizon` are excluded by `factor_stats.py` and listed in `warnings[]`.
- Labels and features must be separated. In Qlib expression terms a label uses a negative `Ref` offset such as `Ref($close, -h)`, which reads future prices; that is valid only for the label. A feature built from the same expression leaks the answer.
- Daily decision dates with a 5-day horizon overlap. Overlapping labels make consecutive IC values serially correlated, so a t-stat computed as if dates were independent is overstated; `factor_stats.py` warns when decision dates are closer together than the horizon.
- Horizon is declared in the data (`horizon` column, default 1), not inferred from a column name.

## 3. Splits by time, not at random

- Split train, validation and test in chronological order. Random shuffles leak the future into the past through nearby, overlapping labels.
- Leave a gap of at least one label horizon between train and test boundaries so a label that starts in train does not end in test. For walk-forward evaluation, retrain only on data before each test window.
- Fit any preprocessing that learns from data (winsorising limits, scaling, neutralising loadings) on the training window only and freeze it for validation and test. Qlib separates these stages into learn-time and inference-time processors for the same reason. `factor_stats.py` is descriptive and applies no fitting.
- Report results on the test window separately from anything used to choose the factor. A factor discovered on the test window has no out-of-sample record.

## 4. Metrics

For each factor, horizon and date `t`, across the names with a usable factor value and forward return:

| Metric | What it measures | Formula |
|---|---|---|
| IC | Direction and strength of the linear cross-sectional relation | Pearson correlation of factor and forward return across names |
| RankIC | The same relation on ranks, resistant to outliers | Spearman correlation (Pearson on average ranks) |
| Mean IC per horizon | Average of the dated IC series | `mean(IC_t)` over dates with a defined IC |
| ICIR | Signal-to-noise of the IC series | `mean(IC_t) / sample std(IC_t)`, raw, not annualised |
| t-stat | Descriptive scale of ICIR | `ICIR * sqrt(number of dates used)` |
| Positive share | How often the sign was right | fraction of dated IC values `> 0` |

Reading them together:

- High mean IC with a low positive share means a few big days carry the average. High RankIC with low IC means the relation is monotone but non-linear or outlier-sensitive.
- ICIR depends on the sample: four dates can produce a large ratio from one unusual date. Always report `n_dates` with ICIR and never describe a short panel as statistically significant.
- A cross-section needs enough names to say anything. `--min-names` (default 5) excludes thinner dates and warns.
- A constant factor or constant return on a date has no defined correlation. That date is excluded with a warning, never patched.
- Rounding: IC values are rounded to 6 decimals before summaries are computed, so the JSON reproduces every downstream number exactly.

## 5. Factor decay

Decay asks how fast the signal fades as the forward window lengthens.

- Score the same panel at each declared horizon (`horizon` = 1, 5, 20, ...).
- `decay[]` reports, for each horizon, mean IC and mean RankIC, the change versus the shortest horizon with a defined mean, and the ratio versus that base horizon.
- A ratio near 1 means the signal survives; a ratio falling toward 0 means it decays; a negative ratio means it flips sign and the longer horizon is a different bet.
- Ratios are `null` when the base mean IC is zero, and changes are `null` when either horizon has no defined mean. Do not replace them with a number.
- A factor that only works at a horizon longer than your rebalance interval is being traded before its signal pays.

## 6. Turnover and cost-aware backtests

A gross IC is not a strategy. Before a factor influences a rating, screen or target, the proposed backtest config must survive `scripts/backtest_hygiene.py`:

- **Rebalance within the data.** A weekly rebalance on monthly data invents observations. Rebalance frequency must be the same as or coarser than the data frequency, and `rebalance.every_bars` must be a positive integer.
- **Enough history for the lookback.** `data.start` must precede the period start by at least `lookback.bars` at the data's frequency (calendar-day proxy: 1 day per daily bar, 7 weekly, 30 monthly). The data must also cover the period end.
- **Declare costs.** Commission and slippage in basis points, finite and non-negative; borrow if relevant. A zero total is a failed rule, not a free lunch. Costs are applied per turnover in the real backtest; this script checks that they exist.
- **No same-bar signal and trade.** `execution_lag_bars` is an integer of at least 1.
- **Point-in-time universe.** `point_in_time` is true, `as_of` is a valid date on or before the period start, and the definition is written down.
- **Delisted names retained.** `retain_delisted` is true.

The script is a static gate. Passing it does not prove a backtest is profitable or even well implemented; failing it means the proposed run should not be built until the config is fixed.

## 7. Lookahead checklist

Run this in two minutes before trusting any factor number:

- [ ] Every input was knowable on the decision date.
- [ ] The universe is point-in-time and its as-of date is recorded.
- [ ] Delisted names stay in the sample.
- [ ] Forward return starts after the decision and ends exactly `horizon` days later.
- [ ] Trades fill at least one bar after the signal.
- [ ] No feature reads a future price, filing or restatement.
- [ ] Train, validation and test are split by time with a horizon-sized gap.
- [ ] Any fitted preprocessing was fitted on train only.
- [ ] Missing values were excluded, never filled with future or peer data.
- [ ] The date count is reported next to ICIR, and overlapping labels are disclosed.

## What this skill takes from Qlib, and what it does not

Takes: the point-in-time mindset, label/horizon alignment, chronological evaluation, IC/RankIC/ICIR reporting, decay across horizons, turnover and cost awareness, and the lookahead checklist.

Does not take: the Qlib engine, data server, expression language, model zoo or any import of `qlib`. If a future project installs Qlib for large-scale factor mining, treat it as an optional extra behind the same contracts, never as a requirement of this skill.
