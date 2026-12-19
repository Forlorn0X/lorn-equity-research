---
name: lorn-factor-eval
description: Evaluate a proposed equity factor or signal honestly before it affects a rating, screen or target. Scores a tidy factor panel for IC, RankIC, ICIR, mean IC per horizon, factor decay and coverage per date; runs static PASS/FAIL hygiene checks on a proposed backtest config; keeps an append-only experiment log. Use when testing a factor, judging a signal, reviewing quant evidence, or recording an experiment. Does not build models, value companies or trade.
license: MIT
---

# Lorn Factor Eval

**One job:** tell the truth about a factor or signal before it is allowed to influence a research call. A factor earns a place only if its signal is measured on aligned dates and labels, its decay is visible, its proposed backtest passes basic hygiene and the trial is recorded whether it worked or not.

This is a sub-skill of `lorn-equity-research` (router) and also works as a standalone skill. Ideas are distilled from Microsoft Qlib and Microsoft RD-Agent (both MIT); no code from either is vendored and neither is a dependency. Only Python 3.10+, numpy and the standard library are used.

## Use when

- Someone proposes a factor, signal, score or ranking and asks whether it "works" or should enter a screen, rating or model.
- You need IC, RankIC, ICIR, mean IC per horizon, a decay curve or coverage per date from a factor panel.
- A backtest is proposed and its config needs checking for lookahead, missing costs, unusable rebalance cadence or dropped delisted names.
- You are running a hypothesis-by-hypothesis factor trial and need an append-only record that keeps rejected ideas.

## Do not use when

- The task is building, recalculating or changing the DCF workbook, reports or rating: use `lorn-equity-research` itself.
- You are screening peers on financial metrics: use `references/peer-screen.md` in the main skill.
- You need a live backtest engine, portfolio optimiser, order execution, position sizing or investment advice. This skill evaluates evidence and stops there.
- The task is derivatives pricing or Greeks: use `lorn-risk-analytics` when it is built.
- You want to install or call Qlib or RD-Agent. They are optional reading, never a requirement, and no script here imports them.

## Inputs and outputs

| Item | Contract |
|---|---|
| Factor panel | CSV with required columns `date,ticker,factor,forward_return`. `factor` is the numeric exposure; blank or NA cells are missing, never imputed. Optional `factor_name` (label for multi-factor files), `horizon` (days, positive integer, default 1), `window_days` (days actually covered by the forward return, default horizon). Other columns are ignored. |
| Backtest config | JSON object: `name`, `period{start,end}`, `data{start,end,frequency}`, `lookback{bars}`, `rebalance{frequency,every_bars}`, `signal{horizon_bars,execution_lag_bars}`, `costs{commission_bps,slippage_bps,borrow_bps}`, `universe{point_in_time,as_of,definition}`, `delisting{retain_delisted,handling}`. |
| Experiment entry | JSON object with exactly `id, date, hypothesis, change, data_snapshot, metrics, verdict, notes`; `verdict` is `promising`, `rejected` or `inconclusive`; `metrics` is a non-empty object of finite numbers. Schema: `assets/experiment-log.schema.json`. |
| Outputs | Factor statistics as Markdown and/or JSON; PASS/FAIL per rule for a backtest config (never one opaque score); append-only JSONL experiment log; deterministic exit codes. |

## Commands

Run from this folder. Every script is deterministic and offline: same input, same bytes out; no network, clock or randomness.

```bash
# 1. Factor statistics (Markdown to stdout, or --json; or write files)
python scripts/factor_stats.py tests/fixtures/factors.csv --json
python scripts/factor_stats.py tests/fixtures/factors.csv --out-json demo/factor_stats.json --out-md demo/factor_stats.md

# 2. Backtest config hygiene: PASS/FAIL per rule
python scripts/backtest_hygiene.py tests/fixtures/backtest_clean.json
python scripts/backtest_hygiene.py tests/fixtures/backtest_flagged.json

# 3. Append-only experiment log
python scripts/experiment_log.py append demo/experiment_log.jsonl tests/fixtures/experiments/exp-0001.json
python scripts/experiment_log.py list demo/experiment_log.jsonl --verdict rejected
python scripts/experiment_log.py verify demo/experiment_log.jsonl
```

| Script | Exit codes |
|---|---|
| `factor_stats.py` | 0 ok; 3 input refused (missing column, bad date or number, duplicate key, empty horizon filter); 2 unreadable file or bad flag. |
| `backtest_hygiene.py` | 0 all rules PASS; 1 at least one rule FAIL (output still printed); 2 unreadable or malformed JSON. |
| `experiment_log.py` | 0 ok; 3 refused or corrupt (invalid entry, duplicate id, broken log on verify); 2 unreadable input or bad usage. |

## Factor statistics: what is computed

For each factor, horizon and date, over the names with a usable factor value, a usable forward return and `window_days >= horizon`:

- **IC:** Pearson correlation of factor and forward return across names.
- **RankIC:** Spearman correlation (average ranks for ties).
- **ICIR:** mean IC divided by sample standard deviation of the dated IC series. Raw, not annualised. `t-stat = ICIR * sqrt(n_dates)` is descriptive only.
- **Mean IC per horizon:** average dated IC (and RankIC) for each horizon.
- **Decay curve:** per horizon, mean IC and RankIC, change versus the shortest horizon with a defined mean, and ratio versus that base horizon.
- **Coverage per date:** rows, valid names, coverage ratio, and the date's IC and RankIC.
- **`warnings[]`:** sorted, per factor and aggregated at the top level. Covers constant factor or return on a date, fewer than `--min-names` (default 5) valid names, missing factor or return cells, a return window shorter than the horizon, overlapping forward-return windows, ticker gaps and a monotonically falling ticker count (survivorship suspect).

A date with an undefined correlation is excluded with a warning; it is never patched. IC values are rounded to 6 decimals and summaries are computed from those rounded values, so every reported statistic can be reproduced from the series. `--horizons 1,5` restricts the report to selected horizons.

## Backtest hygiene: rules checked, in fixed order

`period_defined` → `data_history_covers_lookback` → `rebalance_within_data_frequency` → `costs_declared` → `no_same_bar_trade` → `universe_point_in_time` → `delisted_names_retained`.

Frequencies are `daily`, `weekly` or `monthly`. Lookback history uses a deliberately lenient calendar-day proxy (1/7/30 days per bar). Costs must be explicit, finite, non-negative and total more than zero. Execution lag must be an integer of at least 1 bar. Passing proves the config is not obviously self-defeating; it does not prove the backtest is right or profitable.

## Experiment loop

Hypothesis (pre-register the success criterion) → run one change on a fixed snapshot → evaluate → record the verdict. Write the hypothesis and success criterion before looking at the numbers. Rejected entries are never edited or deleted; they stay as evidence. Full loop and verdict definitions: [references/rd-agent-loop.md](references/rd-agent-loop.md).

## Claim only what the stats support

1. Quote IC, RankIC, coverage and `n_dates` together; never an ICIR without the number of dates.
2. Do not call a result significant from a short panel; say how many dates it has.
3. Disclose overlapping forward-return windows whenever the horizon exceeds the gap between decision dates; the t-stat is overstated.
4. Report decay honestly, including sign flips and `null` ratios or changes.
5. A missing value, a constant cross-section or a short window is excluded and reported, never imputed or hidden.
6. A factor that has only passed `factor_stats.py` is a candidate, not a rating input. It still needs a clean hygiene config and an out-of-sample follow-up.
7. A backtest config that fails any rule is fixed before any result is computed, not explained away.
8. Every trial, including a rejected one, stays in the experiment log with a useful note.
9. No script here touches the DCF workbook, rating thresholds, target or reports, and no output is investment advice.

## References

- [references/qlib-concepts.md](references/qlib-concepts.md): point-in-time data, label alignment, splits by time, IC/RankIC/ICIR, decay, turnover, costs, lookahead checklist.
- [references/rd-agent-loop.md](references/rd-agent-loop.md): the four-step experiment loop (hypothesise, run one change, evaluate, record), verdicts, and how each field of the log is used.
- [references/factor-checklist.md](references/factor-checklist.md): the two-minute reviewer checklist.
- [assets/experiment-log.schema.json](assets/experiment-log.schema.json): JSON Schema 2020-12 for one experiment entry.
- [demo/README.md](demo/README.md): worked demo on synthetic fixtures and the exact commands that reproduce its files.

## File layout

```text
lorn-factor-eval/
  SKILL.md                         this file
  references/                      qlib-concepts.md, rd-agent-loop.md, factor-checklist.md
  scripts/                         factor_stats.py, backtest_hygiene.py, experiment_log.py
  assets/                          experiment-log.schema.json
  tests/                           test_factor_stats.py, test_backtest_hygiene.py,
                                   test_experiment_log.py, test_skill_contract.py
  tests/fixtures/                  factors.csv, hand_checked.csv, warnings_panel.csv,
                                   backtest_clean.json, backtest_flagged.json, experiments/
  demo/                            committed outputs + README.md
```

*Research and educational analysis only, not investment advice.*
