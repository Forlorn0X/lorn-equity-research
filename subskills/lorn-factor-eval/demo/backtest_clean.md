# Backtest hygiene: synthetic_revision_top_half (lorn.backtest-hygiene/1.0)

Overall: **PASS** (7 PASS, 0 FAIL)

| Rule | Status | Detail |
|---|---|---|
| `period_defined` | PASS | period 2025-01-02 to 2025-06-30 |
| `data_history_covers_lookback` | PASS | data 2024-01-02 to 2025-06-30 covers the period with 366 calendar day(s) before start for 20 lookback bar(s) |
| `rebalance_within_data_frequency` | PASS | weekly rebalance every 5 bar(s) on daily data |
| `costs_declared` | PASS | commission 5 bps + slippage 10 bps + borrow 0 bps = 15 bps |
| `no_same_bar_trade` | PASS | execution lag 1 bar(s) after the signal |
| `universe_point_in_time` | PASS | universe defined as of 2024-12-31, on or before period start 2025-01-02 |
| `delisted_names_retained` | PASS | delisting.retain_delisted is true |
