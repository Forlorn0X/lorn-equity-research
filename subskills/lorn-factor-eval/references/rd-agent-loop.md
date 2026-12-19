# RD-Agent-style experiment loop

Distilled from the research loop used by Microsoft RD-Agent (MIT licence). No RD-Agent code is vendored and it is not a dependency. What is borrowed is the habit: state a falsifiable hypothesis, make one change, measure it on a fixed snapshot, and write the verdict down whether it worked or not.

## The loop

Four steps, one hypothesis at a time. Nothing moves to the next step until the current one is written down.

1. **Hypothesise.** Start from a specific observation ("revision breadth leads 1-day returns in the panel") and write it as one falsifiable sentence. A hypothesis that cannot fail is not a hypothesis. Before running anything, pre-register the metric, the horizon, the criterion for success and the snapshot it will run on. Choose one primary metric; ICIR or mean IC, not whichever looks best afterwards. The baseline is the prior experiment or the zero-signal case.
2. **Run one change.** Change one thing relative to the baseline: the factor definition, the horizon, the universe filter, the cost assumption. Two changes at once make the result unattributable. For a new factor the change is "add this factor to the baseline". Run it on a fixed snapshot: the same data the baseline used, or a later slice for an out-of-sample check. Never widen the sample after seeing a weak result. `scripts/factor_stats.py` produces the metrics; `scripts/backtest_hygiene.py` gates any proposed backtest config before it is built.
3. **Evaluate.** Compare the numbers with the pre-registered criterion, in scope and out of it. Assign one verdict and write the reason in `notes` in plain words.
4. **Record.** Append the entry to the JSONL log with `scripts/experiment_log.py append`. The entry is never edited afterwards. Choose the next trial from what the record now says, including what it says about the failures.

The record accumulates even when a trial fails. RD-Agent's lesson is that the failed branches are the map: they stop the next attempt from repeating a rejected idea under a new name.

## Verdicts

| Verdict | Use it when | What happens next |
|---|---|---|
| `promising` | The primary metric met the pre-registered criterion, coverage was adequate and the result is not explained by a known defect | One follow-up trial: out-of-sample dates, higher costs, or a neighbouring horizon. Never jump from one promising entry to a rating or target. |
| `rejected` | The criterion failed and a plausible defect is ruled out | Stop. The entry stays on file. Revisit only with a different hypothesis or a new snapshot, recorded as a new id. |
| `inconclusive` | The test could not answer the question: too few dates, missing horizon, incomplete coverage, a confound | Fix the data or test design first. Do not count an inconclusive trial as support, and do not quietly reclassify it later. |

There is no "delete entry" verdict. If a trial was designed wrongly, record the corrected trial under a new id and say in `notes` what was wrong with the earlier one. An entry that needs to disappear is usually an entry whose `verdict` or `notes` was written before the numbers were read.

## Where each step lives

| Loop step | Artifact | Field or flag |
|---|---|---|
| Hypothesis | Experiment entry | `hypothesis` |
| One change | Experiment entry | `change` |
| Fixed snapshot | Experiment entry | `data_snapshot` |
| Metrics | `factor_stats.py` result | `metrics` (finite numbers only) |
| Pre-registered criterion and outcome | Experiment entry | `verdict` |
| What was learned | Experiment entry | `notes` |
| Append-only record | `experiment_log.py append` | JSONL line in canonical field order |
| Cross-checks and counts | `experiment_log.py verify`, `list` | per-verdict counts, duplicate-id detection |

## Good entry, weak entry

A useful hypothesis names the panel, direction and horizon; a useful note says what would change the next trial.

- Good: hypothesis "Ranking names on earnings_revision predicts 1-day forward returns"; change "Baseline: cross-sectional rank, long top half, 1-day horizon"; notes "Direction positive on 4 of 4 dates, but only 4 dates; ICIR is descriptive, needs a longer panel".
- Weak: hypothesis "Test the factor"; change "Try some variants"; notes "Looks good". It cannot fail, hides what changed and gives the next person nothing.

## Anti-patterns the log exists to stop

- **Metric shopping.** Trying IC, RankIC, long-short spread and three horizons until one looks good. Pre-register one; report the rest as secondary.
- **Moving the goalposts.** Changing the success threshold after seeing the numbers. Write a new entry with a new hypothesis instead.
- **Silent retries.** Rerunning a rejected idea with a cosmetic rename. The log makes the earlier verdict visible.
- **Winner-only memory.** Reporting only promising entries. The `list` and `verify` commands show the full count per verdict, including rejected.
- **Editing history.** "Fixing" an old entry to look better. Append a correction or explanation as a new entry.
- **Claiming more than the sample allows.** A handful of dates, high IC and a large ICIR are not evidence of a durable premium. State `n_dates`, coverage and overlapping-label caveats in `notes`.
