# Backtest hygiene: flagged_rebalancing_august_hindsight (lorn.backtest-hygiene/1.0)

Overall: **FAIL** (1 PASS, 6 FAIL)

| Rule | Status | Detail |
|---|---|---|
| `period_defined` | PASS | period 2025-01-02 to 2025-06-30 |
| `data_history_covers_lookback` | FAIL | data ends 2025-05-30, before period end 2025-06-30; only 0 calendar day(s) of history before period start; lookback.bars 20 needs at least 600 at monthly frequency |
| `rebalance_within_data_frequency` | FAIL | rebalance frequency daily is finer than data frequency monthly |
| `costs_declared` | FAIL | total cost is 0 bps (commission 0, slippage 0, borrow 0); a zero-cost backtest is not a cost assumption |
| `no_same_bar_trade` | FAIL | signal.execution_lag_bars is 0: the signal trades on the bar that produced it |
| `universe_point_in_time` | FAIL | universe.point_in_time must be true, got False; universe.definition is missing or empty; universe.as_of 2025-07-15 is after period start 2025-01-02 |
| `delisted_names_retained` | FAIL | delisting.retain_delisted must be true, got False; dropping delisted names flatters returns |
