#!/usr/bin/env python3
"""Lorn Factor Eval: static hygiene checks on a proposed backtest config.

Why this exists
---------------
Most backtest failures are decided before a single return is compounded: the
signal trades on the bar that produced it, costs are absent, the universe is
today's list applied to yesterday's period, delisted names were dropped, or
the rebalance cadence asks for bars the data never had. This script checks a
small JSON config against those rules and returns PASS or FAIL per rule with
a reason. It never collapses them into one opaque score.

Config (JSON object)
--------------------
::

    {
      "name": "synthetic_revision_top_half",
      "period":   {"start": "2025-01-02", "end": "2025-06-30"},
      "data":     {"start": "2024-01-02", "end": "2025-06-30", "frequency": "daily"},
      "lookback": {"bars": 20},
      "rebalance": {"frequency": "weekly", "every_bars": 5},
      "signal":   {"horizon_bars": 5, "execution_lag_bars": 1},
      "costs":    {"commission_bps": 5.0, "slippage_bps": 10.0, "borrow_bps": 0.0},
      "universe": {"point_in_time": true, "as_of": "2024-12-31", "definition": "..."},
      "delisting": {"retain_delisted": true, "handling": "..."}
    }

Frequencies are daily, weekly or monthly. Lookback history is checked with a
calendar-day proxy (1 day per daily bar, 7 per weekly bar, 30 per monthly bar),
which is deliberately lenient: if it fails, the data really is short.

Rules, in fixed output order
----------------------------
1. period_defined                  period.start < period.end, both valid dates
2. data_history_covers_lookback    data spans the period and precedes its start
                                   by enough calendar days for lookback.bars
3. rebalance_within_data_frequency rebalance is no finer than the data, and
                                   rebalance.every_bars is a positive integer
4. costs_declared                  commission and slippage present, finite, >= 0,
                                   borrow >= 0 if given, and total > 0 bps
5. no_same_bar_trade               signal.execution_lag_bars is an integer >= 1
6. universe_point_in_time          universe.point_in_time is true, as_of is a
                                   valid date on or before period.start, and
                                   universe.definition is non-empty
7. delisted_names_retained         delisting.retain_delisted is true

Exit codes: 0 all rules PASS, 1 at least one rule FAIL, 2 unreadable or
malformed input. Deterministic and offline: no network, no clock, no randomness.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date
from pathlib import Path

SCHEMA = "lorn.backtest-hygiene/1.0"
FREQUENCY_RANK = {"daily": 1, "weekly": 2, "monthly": 3}
BAR_CALENDAR_DAYS = {"daily": 1, "weekly": 7, "monthly": 30}
RULE_NAMES = [
    "period_defined",
    "data_history_covers_lookback",
    "rebalance_within_data_frequency",
    "costs_declared",
    "no_same_bar_trade",
    "universe_point_in_time",
    "delisted_names_retained",
]


def _is_number(value) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_date(value) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def _dict(parent, key: str) -> dict:
    value = parent.get(key) if isinstance(parent, dict) else None
    return value if isinstance(value, dict) else {}


def _period(config: dict) -> tuple[date | None, date | None]:
    period = _dict(config, "period")
    return _parse_date(period.get("start")), _parse_date(period.get("end"))


def check_period_defined(config: dict) -> tuple[bool, str]:
    period = _dict(config, "period")
    start, end = _period(config)
    issues = []
    if start is None:
        issues.append(f"period.start is missing or not a date ({period.get('start')!r})")
    if end is None:
        issues.append(f"period.end is missing or not a date ({period.get('end')!r})")
    if start is not None and end is not None and start >= end:
        issues.append(f"period.start {start} is not before period.end {end}")
    if issues:
        return False, "; ".join(issues)
    return True, f"period {start} to {end}"


def check_data_history_covers_lookback(config: dict) -> tuple[bool, str]:
    data = _dict(config, "data")
    lookback = _dict(config, "lookback")
    period_start, period_end = _period(config)
    data_start = _parse_date(data.get("start"))
    data_end = _parse_date(data.get("end"))
    bars = lookback.get("bars")
    frequency = str(data.get("frequency", "")).strip().lower()
    issues = []
    if period_start is None or period_end is None:
        issues.append("period dates are not both valid")
    if data_start is None:
        issues.append(f"data.start is missing or not a date ({data.get('start')!r})")
    if data_end is None:
        issues.append(f"data.end is missing or not a date ({data.get('end')!r})")
    if not _is_int(bars) or bars < 1:
        issues.append(f"lookback.bars must be a positive integer, got {bars!r}")
    if issues:
        return False, "; ".join(issues)

    if data_start > period_start:
        issues.append(f"data starts {data_start}, after period start {period_start}")
    if data_end < period_end:
        issues.append(f"data ends {data_end}, before period end {period_end}")
    per_bar = BAR_CALENDAR_DAYS.get(frequency, 1)
    required_days = bars * per_bar
    history_days = (period_start - data_start).days
    if history_days < required_days:
        issues.append(
            f"only {history_days} calendar day(s) of history before period start; "
            f"lookback.bars {bars} needs at least {required_days} at {frequency or 'unknown'} frequency"
        )
    if issues:
        return False, "; ".join(issues)
    return True, (
        f"data {data_start} to {data_end} covers the period with {history_days} calendar day(s) "
        f"before start for {bars} lookback bar(s)"
    )


def check_rebalance_within_data_frequency(config: dict) -> tuple[bool, str]:
    data_frequency = str(_dict(config, "data").get("frequency", "")).strip().lower()
    rebalance = _dict(config, "rebalance")
    rebalance_frequency = str(rebalance.get("frequency", "")).strip().lower()
    every_bars = rebalance.get("every_bars")
    issues = []
    if data_frequency not in FREQUENCY_RANK:
        issues.append(f"data.frequency must be daily, weekly or monthly, got {data_frequency!r}")
    if rebalance_frequency not in FREQUENCY_RANK:
        issues.append(f"rebalance.frequency must be daily, weekly or monthly, got {rebalance_frequency!r}")
    if not _is_int(every_bars) or every_bars < 1:
        issues.append(f"rebalance.every_bars must be a positive integer, got {every_bars!r}")
    if not issues and FREQUENCY_RANK[rebalance_frequency] < FREQUENCY_RANK[data_frequency]:
        issues.append(f"rebalance frequency {rebalance_frequency} is finer than data frequency {data_frequency}")
    if issues:
        return False, "; ".join(issues)
    return True, f"{rebalance_frequency} rebalance every {every_bars} bar(s) on {data_frequency} data"


def check_costs_declared(config: dict) -> tuple[bool, str]:
    costs = _dict(config, "costs")
    issues = []
    values: dict[str, float] = {}
    for field in ("commission_bps", "slippage_bps"):
        value = costs.get(field)
        if field not in costs:
            issues.append(f"costs.{field} is missing")
        elif not _is_number(value):
            issues.append(f"costs.{field} must be a finite number, got {value!r}")
        elif float(value) < 0:
            issues.append(f"costs.{field} must not be negative, got {value!r}")
        else:
            values[field] = float(value)
    borrow = costs.get("borrow_bps", 0.0)
    if not _is_number(borrow):
        issues.append(f"costs.borrow_bps must be a finite number when present, got {borrow!r}")
    elif float(borrow) < 0:
        issues.append(f"costs.borrow_bps must not be negative, got {borrow!r}")
    else:
        values["borrow_bps"] = float(borrow)
    if issues:
        return False, "; ".join(issues)
    total = values["commission_bps"] + values["slippage_bps"] + values["borrow_bps"]
    if total <= 0:
        return False, (
            f"total cost is {total:g} bps (commission {values['commission_bps']:g}, "
            f"slippage {values['slippage_bps']:g}, borrow {values['borrow_bps']:g}); "
            "a zero-cost backtest is not a cost assumption"
        )
    return True, (
        f"commission {values['commission_bps']:g} bps + slippage {values['slippage_bps']:g} bps "
        f"+ borrow {values['borrow_bps']:g} bps = {total:g} bps"
    )


def check_no_same_bar_trade(config: dict) -> tuple[bool, str]:
    signal = _dict(config, "signal")
    lag = signal.get("execution_lag_bars")
    if not _is_int(lag):
        return False, f"signal.execution_lag_bars must be an integer number of bars, got {lag!r}"
    if lag < 1:
        return False, f"signal.execution_lag_bars is {lag}: the signal trades on the bar that produced it"
    return True, f"execution lag {lag} bar(s) after the signal"


def check_universe_point_in_time(config: dict) -> tuple[bool, str]:
    universe = _dict(config, "universe")
    period_start, _ = _period(config)
    issues = []
    if universe.get("point_in_time") is not True:
        issues.append(f"universe.point_in_time must be true, got {universe.get('point_in_time')!r}")
    as_of = _parse_date(universe.get("as_of"))
    if as_of is None:
        issues.append(f"universe.as_of is missing or not a date ({universe.get('as_of')!r})")
    definition = universe.get("definition")
    if not isinstance(definition, str) or not definition.strip():
        issues.append("universe.definition is missing or empty")
    if period_start is None:
        issues.append("period.start is not a valid date")
    elif as_of is not None and as_of > period_start:
        issues.append(f"universe.as_of {as_of} is after period start {period_start}")
    if issues:
        return False, "; ".join(issues)
    return True, f"universe defined as of {as_of}, on or before period start {period_start}"


def check_delisted_names_retained(config: dict) -> tuple[bool, str]:
    delisting = _dict(config, "delisting")
    if delisting.get("retain_delisted") is not True:
        return False, (
            f"delisting.retain_delisted must be true, got {delisting.get('retain_delisted')!r}; "
            "dropping delisted names flatters returns"
        )
    return True, "delisting.retain_delisted is true"


CHECKS = {
    "period_defined": check_period_defined,
    "data_history_covers_lookback": check_data_history_covers_lookback,
    "rebalance_within_data_frequency": check_rebalance_within_data_frequency,
    "costs_declared": check_costs_declared,
    "no_same_bar_trade": check_no_same_bar_trade,
    "universe_point_in_time": check_universe_point_in_time,
    "delisted_names_retained": check_delisted_names_retained,
}


def check_config(config: dict) -> dict:
    """Run every rule in fixed order; returns PASS/FAIL per rule and overall."""
    rules = []
    for name in RULE_NAMES:
        passed, detail = CHECKS[name](config)
        rules.append({"rule": name, "status": "PASS" if passed else "FAIL", "detail": detail})
    passed_count = sum(1 for r in rules if r["status"] == "PASS")
    failed_count = len(rules) - passed_count
    raw_name = config.get("name")
    name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else "(unnamed)"
    return {
        "schema": SCHEMA,
        "name": name,
        "status": "PASS" if failed_count == 0 else "FAIL",
        "passed": passed_count,
        "failed": failed_count,
        "rules": rules,
    }


def to_markdown(result: dict) -> str:
    lines = [
        f"# Backtest hygiene: {result['name']} ({result['schema']})",
        "",
        f"Overall: **{result['status']}** ({result['passed']} PASS, {result['failed']} FAIL)",
        "",
        "| Rule | Status | Detail |",
        "|---|---|---|",
    ]
    for rule in result["rules"]:
        detail = str(rule["detail"]).replace("|", "\\|")
        lines.append(f"| `{rule['rule']}` | {rule['status']} | {detail} |")
    return "\n".join(lines) + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Static PASS/FAIL hygiene checks on a backtest config.")
    parser.add_argument("config", help="JSON file with the proposed backtest config")
    parser.add_argument("--json", action="store_true", help="print JSON to stdout when no output path is given")
    parser.add_argument("--out-json", help="write the JSON result to this path")
    parser.add_argument("--out-md", help="write the Markdown report to this path")
    args = parser.parse_args(argv)
    try:
        config = json.loads(Path(args.config).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: config is not valid JSON: {exc}", file=sys.stderr)
        return 2
    if not isinstance(config, dict):
        print("error: config must be a JSON object", file=sys.stderr)
        return 2

    result = check_config(config)
    json_text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    md_text = to_markdown(result)
    wrote = False
    try:
        if args.out_json:
            _write(Path(args.out_json), json_text)
            print(f"wrote {args.out_json}")
            wrote = True
        if args.out_md:
            _write(Path(args.out_md), md_text)
            print(f"wrote {args.out_md}")
            wrote = True
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not wrote:
        print(json_text.rstrip("\n") if args.json else md_text.rstrip("\n"))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
