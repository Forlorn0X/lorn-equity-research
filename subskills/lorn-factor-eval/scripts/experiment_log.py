#!/usr/bin/env python3
"""Lorn Factor Eval: append-only experiment log (one JSON object per line).

Why this exists
---------------
The RD-Agent style loop is only honest if every trial is written down before
the next one starts, including the ones that failed. A rejected hypothesis is
evidence: it stops the same idea from being rediscovered as new. This script
appends validated entries to a JSONL file and offers no way to rewrite,
truncate or delete an existing record.

Entry (also see assets/experiment-log.schema.json)
--------------------------------------------------
::

    {
      "id": "exp-0001",
      "date": "2025-01-10",
      "hypothesis": "...",
      "change": "...",
      "data_snapshot": "...",
      "metrics": {"mean_ic": 0.42, "icir": 1.2, "n_dates": 120},
      "verdict": "promising",
      "notes": "..."
    }

Rules: all eight fields are required, no extra fields; ``verdict`` is one of
promising, rejected or inconclusive; ``metrics`` is a non-empty object of
finite numbers; the other text fields are non-empty strings; ``id`` matches
``[A-Za-z0-9][A-Za-z0-9._-]{0,63}`` and must be unique within the log;
``date`` is a valid ISO date (YYYY-MM-DD). Appending writes one compact
canonical line (fixed field order, sorted metric keys, newline) in append mode
only.

Usage
-----
::

    python scripts/experiment_log.py append LOG.jsonl ENTRY.json   # or ENTRY '-' for stdin
    python scripts/experiment_log.py list LOG.jsonl [--verdict rejected] [--json]
    python scripts/experiment_log.py verify LOG.jsonl [--json]

Exit codes: 0 ok, 3 refused (invalid entry, duplicate id, corrupt log),
2 unreadable input / bad usage. Deterministic and offline: no network, no
clock, no randomness.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import date
from pathlib import Path

SCHEMA = "lorn.experiment-log/1.0"
VERIFY_SCHEMA = "lorn.experiment-log-verify/1.0"
FIELD_ORDER = ["id", "date", "hypothesis", "change", "data_snapshot", "metrics", "verdict", "notes"]
VERDICTS = ["promising", "rejected", "inconclusive"]
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class LogRefused(Exception):
    """The entry or the log cannot be accepted (exit code 3)."""


def _is_number(value) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def validate_entry(entry) -> list[str]:
    """Return a list of human-readable problems; empty means valid."""
    if not isinstance(entry, dict):
        return ["entry must be a JSON object"]
    errors: list[str] = []
    missing = [field for field in FIELD_ORDER if field not in entry]
    if missing:
        errors.append(f"missing field(s): {', '.join(missing)}")
    extra = sorted(k for k in entry if k not in FIELD_ORDER)
    if extra:
        errors.append(f"unknown field(s): {', '.join(extra)}")

    if "id" in entry:
        value = entry["id"]
        if not isinstance(value, str) or not ID_PATTERN.match(value):
            errors.append("id must match [A-Za-z0-9][A-Za-z0-9._-]{0,63}")
    if "date" in entry:
        value = entry["date"]
        if not isinstance(value, str) or not DATE_PATTERN.match(value):
            errors.append("date must be YYYY-MM-DD")
        else:
            try:
                date.fromisoformat(value)
            except ValueError:
                errors.append(f"date is not a valid calendar date: {value!r}")
    for field in ("hypothesis", "change", "data_snapshot", "notes"):
        if field in entry:
            value = entry[field]
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{field} must be a non-empty string")
    if "metrics" in entry:
        value = entry["metrics"]
        if not isinstance(value, dict) or not value:
            errors.append("metrics must be a non-empty object of finite numbers")
        else:
            for key in sorted(value, key=str):
                if not isinstance(key, str) or not key.strip() or key != key.strip():
                    errors.append(f"metrics key {key!r} must be a non-empty string without surrounding spaces")
                elif not _is_number(value[key]):
                    errors.append(f"metrics.{key} must be a finite number, got {value[key]!r}")
    if "verdict" in entry:
        value = entry["verdict"]
        if value not in VERDICTS:
            errors.append(f"verdict must be one of {', '.join(VERDICTS)}, got {value!r}")
    return errors


def canonical_entry(entry: dict) -> dict:
    """Validated entry in canonical field order with sorted metric keys."""
    ordered = {field: entry[field] for field in FIELD_ORDER}
    ordered["metrics"] = {key: entry["metrics"][key] for key in sorted(entry["metrics"])}
    return ordered


def canonical_line(entry: dict) -> str:
    return json.dumps(canonical_entry(entry), ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _read_log_text(path: Path) -> tuple[str | None, list[str]]:
    """Read the log; returns (text or None when absent, structural errors)."""
    if not path.exists():
        return None, []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise LogRefused(f"cannot read log {path}: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise LogRefused(f"log {path} is not valid UTF-8: {exc}") from exc
    return text, []


def parse_log(text: str) -> tuple[list[dict], list[str]]:
    """Parse and validate JSONL text; returns (valid entries, errors)."""
    entries: list[dict] = []
    errors: list[str] = []
    seen: dict[str, int] = {}
    if text == "":
        return entries, errors
    if not text.endswith("\n"):
        errors.append("log does not end with a newline (possible partial write)")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            errors.append(f"line {number}: blank line")
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"line {number}: not valid JSON ({exc.msg})")
            continue
        problems = validate_entry(entry)
        if problems:
            errors.extend(f"line {number}: {problem}" for problem in problems)
            continue
        entry_id = entry["id"]
        if entry_id in seen:
            errors.append(f"line {number}: duplicate id {entry_id!r} (first seen on line {seen[entry_id]})")
            continue
        seen[entry_id] = number
        entries.append(entry)
    return entries, errors


def load_entries(path: Path, allow_missing: bool = False) -> list[dict]:
    if not path.exists():
        if allow_missing:
            return []
        raise LogRefused(f"log not found: {path}")
    text, _ = _read_log_text(path)
    entries, errors = parse_log(text or "")
    if errors:
        raise LogRefused("; ".join(errors))
    return entries


def append_entry(path: Path, entry) -> dict:
    """Validate and append one entry in append mode; never rewrites the file."""
    problems = validate_entry(entry)
    if problems:
        raise LogRefused("invalid entry: " + "; ".join(problems))
    existing_text: str | None = None
    if path.exists():
        existing_text, _ = _read_log_text(path)
        entries, errors = parse_log(existing_text or "")
        if errors:
            raise LogRefused("existing log is invalid, refusing to append: " + "; ".join(errors))
        if existing_text and not existing_text.endswith("\n"):
            raise LogRefused("existing log does not end with a newline, refusing to append")
        if any(item["id"] == entry["id"] for item in entries):
            raise LogRefused(f"duplicate id {entry['id']!r}; entries are append-only and ids are never reused")
    path.parent.mkdir(parents=True, exist_ok=True)
    line = canonical_line(entry)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(line + "\n")
    return canonical_entry(entry)


def verify_log(path: Path) -> dict:
    if not path.exists():
        raise LogRefused(f"log not found: {path}")
    text, _ = _read_log_text(path)
    entries, errors = parse_log(text or "")
    counts = {verdict: sum(1 for e in entries if e["verdict"] == verdict) for verdict in VERDICTS}
    return {
        "schema": VERIFY_SCHEMA,
        "log": str(path),
        "ok": not errors,
        "entries": len(entries),
        "counts": counts,
        "errors": errors,
    }


def _cell(value) -> str:
    text = str(value).replace("\r", " ").replace("\n", " ").replace("|", "\\|")
    return text


def _metrics_text(metrics: dict) -> str:
    parts = []
    for key in sorted(metrics):
        value = metrics[key]
        if isinstance(value, bool):
            text = str(value)
        elif isinstance(value, int):
            text = f"{value:,}"
        elif isinstance(value, float):
            text = f"{value:.6g}"
        else:
            text = str(value)
        parts.append(f"{key}={text}")
    return ", ".join(parts)


def to_markdown(entries: list[dict]) -> str:
    counts = {verdict: sum(1 for e in entries if e["verdict"] == verdict) for verdict in VERDICTS}
    lines = [
        "# Experiment log",
        "",
        "Entries listed: {n} (promising {p}, rejected {r}, inconclusive {i})".format(
            n=len(entries), p=counts["promising"], r=counts["rejected"], i=counts["inconclusive"]
        ),
        "",
        "| ID | Date | Verdict | Hypothesis | Change | Data snapshot | Metrics | Notes |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for entry in entries:
        lines.append(
            "| " + " | ".join([
                _cell(entry["id"]), _cell(entry["date"]), _cell(entry["verdict"]),
                _cell(entry["hypothesis"]), _cell(entry["change"]), _cell(entry["data_snapshot"]),
                _cell(_metrics_text(entry["metrics"])), _cell(entry["notes"]),
            ]) + " |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Append-only experiment log (JSONL).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_append = sub.add_parser("append", help="validate and append one entry")
    p_append.add_argument("log", help="JSONL log path (created if absent)")
    p_append.add_argument("entry", help="JSON entry file, or - to read stdin")

    p_list = sub.add_parser("list", help="list entries in append order")
    p_list.add_argument("log", help="JSONL log path")
    p_list.add_argument("--verdict", choices=VERDICTS, help="only show entries with this verdict")
    p_list.add_argument("--json", action="store_true", help="print a JSON array instead of a table")

    p_verify = sub.add_parser("verify", help="re-validate every line and id")
    p_verify.add_argument("log", help="JSONL log path")
    p_verify.add_argument("--json", action="store_true", help="print the verification result as JSON")

    args = parser.parse_args(argv)
    try:
        if args.command == "append":
            try:
                raw = sys.stdin.read() if args.entry == "-" else Path(args.entry).read_text(encoding="utf-8-sig")
            except OSError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 2
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError as exc:
                print(f"refused: entry is not valid JSON: {exc.msg}", file=sys.stderr)
                return 3
            saved = append_entry(Path(args.log), entry)
            print(f"appended {saved['id']} ({saved['verdict']})")
            return 0

        if args.command == "list":
            entries = load_entries(Path(args.log))
            if args.verdict:
                entries = [e for e in entries if e["verdict"] == args.verdict]
            if args.json:
                print(json.dumps(entries, ensure_ascii=False, indent=2, allow_nan=False))
            else:
                print(to_markdown(entries).rstrip("\n"))
            return 0

        if args.command == "verify":
            result = verify_log(Path(args.log))
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            elif result["ok"]:
                counts = ", ".join(f"{v} {result['counts'][v]}" for v in VERDICTS)
                print(f"OK: {result['entries']} entries ({counts}) in {result['log']}")
            else:
                print(f"FAIL: {len(result['errors'])} problem(s) in {result['log']}", file=sys.stderr)
                for problem in result["errors"]:
                    print(f"  {problem}", file=sys.stderr)
            return 0 if result["ok"] else 3
    except LogRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 3
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
