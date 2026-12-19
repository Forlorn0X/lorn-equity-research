# Factor statistics (lorn.factor-stats/1.0)

Input rows: 96 | factors: 2 | minimum names per date: 5

## earnings_revision

| Horizon | Dates used | Mean IC | IC std | ICIR | t-stat | IC > 0 | Mean RankIC | RankIC std | RankICIR | RankIC > 0 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 4 | 0.9687 | 0.0104 | 93.4818 | 186.9636 | 1.0000 | 0.9571 | 0.0286 | 33.4999 | 1.0000 |
| 5 | 4 | 0.9303 | 0.1019 | 9.1309 | 18.2618 | 1.0000 | 0.9286 | 0.1082 | 8.5844 | 1.0000 |

Decay curve (base horizon: 1):

| Horizon | Mean IC | IC change vs base | IC ratio vs base | Mean RankIC | RankIC change vs base | RankIC ratio vs base |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.9687 | 0.0000 | 1.0000 | 0.9571 | 0.0000 | 1.0000 |
| 5 | 0.9303 | -0.0384 | 0.9603 | 0.9286 | -0.0286 | 0.9701 |

Coverage per date:

| Date | Horizon | Rows | Valid | Coverage | IC | RankIC |
|---|---:|---:|---:|---:|---:|---:|
| 2025-01-02 | 1 | 6 | 6 | 1.0000 | 0.9552 | 0.9429 |
| 2025-01-03 | 1 | 6 | 6 | 1.0000 | 0.9789 | 1.0000 |
| 2025-01-06 | 1 | 6 | 6 | 1.0000 | 0.9665 | 0.9429 |
| 2025-01-07 | 1 | 6 | 6 | 1.0000 | 0.9742 | 0.9429 |
| 2025-01-02 | 5 | 6 | 6 | 1.0000 | 0.9652 | 0.9429 |
| 2025-01-03 | 5 | 6 | 6 | 1.0000 | 0.7784 | 0.7714 |
| 2025-01-06 | 5 | 6 | 6 | 1.0000 | 0.9915 | 1.0000 |
| 2025-01-07 | 5 | 6 | 6 | 1.0000 | 0.9860 | 1.0000 |

Warnings:
- horizon 5: overlapping forward-return windows (decision dates as close as 1 day(s) apart); IC observations are serially correlated and t-stats are overstated

## price_momentum

| Horizon | Dates used | Mean IC | IC std | ICIR | t-stat | IC > 0 | Mean RankIC | RankIC std | RankICIR | RankIC > 0 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 4 | -0.1463 | 0.5490 | -0.2666 | -0.5331 | 0.5000 | -0.0571 | 0.6092 | -0.0938 | 0.7500 |
| 5 | 4 | -0.1113 | 0.5742 | -0.1939 | -0.3877 | 0.7500 | -0.1214 | 0.5702 | -0.2130 | 0.5000 |

Decay curve (base horizon: 1):

| Horizon | Mean IC | IC change vs base | IC ratio vs base | Mean RankIC | RankIC change vs base | RankIC ratio vs base |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | -0.1463 | 0.0000 | 1.0000 | -0.0571 | 0.0000 | 1.0000 |
| 5 | -0.1113 | 0.0350 | 0.7607 | -0.1214 | -0.0643 | 2.1250 |

Coverage per date:

| Date | Horizon | Rows | Valid | Coverage | IC | RankIC |
|---|---:|---:|---:|---:|---:|---:|
| 2025-01-02 | 1 | 6 | 6 | 1.0000 | -0.9552 | -0.9429 |
| 2025-01-03 | 1 | 6 | 6 | 1.0000 | 0.2447 | 0.3714 |
| 2025-01-06 | 1 | 6 | 6 | 1.0000 | 0.1321 | 0.3143 |
| 2025-01-07 | 1 | 6 | 6 | 1.0000 | -0.0070 | 0.0286 |
| 2025-01-02 | 5 | 6 | 6 | 1.0000 | -0.9652 | -0.9429 |
| 2025-01-03 | 5 | 6 | 6 | 1.0000 | 0.2544 | 0.3714 |
| 2025-01-06 | 5 | 6 | 6 | 1.0000 | 0.1928 | 0.0857 |
| 2025-01-07 | 5 | 6 | 5 | 0.8333 | 0.0727 | 0.0000 |

Warnings:
- 2025-01-07 [h=5]: 1 row(s) missing forward_return (excluded from IC)
- horizon 5: overlapping forward-return windows (decision dates as close as 1 day(s) apart); IC observations are serially correlated and t-stats are overstated

## All warnings

- earnings_revision: horizon 5: overlapping forward-return windows (decision dates as close as 1 day(s) apart); IC observations are serially correlated and t-stats are overstated
- price_momentum: 2025-01-07 [h=5]: 1 row(s) missing forward_return (excluded from IC)
- price_momentum: horizon 5: overlapping forward-return windows (decision dates as close as 1 day(s) apart); IC observations are serially correlated and t-stats are overstated
