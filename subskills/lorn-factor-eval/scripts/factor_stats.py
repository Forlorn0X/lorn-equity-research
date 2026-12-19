#!/usr/bin/env python3
"""Lorn Factor Eval: cross-sectional factor statistics from a tidy panel.

Why this exists
---------------
A factor only earns a place in a rating or a screen if its cross-sectional
signal is measured on aligned dates and aligned forward labels. This script
takes one tidy panel and reports IC, RankIC, ICIR, mean IC per horizon, the
decay curve across horizons, coverage per date and a sorted list of warnings.

Input (CSV file; UTF-8, optional BOM)
-------------------------------------
Required columns::

    date,ticker,factor,forward_return

``date`` is an ISO decision date (YYYY-MM-DD), ``ticker`` is the security id,
``factor`` is the numeric factor exposure on that date and ``forward_return``
is the return earned after that date over ``horizon`` days. Blank, NA or NaN
return/factor cells are treated as missing, never imputed.

Optional columns::

    factor_name    label for multi-factor panels (default: "factor" or --factor-name)
    horizon        forward-return horizon in days, positive integer (default: 1)
    window_days    days actually covered by the forward return (default: horizon);
                   a row with window_days < horizon is excluded from IC
    (other columns, e.g. source, are ignored)

A duplicate (factor_name, date, ticker, horizon) row is refused: an ambiguous
panel cannot be scored honestly.

Method
------
For each factor, horizon and date, over the names with a usable factor value
and a usable, long-enough forward return (at least ``--min-names``, default 5):

- IC      Pearson correlation of factor and forward_return across names
- RankIC  Spearman rank correlation (average ranks for ties)
- ICIR    mean(IC) / sample std(IC, ddof=1); raw, not annualised
- t-stat  ICIR * sqrt(number of dates with a defined IC), reported as a
          descriptive ratio only (overlapping labels inflate it; see warnings)
- decay   per horizon: mean IC and RankIC minus / divided by the shortest
          horizon that has a defined mean IC

Warnings are sorted strings. Examples: constant factor on a date, too few
valid names, missing values, a return window shorter than the horizon,
overlapping forward-return windows, a ticker gap between its first and last
appearance, and a ticker count that falls monotonically (survivorship
suspect). Warnings never rewrite or fill data.

Exit codes: 0 ok, 3 input refused, 2 bad arguments / unreadable input.
Deterministic and offline: no network, no clock, no randomness.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import sys
from datetime import date
from pathlib import Path

import numpy as np

SCHEMA = "lorn.factor-stats/1.0"
REQUIRED_COLUMNS = ["date", "ticker", "factor", "forward_return"]
_MISSING = {"", "na", "n/a", "nan", "none", "null"}


class InputRefused(Exception):
    """The panel cannot be scored honestly (exit code 3)."""


def parse_date(text: str, where: str) -> date:
    raw = (text or "").strip()
    try:
        return date.fromisoformat(raw[:10])
    except ValueError as exc:
        raise InputRefused(f"{where}: unreadable date {text!r} (expected YYYY-MM-DD)") from exc


def parse_float(text: str, field: str, where: str) -> float | None:
    raw = (text or "").strip().replace(",", "")
    if raw.lower() in _MISSING:
        return None
    try:
        value = float(raw)
    except ValueError as exc:
        raise InputRefused(f"{where}: {field} is not numeric: {text!r}") from exc
    if not math.isfinite(value):
        raise InputRefused(f"{where}: {field} must be finite, got {text!r}")
    return value


def parse_int(text: str, field: str, where: str) -> int | None:
    raw = (text or "").strip()
    if raw.lower() in _MISSING:
        return None
    try:
        value = int(raw)
    except ValueError as exc:
        raise InputRefused(f"{where}: {field} is not an integer: {text!r}") from exc
    return value


def read_rows(text: str, default_factor_name: str = "factor") -> list[dict]:
    """Read and validate the tidy panel; returns normalised row dicts."""
    if not text.strip():
        raise InputRefused("input has no header row")
    reader = csv.DictReader(io.StringIO(text.strip() + "\n"))
    if reader.fieldnames is None:
        raise InputRefused("input has no header row")
    fields = [f.strip().lower() for f in reader.fieldnames]
    if not any(fields):
        raise InputRefused("input has no header row")
    missing = [c for c in REQUIRED_COLUMNS if c not in fields]
    if missing:
        raise InputRefused(f"input is missing column(s): {', '.join(missing)}")
    has_name = "factor_name" in fields
    has_horizon = "horizon" in fields
    has_window = "window_days" in fields

    rows: list[dict] = []
    seen: dict[tuple, int] = {}
    for line_no, raw in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        if not any(row.values()):
            continue
        where = f"line {line_no}"
        day = parse_date(row.get("date", ""), where)
        ticker = row.get("ticker", "").upper()
        if not ticker:
            raise InputRefused(f"{where}: row without a ticker")
        if has_name:
            name = row.get("factor_name", "")
            if not name:
                raise InputRefused(f"{where}: blank factor_name")
        else:
            name = default_factor_name
        exposure = parse_float(row.get("factor", ""), "factor", where)
        forward = parse_float(row.get("forward_return", ""), "forward_return", where)
        horizon = parse_int(row.get("horizon", ""), "horizon", where) if has_horizon else None
        horizon = 1 if horizon is None else horizon
        if horizon <= 0:
            raise InputRefused(f"{where}: horizon must be a positive integer, got {horizon}")
        window = parse_int(row.get("window_days", ""), "window_days", where) if has_window else None
        if window is not None and window <= 0:
            raise InputRefused(f"{where}: window_days must be a positive integer, got {window}")
        key = (name, day, ticker, horizon)
        if key in seen:
            raise InputRefused(
                f"duplicate row for factor_name={name!r}, date={day.isoformat()}, "
                f"ticker={ticker}, horizon={horizon} (lines {seen[key]} and {line_no})"
            )
        seen[key] = line_no
        rows.append({
            "factor_name": name, "date": day, "ticker": ticker, "factor": exposure,
            "forward_return": forward, "horizon": horizon, "window_days": window,
        })
    if not rows:
        raise InputRefused("input has no data rows")
    return rows


def rankdata(values: np.ndarray) -> np.ndarray:
    """Average ranks (1-based) with deterministic tie handling."""
    n = len(values)
    order = np.argsort(values, kind="mergesort")
    ranks = np.empty(n, dtype=float)
    i = 0
    while i < n:
        j = i + 1
        while j < n and values[order[j]] == values[order[i]]:
            j += 1
        average = (i + 1 + j) / 2.0  # mean of ranks i+1 .. j
        ranks[order[i:j]] = average
        i = j
    return ranks


def pearson(x: np.ndarray, y: np.ndarray) -> float | None:
    dx = x - x.mean()
    dy = y - y.mean()
    denom = math.sqrt(float(np.dot(dx, dx)) * float(np.dot(dy, dy)))
    if denom == 0.0:
        return None
    value = float(np.dot(dx, dy)) / denom
    return max(-1.0, min(1.0, value))


def _round(value: float | None, digits: int = 6) -> float | None:
    return None if value is None else round(float(value), digits)


def summarise_series(values: list[float]) -> dict:
    n = len(values)
    if n == 0:
        return {"mean": None, "std": None, "icir": None, "t_stat": None, "positive_share": None, "n_dates": 0}
    arr = np.asarray(values, dtype=float)
    mean = float(arr.mean())
    std = float(arr.std(ddof=1)) if n > 1 else None
    ratio = mean / std if std is not None and abs(std) > 1e-12 else None
    t_stat = ratio * math.sqrt(n) if ratio is not None else None
    return {
        "mean": _round(mean),
        "std": _round(std),
        "icir": _round(ratio),
        "t_stat": _round(t_stat),
        "positive_share": _round(float((arr > 0).mean())),
        "n_dates": n,
    }


def factor_stats(rows: list[dict], factor_name: str, min_names: int = 5, horizons: list[int] | None = None) -> dict:
    """Compute stats for one factor from normalised rows."""
    selected = [r for r in rows if r["factor_name"] == factor_name]
    if horizons:
        selected = [r for r in selected if r["horizon"] in set(horizons)]
    available = sorted({r["horizon"] for r in selected})
    dates = sorted({r["date"] for r in selected})
    tickers = sorted({r["ticker"] for r in selected})
    warnings: list[str] = []

    # Panel-shape warnings (independent of horizon).
    counts_by_date = {d: len({r["ticker"] for r in selected if r["date"] == d}) for d in dates}
    if len(dates) >= 2:
        series = [counts_by_date[d] for d in dates]
        nonincreasing = all(series[i] >= series[i + 1] for i in range(len(series) - 1))
        if series[0] > series[-1] and nonincreasing:
            warnings.append(
                f"possible survivorship bias: distinct ticker count falls monotonically from "
                f"{series[0]} on {dates[0].isoformat()} to {series[-1]} on {dates[-1].isoformat()}; "
                "confirm delisted names are retained"
            )
    present = {d: {r["ticker"] for r in selected if r["date"] == d} for d in dates}
    for ticker in tickers:
        held = [i for i, d in enumerate(dates) if ticker in present[d]]
        if len(held) >= 2 and held[-1] - held[0] + 1 > len(held):
            gaps = held[-1] - held[0] + 1 - len(held)
            warnings.append(
                f"ticker {ticker} has no row on {gaps} date(s) between "
                f"{dates[held[0]].isoformat()} and {dates[held[-1]].isoformat()}"
            )

    horizon_results: dict[str, dict] = {}
    ic_means: dict[int, float | None] = {}
    rank_ic_means: dict[int, float | None] = {}
    for horizon in available:
        ic_values: list[float] = []
        rank_ic_values: list[float] = []
        ic_series: list[dict] = []
        coverage: list[dict] = []
        for day in dates:
            cell = [r for r in selected if r["date"] == day and r["horizon"] == horizon]
            missing_factor = sum(1 for r in cell if r["factor"] is None)
            missing_return = sum(1 for r in cell if r["factor"] is not None and r["forward_return"] is None)
            short_window = sum(
                1 for r in cell
                if r["factor"] is not None and r["forward_return"] is not None
                and r["window_days"] is not None and r["window_days"] < horizon
            )
            valid = [
                r for r in cell
                if r["factor"] is not None and r["forward_return"] is not None
                and (r["window_days"] is None or r["window_days"] >= horizon)
            ]
            tag = f"{day.isoformat()} [h={horizon}]"
            if missing_factor:
                warnings.append(f"{tag}: {missing_factor} row(s) missing factor value (excluded from IC)")
            if missing_return:
                warnings.append(f"{tag}: {missing_return} row(s) missing forward_return (excluded from IC)")
            if short_window:
                warnings.append(
                    f"{tag}: {short_window} row(s) have window_days shorter than horizon {horizon}; excluded from IC"
                )
            coverage.append({
                "date": day.isoformat(), "horizon": horizon, "rows": len(cell),
                "valid": len(valid), "coverage": _round(len(valid) / len(cell)) if cell else None,
            })

            ic = rank_ic = None
            if len(valid) < min_names:
                warnings.append(
                    f"{tag}: only {len(valid)} valid name(s), fewer than minimum {min_names}; IC not computed"
                )
            else:
                x = np.asarray([r["factor"] for r in valid], dtype=float)
                y = np.asarray([r["forward_return"] for r in valid], dtype=float)
                if np.all(x == x[0]):
                    warnings.append(
                        f"{tag}: factor is constant across {len(valid)} valid names; IC and RankIC undefined (date excluded)"
                    )
                elif np.all(y == y[0]):
                    warnings.append(
                        f"{tag}: forward_return is constant across {len(valid)} valid names; IC and RankIC undefined (date excluded)"
                    )
                else:
                    ic = pearson(x, y)
                    rank_ic = pearson(rankdata(x), rankdata(y))
                    if ic is not None and rank_ic is not None:
                        # Summaries are computed from the 6-decimal IC values that
                        # are reported, so a reader can reproduce every statistic.
                        ic_rounded = _round(ic)
                        rank_rounded = _round(rank_ic)
                        ic_values.append(ic_rounded)
                        rank_ic_values.append(rank_rounded)
                        ic = ic_rounded
                        rank_ic = rank_rounded
                        ic_series.append({
                            "date": day.isoformat(), "horizon": horizon,
                            "ic": ic, "rank_ic": rank_ic, "n": len(valid),
                        })
            coverage[-1]["ic"] = _round(ic)
            coverage[-1]["rank_ic"] = _round(rank_ic)

        if horizon > 1 and len(dates) >= 2:
            gaps = [(dates[i + 1] - dates[i]).days for i in range(len(dates) - 1)]
            smallest = min(gaps)
            if smallest < horizon:
                warnings.append(
                    f"horizon {horizon}: overlapping forward-return windows (decision dates as close as "
                    f"{smallest} day(s) apart); IC observations are serially correlated and t-stats are overstated"
                )

        ic_summary = summarise_series(ic_values)
        rank_summary = summarise_series(rank_ic_values)
        horizon_results[str(horizon)] = {
            "ic": ic_summary,
            "rank_ic": rank_summary,
            "coverage_by_date": coverage,
            "ic_series": ic_series,
        }
        ic_means[horizon] = ic_summary["mean"]
        rank_ic_means[horizon] = rank_summary["mean"]

    ordered_horizons = sorted(available)
    base_horizon = next((h for h in ordered_horizons if ic_means.get(h) is not None), None)
    base_ic = ic_means.get(base_horizon) if base_horizon is not None else None
    base_rank = rank_ic_means.get(base_horizon) if base_horizon is not None else None
    decay: list[dict] = []
    for horizon in ordered_horizons:
        mean_ic = ic_means.get(horizon)
        mean_rank = rank_ic_means.get(horizon)
        ic_change = mean_ic - base_ic if mean_ic is not None and base_ic is not None else None
        rank_change = mean_rank - base_rank if mean_rank is not None and base_rank is not None else None
        decay.append({
            "horizon": horizon,
            "mean_ic": mean_ic,
            "mean_rank_ic": mean_rank,
            "ic_change_vs_base": _round(ic_change),
            "ic_ratio_vs_base": _round(mean_ic / base_ic) if mean_ic is not None and base_ic not in (None, 0.0) else None,
            "rank_ic_change_vs_base": _round(rank_change),
            "rank_ic_ratio_vs_base": _round(mean_rank / base_rank) if mean_rank is not None and base_rank not in (None, 0.0) else None,
        })

    return {
        "factor_name": factor_name,
        "rows": len(selected),
        "horizons": [str(h) for h in ordered_horizons],
        "mean_ic_by_horizon": {str(h): ic_means.get(h) for h in ordered_horizons},
        "mean_rank_ic_by_horizon": {str(h): rank_ic_means.get(h) for h in ordered_horizons},
        "decay_base_horizon": base_horizon,
        "decay": decay,
        "stats_by_horizon": horizon_results,
        "warnings": sorted(warnings),
    }


def compute(rows: list[dict], min_names: int = 5, horizons: list[int] | None = None) -> dict:
    if min_names < 2:
        raise InputRefused("--min-names must be at least 2")
    allowed = set(horizons) if horizons else None
    names = sorted({r["factor_name"] for r in rows if allowed is None or r["horizon"] in allowed})
    factors = [factor_stats(rows, name, min_names=min_names, horizons=horizons) for name in names]
    warnings = [f"{f['factor_name']}: {w}" for f in factors for w in f["warnings"]]
    return {
        "schema": SCHEMA,
        "input_rows": len(rows),
        "min_names": min_names,
        "horizons_filter": sorted(horizons) if horizons else None,
        "factors": factors,
        "warnings": warnings,
    }


def _fmt(value: float | None, digits: int = 4) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def to_markdown(result: dict) -> str:
    lines = [
        f"# Factor statistics ({result['schema']})",
        "",
        f"Input rows: {result['input_rows']} | factors: {len(result['factors'])} | minimum names per date: {result['min_names']}",
        "",
    ]
    for factor in result["factors"]:
        lines += [f"## {factor['factor_name']}", ""]
        lines += [
            "| Horizon | Dates used | Mean IC | IC std | ICIR | t-stat | IC > 0 | Mean RankIC | RankIC std | RankICIR | RankIC > 0 |",
            "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for h in factor["horizons"]:
            entry = factor["stats_by_horizon"][h]
            ic, rank = entry["ic"], entry["rank_ic"]
            lines.append(
                f"| {h} | {ic['n_dates']} | {_fmt(ic['mean'])} | {_fmt(ic['std'])} | {_fmt(ic['icir'])} "
                f"| {_fmt(ic['t_stat'])} | {_fmt(ic['positive_share'])} | {_fmt(rank['mean'])} "
                f"| {_fmt(rank['std'])} | {_fmt(rank['icir'])} | {_fmt(rank['positive_share'])} |"
            )
        lines += ["", f"Decay curve (base horizon: {factor['decay_base_horizon']}):", ""]
        lines += [
            "| Horizon | Mean IC | IC change vs base | IC ratio vs base | Mean RankIC | RankIC change vs base | RankIC ratio vs base |",
            "|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for row in factor["decay"]:
            lines.append(
                f"| {row['horizon']} | {_fmt(row['mean_ic'])} | {_fmt(row['ic_change_vs_base'])} "
                f"| {_fmt(row['ic_ratio_vs_base'])} | {_fmt(row['mean_rank_ic'])} "
                f"| {_fmt(row['rank_ic_change_vs_base'])} | {_fmt(row['rank_ic_ratio_vs_base'])} |"
            )
        lines += ["", "Coverage per date:", ""]
        lines += ["| Date | Horizon | Rows | Valid | Coverage | IC | RankIC |", "|---|---:|---:|---:|---:|---:|---:|"]
        for h in factor["horizons"]:
            for c in factor["stats_by_horizon"][h]["coverage_by_date"]:
                lines.append(
                    f"| {c['date']} | {c['horizon']} | {c['rows']} | {c['valid']} | {_fmt(c['coverage'])} "
                    f"| {_fmt(c['ic'])} | {_fmt(c['rank_ic'])} |"
                )
        lines += ["", "Warnings:"]
        lines += [f"- {w}" for w in factor["warnings"]] if factor["warnings"] else ["- none"]
        lines.append("")
    if len(result["factors"]) != 1:
        lines += ["## All warnings", ""]
        lines += [f"- {w}" for w in result["warnings"]] if result["warnings"] else ["- none"]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Cross-sectional factor statistics from a tidy panel.")
    parser.add_argument("panel", help="CSV file with the tidy panel")
    parser.add_argument("--min-names", type=int, default=5, help="minimum valid names per date (default 5)")
    parser.add_argument("--horizons", default="", help="comma-separated subset of horizons to score, e.g. 1,5")
    parser.add_argument("--factor-name", default="factor", help="label when the CSV has no factor_name column")
    parser.add_argument("--json", action="store_true", help="print JSON to stdout when no output path is given")
    parser.add_argument("--out-json", help="write the JSON result to this path")
    parser.add_argument("--out-md", help="write the Markdown report to this path")
    args = parser.parse_args(argv)

    horizons: list[int] | None = None
    if args.horizons.strip():
        try:
            horizons = [int(part) for part in args.horizons.split(",") if part.strip()]
        except ValueError:
            print("error: --horizons must be comma-separated integers", file=sys.stderr)
            return 2
        if any(h <= 0 for h in horizons):
            print("error: --horizons values must be positive integers", file=sys.stderr)
            return 2

    try:
        text = Path(args.panel).read_text(encoding="utf-8-sig")
        rows = read_rows(text, default_factor_name=args.factor_name.strip() or "factor")
        result = compute(rows, min_names=args.min_names, horizons=horizons)
    except InputRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 3
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if not any(f["horizons"] for f in result["factors"]):
        print("refused: no rows match the requested horizon filter", file=sys.stderr)
        return 3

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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
