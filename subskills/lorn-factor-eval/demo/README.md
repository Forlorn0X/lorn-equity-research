# Worked demo (synthetic data)

Every ticker, date, factor value, forward return and backtest config in `tests/fixtures/` is synthetic. The names (`AAA`...`FFF`, `earnings_revision`, `price_momentum`) are labels for a reproducible fixture, not evidence about any real security or market. The files in this folder are committed script output, produced offline and deterministically.

## Files

| File | Produced by | What it shows |
|---|---|---|
| `factor_stats.json` | `factor_stats.py` | Machine-readable IC, RankIC, ICIR, mean IC per horizon, decay, coverage per date and warnings for two factors on a 4-date, 6-name panel (96 rows). |
| `factor_stats.md` | `factor_stats.py` | The same report as readable tables. |
| `backtest_clean.json` | `backtest_hygiene.py` | PASS/FAIL per rule for a config that passes all seven rules. |
| `backtest_clean.md` | `backtest_hygiene.py` | Readable PASS table for that config. |
| `backtest_flagged.md` | `backtest_hygiene.py` | A config that fails six of seven rules (1 PASS, 6 FAIL); the command exits 1 by design. |
| `experiment_log.jsonl` | `experiment_log.py` | Three append-only entries: one promising, one rejected (kept on file), one inconclusive. |

## Reproduce

Run from the skill root. Two runs produce byte-identical files; `tests/test_skill_contract.py` checks that against this folder.

```bash
python scripts/factor_stats.py tests/fixtures/factors.csv --out-json demo/factor_stats.json --out-md demo/factor_stats.md
python scripts/backtest_hygiene.py tests/fixtures/backtest_clean.json --out-json demo/backtest_clean.json --out-md demo/backtest_clean.md
python scripts/backtest_hygiene.py tests/fixtures/backtest_flagged.json --out-md demo/backtest_flagged.md

python scripts/experiment_log.py append demo/experiment_log.jsonl tests/fixtures/experiments/exp-0001.json
python scripts/experiment_log.py append demo/experiment_log.jsonl tests/fixtures/experiments/exp-0002.json
python scripts/experiment_log.py append demo/experiment_log.jsonl tests/fixtures/experiments/exp-0003.json
python scripts/experiment_log.py verify demo/experiment_log.jsonl
```

The append commands build `experiment_log.jsonl` from a fresh path in that order. Running them again against the committed log is refused (duplicate id), which is the append-only rule working: existing entries are never rewritten.

Expected command results: `factor_stats.py` and `backtest_hygiene.py` on the clean config exit 0; the flagged hygiene run exits 1 (rule failures, full table still printed); the three appends print `appended exp-0001 (promising)`, `appended exp-0002 (rejected)` and `appended exp-0003 (inconclusive)`; `verify` prints `OK: 3 entries (promising 1, rejected 1, inconclusive 1)`.

## What the numbers say

- **`earnings_revision`:** mean IC 0.968692 (1-day) and 0.930275 (5-day), mean RankIC 0.957143 and 0.928571, on 4 decision dates. Decay versus the 1-day horizon: IC ratio 0.960341. Coverage is 1.0 on every date and horizon.
- **`price_momentum`:** mean IC -0.146340 (1-day) and -0.111324 (5-day), mean RankIC -0.057143 and -0.121428. Negative at both horizons with sign flips by date; the rejected log entry records it. Its 5-day coverage on 2025-01-07 is 5 of 6 (0.833333) because the forward return for `FFF` is missing.
- **Warnings shown:** both factors trigger the overlapping-window warning at the 5-day horizon because decision dates are one day apart; `price_momentum` also lists the missing 5-day return. The ICIR values are descriptive only: four dates is a short panel and the overlapping 5-day labels mean the t-stat is overstated.
- **Backtest hygiene:** the clean config passes all seven rules (15 bps total cost, one-bar execution lag, point-in-time universe dated 2024-12-31, delisted names retained). The flagged config fails data coverage/lookback, rebalance frequency, costs, execution lag, point-in-time universe and delisting.
- **Experiment log:** three entries, three verdicts, including the rejected trial so it cannot be quietly rediscovered as new.

These fixture numbers show the format and the mechanics. They are not a claim that either factor earns a return in a real market.
