#!/usr/bin/env python3
"""Lorn Equity Research: peer screening from a tidy metric table.

Why this exists
---------------
A peer screen is only honest if every name is compared on the same currency,
the same period and the same metric definition. This script takes one tidy row
per (ticker, metric) and turns it into a ranked table with an explicit tier and
reason for every peer, instead of silently mixing vintages.

Input (CSV file or pasted text)::

    ticker,exchange,currency,period_end,metric,value,source
    AMRT,JK,IDR,2025-12-31,ev_ebitda,5.51,AMRT FIXED model
    ...

``value`` is already in the peer's own currency and in one unit per metric
(for example EV/EBITDA as a multiple, ROE in percent). The script never
rescales or imputes a value.

Rules
-----
- Mixed currencies are refused unless a dated FX table is supplied (``--fx``),
  and then every rate must be dated within ``--period-tolerance`` days of the
  data as-of date (the latest period_end in the input).
- Period ends may differ by at most ``--period-tolerance`` days (default 45).
  Rows outside that window are marked ``insufficient-data`` (stale period), the
  rest still screen, and the header says which period was used.
- A missing metric is never filled from a peer average: the peer is
  ``insufficient-data``.
- Ordering is deterministic: peers by tier, then composite rank, then ticker.

Tiers (for a screen with ``--metrics`` in the given order; lower is better for
every metric by default, use ``--higher-is-better`` to flip one)::

    pass              has every metric and ranks in the best --pass-pct
    near-miss         has every metric and ranks in the next --near-pct
    fail              has every metric but ranks lower
    insufficient-data missing a metric, a stale period, or no FX rate

Exit codes: 0 = a screen was produced, 3 = input refused (mixed currency with
no FX table, malformed rows), 2 = bad arguments / unreadable input.

Deterministic and offline: no network, no clock, no randomness.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from datetime import date
from pathlib import Path

SCHEMA = "lorn.peer-screen/1.0"

INPUT_COLUMNS = ["ticker", "exchange", "currency", "period_end", "metric", "value", "source"]
FX_COLUMNS = ["currency", "date", "idr_per_unit"]

TIER_ORDER = {"pass": 0, "near-miss": 1, "fail": 2, "insufficient-data": 3}

DEFAULT_METRICS = ["ev_ebitda", "pe", "roe"]


class InputRefused(Exception):
    """The input cannot be screened honestly (exit code 3)."""


def parse_date(text: str) -> date | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def parse_value(text: str) -> float | None:
    text = (text or "").strip().replace(",", "")
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if value != value or value in (float("inf"), float("-inf")):  # NaN / inf
        return None
    return value


def read_rows(text: str, required: list[str]) -> list[dict[str, str]]:
    """Read CSV text (file or clip) into stripped dict rows."""
    reader = csv.DictReader(io.StringIO(text.strip() + "\n"))
    if reader.fieldnames is None:
        raise InputRefused("input has no header row")
    fields = [f.strip().lower() for f in reader.fieldnames]
    missing = [c for c in required if c not in fields]
    if missing:
        raise InputRefused(f"input is missing column(s): {', '.join(missing)}")
    rows = []
    for raw in reader:
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        if not any(row.values()):
            continue
        rows.append(row)
    return rows


def load_fx(rows: list[dict[str, str]], as_of: date, tolerance_days: int, base: str) -> dict[str, float]:
    """Return currency -> units of base per 1 unit, from a dated FX table."""
    rates: dict[str, float] = {base: 1.0}
    problems = []
    for row in rows:
        cur = row.get("currency", "").upper()
        when = parse_date(row.get("date", ""))
        rate = parse_value(row.get("idr_per_unit", ""))
        if not cur or when is None or rate is None or rate <= 0:
            problems.append(f"bad FX row: {row}")
        elif abs((as_of - when).days) > tolerance_days:
            problems.append(f"FX rate for {cur} is dated {when}, more than {tolerance_days} days from {as_of}")
        else:
            rates[cur] = rate
    if problems:
        raise InputRefused("; ".join(problems))
    return rates


def screen(
    rows: list[dict[str, str]],
    metrics: list[str] | None = None,
    base_currency: str = "IDR",
    fx_rows: list[dict[str, str]] | None = None,
    period_tolerance_days: int = 45,
    pass_pct: float = 33.0,
    near_pct: float = 33.0,
    higher_is_better: list[str] | None = None,
) -> dict:
    """Screen peer rows and return a JSON-ready result (see the module docstring)."""
    metrics = list(metrics or DEFAULT_METRICS)
    higher = set(higher_is_better or [])
    if pass_pct + near_pct > 100:
        raise InputRefused("--pass-pct + --near-pct must not exceed 100")

    peers: dict[str, dict] = {}
    all_periods: list[date] = []
    for row in rows:
        ticker = row.get("ticker", "").upper()
        if not ticker:
            raise InputRefused(f"row without a ticker: {row}")
        peer = peers.setdefault(ticker, {
            "ticker": ticker,
            "exchange": row.get("exchange", ""),
            "currency": row.get("currency", "").upper(),
            "period_end": row.get("period_end", ""),
            "values": {},
            "sources": {},
        })
        if peer["currency"] and row.get("currency", "").upper() not in ("", peer["currency"]):
            raise InputRefused(f"{ticker} has two currencies: {peer['currency']} and {row['currency']}")
        metric = row.get("metric", "").lower()
        value = parse_value(row.get("value", ""))
        if metric in peer["values"]:
            raise InputRefused(f"duplicate metric {metric} for {ticker}")
        peer["values"][metric] = value
        peer["sources"][metric] = row.get("source", "")
        when = parse_date(peer["period_end"])
        if when:
            all_periods.append(when)

    if not all_periods:
        raise InputRefused("no valid period_end in the input")
    as_of = max(all_periods)

    currencies = sorted({p["currency"] for p in peers.values() if p["currency"]})
    fx_used = False
    rates = {base_currency: 1.0}
    if len(currencies) > 1:
        if not fx_rows:
            raise InputRefused(
                f"mixed currencies ({', '.join(currencies)}) without a dated FX table; "
                "supply one with --fx (columns: currency,date,idr_per_unit) or screen one currency at a time"
            )
        rates = load_fx(fx_rows, as_of, period_tolerance_days, base_currency)
        missing = [c for c in currencies if c not in rates]
        if missing:
            raise InputRefused(f"FX table has no rate for: {', '.join(missing)}")
        fx_used = True

    for peer in peers.values():
        reasons = []
        when = parse_date(peer["period_end"])
        if when is None:
            reasons.append("unreadable period_end")
        elif abs((as_of - when).days) > period_tolerance_days:
            reasons.append(f"period end {when} is {(as_of - when).days} days from {as_of} (tolerance {period_tolerance_days})")
        missing = [m for m in metrics if peer["values"].get(m) is None]
        if missing:
            reasons.append(f"missing metric(s): {', '.join(missing)}")
        peer["reasons"] = reasons
        peer["eligible"] = not reasons
        peer["converted"] = {
            m: (peer["values"][m] * rates.get(peer["currency"], 1.0)) if peer["values"].get(m) is not None else None
            for m in metrics
        }

    eligible = [p for p in peers.values() if p["eligible"]]
    ranks: dict[str, dict[str, int]] = {m: {} for m in metrics}
    composite: dict[str, float] = {}
    for metric in metrics:
        ordered = sorted(eligible, key=lambda p: (p["converted"][metric], p["ticker"]),
                         reverse=metric in higher)
        for i, peer in enumerate(ordered, 1):
            ranks[metric][peer["ticker"]] = i
    n = len(eligible)
    for peer in eligible:
        total = sum(ranks[m][peer["ticker"]] for m in metrics)
        if n > 1:
            # 0 = best possible rank in every metric, 100 = worst
            composite[peer["ticker"]] = round((total - len(metrics)) / (len(metrics) * (n - 1)) * 100, 1)
        else:
            composite[peer["ticker"]] = 0.0

    out_rows = []
    for peer in peers.values():
        tier, reason = "insufficient-data", ""
        if peer["eligible"]:
            pct = composite[peer["ticker"]]
            if pct <= pass_pct:
                tier, reason = "pass", f"composite {pct:.1f} (top {pass_pct:g}%)"
            elif pct <= pass_pct + near_pct:
                tier, reason = "near-miss", f"composite {pct:.1f} (next {near_pct:g}%)"
            else:
                tier, reason = "fail", f"composite {pct:.1f} (bottom of the set)"
        else:
            reason = "; ".join(peer["reasons"])
        out_rows.append({
            "ticker": peer["ticker"],
            "exchange": peer["exchange"],
            "currency": peer["currency"],
            "period_end": peer["period_end"],
            "tier": tier,
            "reason": reason,
            "composite_pct": composite.get(peer["ticker"]),
            "ranks": {m: ranks[m].get(peer["ticker"]) for m in metrics},
            "values": {m: peer["values"].get(m) for m in metrics},
        })

    out_rows.sort(key=lambda r: (TIER_ORDER[r["tier"]], r["composite_pct"] if r["composite_pct"] is not None else 999, r["ticker"]))
    for i, row in enumerate(out_rows, 1):
        row["rank"] = i

    return {
        "schema": SCHEMA,
        "as_of": as_of.isoformat(),
        "base_currency": base_currency,
        "fx_used": fx_used,
        "fx_rates": rates if fx_used else {},
        "metrics": metrics,
        "higher_is_better": sorted(higher),
        "period_tolerance_days": period_tolerance_days,
        "pass_pct": pass_pct,
        "near_pct": near_pct,
        "counts": {t: sum(1 for r in out_rows if r["tier"] == t) for t in TIER_ORDER},
        "rows": out_rows,
    }


def fmt(value) -> str:
    if value is None:
        return "-"
    if isinstance(value, int):
        return f"{value:,}"
    return f"{value:,.2f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)


def to_markdown(result: dict) -> str:
    metrics = result["metrics"]
    lines = [
        f"# Peer screen ({result['as_of']})",
        "",
        f"Data as of **{result['as_of']}**, currency **{result['base_currency']}**"
        + (" (converted with a dated FX table)" if result["fx_used"] else "")
        + f", period tolerance {result['period_tolerance_days']} days.",
        "",
        "| Rank | Ticker | Exchange | Tier | Composite % | Reason | " + " | ".join(metrics) + " |",
        "|---:|---|---|---|---:|---|" + "---:|" * len(metrics),
    ]
    for row in result["rows"]:
        lines.append(
            f"| {row['rank']} | {row['ticker']} | {row['exchange']} | {row['tier']} | {fmt(row['composite_pct'])} "
            f"| {row['reason']} | " + " | ".join(fmt(row["values"][m]) for m in metrics) + " |"
        )
    counts = ", ".join(f"{t} {n}" for t, n in result["counts"].items())
    lines += ["", f"Counts: {counts}.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rank peers from a tidy metric table.")
    parser.add_argument("input", help="CSV file with peer rows, or - to read the clip from stdin")
    parser.add_argument("--fx", help="CSV file with dated FX rates (currency,date,idr_per_unit)")
    parser.add_argument("--base-currency", default="IDR")
    parser.add_argument("--metrics", default=",".join(DEFAULT_METRICS), help="comma-separated metric names to rank on")
    parser.add_argument("--higher-is-better", default="", help="comma-separated metrics where higher is better")
    parser.add_argument("--period-tolerance", type=int, default=45, help="max days between period ends (default 45)")
    parser.add_argument("--pass-pct", type=float, default=33.0)
    parser.add_argument("--near-pct", type=float, default=33.0)
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--md", action="store_true", help="print the result as a Markdown table (default)")
    args = parser.parse_args(argv)

    try:
        text = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8-sig")
        rows = read_rows(text, INPUT_COLUMNS)
        fx_rows = read_rows(Path(args.fx).read_text(encoding="utf-8-sig"), FX_COLUMNS) if args.fx else None
        result = screen(
            rows,
            metrics=[m.strip() for m in args.metrics.split(",") if m.strip()],
            base_currency=args.base_currency,
            fx_rows=fx_rows,
            period_tolerance_days=args.period_tolerance,
            pass_pct=args.pass_pct,
            near_pct=args.near_pct,
            higher_is_better=[m.strip() for m in args.higher_is_better.split(",") if m.strip()],
        )
    except InputRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 3
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(result, indent=2) if args.json else to_markdown(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
