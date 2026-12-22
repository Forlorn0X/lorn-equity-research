#!/usr/bin/env python3
"""Batched, self-checking pipeline steps for a Lorn Equity Research run.

Three subcommands, each one call per loop and each ending with exactly one
machine-readable ``@@lorn-step`` marker line on stdout (human detail on stderr):

  build  rebuild the workbook from analysis.json, recalculate it, and validate
         it against analysis.json in one call.  If validation finds a
         valuation mismatch it prints a field-level diff and exits 3.  It
         NEVER edits analysis.json: a modelling error must not become a PASS.
  docs   text-lint the Markdown reports first (banned phrases, placeholders,
         required sections, target/rating traceability) and stop with exit 3
         before anything is rendered; then build charts, render every PDF
         sequentially, check page counts, seal the bundle
         (bundle_manifest.json), and run check_outputs.py logic.
         docs is the only command that writes the seal. It needs a valid
         recalculated .calc.json and a chart manifest built from it.
         --lint-only, --dry-run and --no-render never write a seal.
  ship   copy the bundle to ~/Downloads/<run folder> (or --to DEST) and
         re-run the output checker on the copy (the seal is copied too).

Usage:
    python scripts/pipeline.py build RUN_DIR [--no-rebuild] [--timeout 240] [--dry-run]
    python scripts/pipeline.py docs  RUN_DIR [--lint-only] [--timeout 90] [--browser PATH]
    python scripts/pipeline.py ship  RUN_DIR [--to DEST] [--force] [--dry-run]

Exit codes (docs/pipeline-contract.md):
    0 ok | 2 bad input | 3 a gate ran and failed (diff printed) | 4 partial (named gap, e.g. no browser)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import _step  # noqa: E402

SCRIPT = "pipeline"
TOL_PS = 0.011      # same per-share tolerance as validate_model.py
TOL_WACC = 0.0005   # same as validate_model.py (warning there, diff here)
TOL_UPSIDE = 0.001
MIN_CHARS = {"brief": 700, "detailed": 1500, "digest": 1500, "update": 700}
MIN_PAGES = {"detailed": 2, "brief": 1, "digest": 1, "update": 1}


class BadInput(ValueError):
    """The run folder or a flag is unusable (exit 2)."""


# =========================================================================== shared run lookup
def _load_analysis(run_dir: Path) -> dict:
    if not run_dir.is_dir():
        raise BadInput(f"run folder not found: {run_dir}")
    apath = run_dir / "analysis.json"
    if not apath.is_file():
        raise BadInput(f"analysis.json not found in {run_dir}")
    try:
        analysis = json.loads(apath.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BadInput(f"analysis.json is unreadable: {exc}")
    if not isinstance(analysis, dict) or not isinstance(analysis.get("company"), dict):
        raise BadInput("analysis.json has no company object")
    return analysis


def _ticker_date(analysis: dict) -> tuple[str, str]:
    ticker = str(analysis.get("company", {}).get("ticker") or "")
    date = str(analysis.get("run", {}).get("date") or "")
    if not ticker or not re.fullmatch(r"[A-Z0-9.\-]{1,12}", ticker):
        raise BadInput(f"analysis.json company.ticker is missing or not a clean ticker: {ticker!r}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise BadInput(f"analysis.json run.date must be YYYY-MM-DD: {date!r}")
    return ticker, date


def _find(run_dir: Path, pattern: str) -> Path | None:
    hits = sorted(p for p in run_dir.iterdir() if p.is_file() and re.fullmatch(pattern, p.name))
    return hits[-1] if hits else None


def _doc_files(run_dir: Path, ticker: str, date: str) -> dict[str, Path | None]:
    t, d = re.escape(ticker), re.escape(date)
    out: dict[str, Path | None] = {
        "detailed": _find(run_dir, rf"Lorn_{t}_Detailed_Report_{d}\.md"),
        "brief": _find(run_dir, rf"Lorn_{t}_Plain_Brief_{d}\.md"),
        "digest": _find(run_dir, rf"Lorn_{t}_Filing_Digest_{d}\.md"),
        "update": _find(run_dir, rf"Lorn_{t}_Update_{d}\.md"),
    }
    # a date override in a filename is tolerated the same way check_outputs.py tolerates it
    if out["detailed"] is None:
        out["detailed"] = _find(run_dir, rf"Lorn_{t}_Detailed_Report_\d{{4}}-\d{{2}}-\d{{2}}\.md")
    if out["brief"] is None:
        out["brief"] = _find(run_dir, rf"Lorn_{t}_Plain_Brief_\d{{4}}-\d{{2}}-\d{{2}}\.md")
    if out["digest"] is None:
        out["digest"] = _find(run_dir, rf"Lorn_{t}_Filing_Digest_\d{{4}}-\d{{2}}-\d{{2}}\.md")
    if out["update"] is None:
        out["update"] = _find(run_dir, rf"Lorn_{t}_Update_\d{{4}}-\d{{2}}-\d{{2}}\.md")
    return out


def _sha(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


# =========================================================================== build
DIFF_FIELDS = [
    # (label, declared getter, recalculated cell, tolerance, is_rating)
    ("perShare.dcf", ("valuation", "perShare", "dcf"), "DCF!C28", TOL_PS, False),
    ("scenarios.Bear.value", ("valuation", "scenarios", 0, "value"), "Scenarios!C68", TOL_PS, False),
    ("scenarios.Base.value", ("valuation", "scenarios", 1, "value"), "Scenarios!C69", TOL_PS, False),
    ("scenarios.Bull.value", ("valuation", "scenarios", 2, "value"), "Scenarios!C70", TOL_PS, False),
    ("priceTarget", ("valuation", "priceTarget"), "Scenarios!B72", TOL_PS, False),
    ("upside", ("valuation", "upside"), "Scenarios!B74", TOL_UPSIDE, False),
    ("rating", ("valuation", "rating"), "Scenarios!B75", None, True),
    ("perShare.comps", ("valuation", "perShare", "comps"), "Comps!F30", TOL_PS, False),
    ("wacc", ("valuation", "wacc"), "WACC!C22", TOL_WACC, False),
    ("currentPrice", ("valuation", "currentPrice"), "Scenarios!B73", TOL_PS, False),
]


def _declared(analysis: dict, path: tuple):
    cur = analysis
    for key in path:
        if isinstance(key, int):
            if not isinstance(cur, list) or len(cur) <= key:
                return None
            cur = cur[key]
        else:
            if not isinstance(cur, dict) or key not in cur:
                return None
            cur = cur[key]
    return cur


def valuation_diff(analysis: dict, values: dict) -> list[dict]:
    """Field-level comparison of analysis.json's declared valuation with recalculated workbook values."""
    rows = []
    for label, path, cell, tol, is_rating in DIFF_FIELDS:
        declared = _declared(analysis, path)
        recalculated = values.get(cell)
        row = {"field": label, "declared": declared, "recalculated": recalculated, "tolerance": tol, "match": False, "note": ""}
        if is_rating:
            row["match"] = declared is not None and recalculated == declared
            if declared is None:
                row["note"] = "declared value missing"
            elif not row["match"]:
                row["note"] = f"declared {declared!r} vs recalculated {recalculated!r}"
            rows.append(row)
            continue
        num_decl = isinstance(declared, (int, float)) and not isinstance(declared, bool)
        num_rec = isinstance(recalculated, (int, float)) and not isinstance(recalculated, bool)
        if not num_decl:
            row["note"] = "declared value missing or not numeric"
        elif not num_rec:
            row["note"] = f"recalculated value not numeric ({recalculated!r})"
        else:
            delta = float(recalculated) - float(declared)
            row["diff"] = round(delta, 6)
            row["match"] = abs(delta) <= tol
            if not row["match"]:
                kind = "recalculated is HIGHER than declared" if delta > 0 else "recalculated is LOWER than declared"
                row["note"] = f"{kind} by {abs(delta):.4f} (tolerance {tol})"
        rows.append(row)
    return rows


def _fmt_num(x, nd: int = 4) -> str:
    if isinstance(x, bool) or x is None:
        return str(x)
    if isinstance(x, (int, float)):
        return f"{x:,.{nd}f}"
    return repr(x)


def _diff_table(rows: list[dict]) -> str:
    head = f"{'field':<22} {'analysis.json (declared)':>24} {'workbook (recalculated)':>24} {'diff':>10}  status"
    lines = [head, "-" * len(head)]
    for r in rows:
        dec = _fmt_num(r["declared"])
        rec = _fmt_num(r["recalculated"])
        if isinstance(r["field"], str) and r["field"] == "rating":
            dec, rec = str(r["declared"]), str(r["recalculated"])
        d = "n/a" if "diff" not in r else f"{r['diff']:+.4f}"
        status = "ok" if r["match"] else "MISMATCH"
        lines.append(f"{r['field']:<22} {dec:>24} {rec:>24} {d:>10}  {status}")
    return "\n".join(lines)


def cmd_build(args, t0: float) -> int:
    run_dir = Path(args.run).resolve()
    analysis_path = run_dir / "analysis.json"
    try:
        analysis = _load_analysis(run_dir)
        ticker, date = _ticker_date(analysis)
    except BadInput as exc:
        _step.log(SCRIPT, f"ERROR: {exc}")
        return _step.emit(SCRIPT, "failed", {}, [str(exc)], [], time.time() - t0, exit_code=2)

    import build_model
    import recalc as recalc_mod
    import validate_model

    before_sha = _sha(analysis_path)
    stamp = date.replace("-", "")
    if args.no_rebuild:
        # --no-rebuild only re-checks an existing workbook: prefer the bare file when there is one
        bare = run_dir / f"Lorn_{ticker}_Model_{stamp}.xlsx"
        xlsx = bare if bare.is_file() else _find(run_dir, rf"Lorn_{re.escape(ticker)}_Model_\d{{8}}\.xlsx")
        if xlsx is None:
            msg = f"--no-rebuild: no model workbook Lorn_{ticker}_Model_*.xlsx in {run_dir}"
            _step.log(SCRIPT, f"ERROR: {msg}")
            return _step.emit(SCRIPT, "failed", {}, [msg], [], time.time() - t0, exit_code=2)
        _step.log(SCRIPT, f"build: reusing existing workbook {xlsx.name} (--no-rebuild)")
    else:
        xlsx = run_dir / f"Lorn_{ticker}_Model_{stamp}.xlsx"
        _step.log(SCRIPT, f"build: building {xlsx.name} from analysis.json ...")
        if args.dry_run:
            _step.log(SCRIPT, "build: --dry-run, nothing written")
            return _step.emit(SCRIPT, "ok", {"dry_run": 1, "workbook_written": 0}, [], [], time.time() - t0)
        # Build to a sibling temp name first so a builder crash cannot leave a half-written workbook
        # that looks like this run's model.
        tmp_dir = run_dir / ".lorn" / "build-tmp"
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        try:
            built = build_model.build(analysis, tmp_dir, date)
            os.replace(built, xlsx)
        except (ValueError, KeyError, TypeError) as exc:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            msg = f"model builder rejected analysis.json: {type(exc).__name__}: {exc}"
            _step.log(SCRIPT, f"ERROR: {msg}")
            return _step.emit(SCRIPT, "failed", {}, [msg], [], time.time() - t0, exit_code=2)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        _step.log(SCRIPT, f"build: wrote {xlsx.name} ({xlsx.stat().st_size:,} bytes)")
    if args.dry_run:
        _step.log(SCRIPT, "build: --dry-run, nothing recalculated or written")
        return _step.emit(SCRIPT, "ok", {"dry_run": 1, "workbook_written": 0}, [], [], time.time() - t0)

    # ---- recalc
    t_rec = time.time()
    calc_json = xlsx.with_name(xlsx.stem + ".calc.json")
    calc = recalc_mod.recalc(xlsx, calc_json, timeout=args.timeout)
    rec_secs = round(time.time() - t_rec, 2)
    engine = calc.get("engine")
    cells = calc.get("cell_count")
    if calc.get("status") != "ok" or not calc.get("recalculated"):
        reason = calc.get("reason") or calc.get("error") or "no calculation engine available"
        msg = f"recalculation failed ({engine}): {reason}"
        _step.log(SCRIPT, f"GATE FAILED: {msg}")
        return _step.emit(SCRIPT, "failed", {"recalc": 0, "engine": engine or "none", "recalc_seconds": rec_secs}, [msg], [str(xlsx)], time.time() - t0)
    _step.log(SCRIPT, f"build: recalculated with {engine} in {rec_secs}s ({cells} cells, error cells: {len(calc.get('error_cells') or [])})")

    # ---- validate against the freshly written cache
    res = validate_model.validate(analysis_path, xlsx, calc_json, rerun=False)
    values = calc.get("values") or {}
    diff_rows = valuation_diff(analysis, values)
    mismatches = [r for r in diff_rows if not r["match"]]
    criticals = [f for f in res.get("findings", []) if f.get("severity") == "Critical"]
    warnings = [f for f in res.get("findings", []) if f.get("severity") == "Warning"]
    after_sha = _sha(analysis_path)
    counts = {
        "validated": 1 if res.get("status") == "pass" else 0,
        "critical": res.get("critical", len(criticals)),
        "warnings": res.get("warnings", len(warnings)),
        "diff_mismatches": len(mismatches),
        "recalc_cells": cells or 0,
        "recalc_seconds": rec_secs,
        "engine": engine,
        "analysis_rewritten": 0 if before_sha == after_sha else 1,
    }
    artifacts = [str(xlsx), str(calc_json)]

    if res.get("status") == "pass":
        _step.log(SCRIPT, f"build: validate_model PASS ({counts['warnings']} warning(s)); {ticker} DCF {_fmt_num(values.get('DCF!C28'), 4)} / target {_fmt_num(values.get('Scenarios!B72'), 4)} / rating {values.get('Scenarios!B75')} ties to analysis.json")
        for f in warnings:
            _step.log(SCRIPT, f"  [Warning] {f.get('area')}: {f.get('message')}")
        return _step.emit(SCRIPT, "ok", counts, [f["message"] for f in warnings], artifacts, time.time() - t0)

    # ---- gate failed: print the field-level diff and stop.  analysis.json is never touched.
    _step.log(SCRIPT, "GATE FAILED: recalculated workbook does not tie to analysis.json. analysis.json was NOT changed; a human decides whether the model or the declared values are wrong.")
    _step.log(SCRIPT, "")
    _step.log(SCRIPT, f"{ticker}: declared (analysis.json) vs recalculated (workbook)")
    _step.log(SCRIPT, _diff_table(diff_rows))
    if criticals:
        _step.log(SCRIPT, "")
        _step.log(SCRIPT, "validate_model critical findings:")
        for f in criticals:
            _step.log(SCRIPT, f"  [Critical] {f.get('area')}: {f.get('message')}")
    report = {
        "ticker": ticker, "run": str(run_dir), "workbook": str(xlsx), "calc_json": str(calc_json),
        "validation": res, "diff": diff_rows, "analysis_rewritten": before_sha != after_sha,
        "note": "Suggestion only: analysis.json was not modified. If (and only if) a human decides the workbook is right, "
                "recalculated values are listed above. Never apply this diff automatically.",
    }
    report_path = run_dir / ".lorn" / "build-diff.json"
    try:
        _step.write_json(report_path, report)
        artifacts.append(str(report_path))
    except OSError:
        pass
    warn_list = [f"{r['field']}: {r['note']}" for r in mismatches] + [f.get("message", "") for f in criticals if not any(r["note"] and r["note"] in f.get("message", "") for r in mismatches)]
    return _step.emit(SCRIPT, "failed", counts, warn_list or ["validation failed"], artifacts, time.time() - t0)


# =========================================================================== docs
def text_lint(run_dir: Path, analysis: dict) -> tuple[list[dict], dict[str, Path | None]]:
    """Lint the Markdown reports before anything is rendered.

    Returns (findings, docs).  Findings have ``severity`` Critical (blocks rendering)
    or Warning.  Rules mirror check_outputs.py (same BANNED / PLACEHOLDERS /
    REQUIRED_SECTIONS lists and the same traceability checks) plus the two
    numeric anchors check_outputs only warns about are kept as warnings here,
    so a passing lint does not surprise the final output check.
    """
    import check_outputs as co

    ticker, date = _ticker_date(analysis)
    docs = _doc_files(run_dir, ticker, date)
    findings: list[dict] = []

    def add(sev: str, kind: str, file: str, message: str):
        findings.append({"severity": sev, "kind": kind, "file": file, "message": message})

    texts: dict[str, str] = {}
    for kind in ("detailed", "brief", "digest", "update"):
        p = docs.get(kind)
        if p is None:
            if kind != "update":
                add("Critical", "missing-file", "", f"required {kind} Markdown not found (pattern Lorn_{ticker}_*_{date}.md)")
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        texts[kind] = text
        low = text.lower()
        for token in co.PLACEHOLDERS:
            idx = low.find(token.lower())
            if idx >= 0:
                ctx = text[max(0, idx - 30):idx + len(token) + 30].replace("\n", " ")
                add("Critical", "placeholder", p.name, f"placeholder {token!r} left in the document: …{ctx}…")
        for section in co.REQUIRED_SECTIONS[kind]:
            if section not in low:
                add("Critical", "required-section", p.name, f"required section/content {section!r} is missing")
        for phrase in co.BANNED:
            for m in re.finditer(rf"\b{re.escape(phrase)}\b", low):
                ctx = low[max(0, m.start() - 40):m.end() + 40].replace("\n", " ")
                if phrase == "leverage" and "operating leverage" in ctx:
                    continue
                add("Critical", "banned-phrase", p.name, f"promotional phrase {phrase!r} found: …{ctx}…")
                break
        if len(text) < MIN_CHARS[kind]:
            add("Warning", "short", p.name, f"document looks short ({len(text)} characters; expected at least {MIN_CHARS[kind]})")
        if re.search(r"(?m)^#\s+\S", text) is None:
            add("Warning", "heading", p.name, "no H1 heading found")

    v = analysis.get("valuation") or {}
    target = v.get("priceTarget")
    rating = str(v.get("rating") or "")
    price = v.get("currentPrice")
    dcf = (v.get("perShare") or {}).get("dcf")
    for kind in ("detailed", "brief"):
        text = texts.get(kind)
        if not text:
            continue
        fname = docs[kind].name if docs.get(kind) else kind
        if isinstance(target, (int, float)) and not isinstance(target, bool):
            if f"{target:,.2f}" not in text:
                add("Critical", "traceability", fname, f"price target {target:,.2f} does not appear verbatim in the {kind} document")
        if rating and re.search(rf"(?<![A-Za-z]){re.escape(rating)}(?![A-Za-z])", text, flags=re.I) is None:
            # same rule as check_outputs.py: the declared rating must appear as a word ("buyback" is not "BUY")
            add("Critical", "traceability", fname, f"rating {rating!r} does not appear in the {kind} document")
        if isinstance(price, (int, float)) and not isinstance(price, bool) and f"{price:,.2f}" not in text:
            add("Warning", "traceability", fname, f"current price {price:,.2f} does not appear verbatim")
        if isinstance(dcf, (int, float)) and not isinstance(dcf, bool) and f"{dcf:,.2f}" not in text:
            add("Warning", "traceability", fname, f"DCF value {dcf:,.2f} does not appear verbatim")
    return findings, docs


def _pdf_pages(pdf: Path) -> int | None:
    try:
        import pymupdf  # PyMuPDF >= 1.24
    except ImportError:  # pragma: no cover - older PyMuPDF
        import fitz as pymupdf  # type: ignore
    try:
        doc = pymupdf.open(str(pdf))
        try:
            return int(doc.page_count)
        finally:
            doc.close()
    except Exception:
        return None


def cmd_docs(args, t0: float) -> int:
    run_dir = Path(args.run).resolve()
    analysis_path = run_dir / "analysis.json"
    try:
        analysis = _load_analysis(run_dir)
        ticker, date = _ticker_date(analysis)
    except BadInput as exc:
        _step.log(SCRIPT, f"ERROR: {exc}")
        return _step.emit(SCRIPT, "failed", {}, [str(exc)], [], time.time() - t0, exit_code=2)

    import build_charts
    import check_outputs as co
    import recalc as recalc_mod
    import render_pdf

    # ---- stage 1: text lint BEFORE any chart or PDF work
    findings, docs = text_lint(run_dir, analysis)
    criticals = [f for f in findings if f["severity"] == "Critical"]
    lint_warnings = [f for f in findings if f["severity"] == "Warning"]
    lint_counts = {"lint_findings": len(findings), "lint_criticals": len(criticals), "lint_warnings": len(lint_warnings)}
    artifacts: list[str] = []
    if criticals:
        _step.log(SCRIPT, f"GATE FAILED: text lint found {len(criticals)} blocking issue(s) in the Markdown. Nothing was rendered; fix all of them in one pass and run docs again.")
        for f in findings:
            name = f["file"] or "(run)"
            _step.log(SCRIPT, f"  [{f['severity']}] {f['kind']}  {name}: {f['message']}")
        return _step.emit(SCRIPT, "failed", lint_counts, [f"{f['file']}: {f['message']}" for f in criticals] + [f"{f['file']}: {f['message']}" for f in lint_warnings],
                          [], time.time() - t0)
    for f in lint_warnings:
        _step.log(SCRIPT, f"  [Warning] {f['kind']}  {f['file']}: {f['message']}")
    _step.log(SCRIPT, f"docs: text lint clean ({len(lint_warnings)} warning(s)) across {sum(1 for p in docs.values() if p)} Markdown file(s)")
    if args.lint_only:
        return _step.emit(SCRIPT, "ok", {**lint_counts, "rendered": 0}, [f"{f['file']}: {f['message']}" for f in lint_warnings], [], time.time() - t0)
    if args.dry_run:
        _step.log(SCRIPT, "docs: --dry-run, nothing rendered or written")
        return _step.emit(SCRIPT, "ok", {**lint_counts, "rendered": 0, "dry_run": 1}, [f"{f['file']}: {f['message']}" for f in lint_warnings], [], time.time() - t0)

    # ---- stage 2: charts (one call, from analysis.json + the cached recalculated values)
    calc_json = None
    calc = None
    for p in sorted(run_dir.glob("*.calc.json")):
        c = recalc_mod.load_calc(p)
        if c and c.get("status") == "ok" and c.get("values"):
            calc, calc_json = c, p
            break
    charts_dir = run_dir / "charts"
    try:
        manifest = build_charts.build_charts(analysis, charts_dir, calc)
    except Exception as exc:  # a chart failure is a gate failure: the output check would fail anyway
        msg = f"chart build failed: {type(exc).__name__}: {exc}"
        _step.log(SCRIPT, f"GATE FAILED: {msg}")
        return _step.emit(SCRIPT, "failed", lint_counts, [msg], [], time.time() - t0)
    chart_files = sorted(charts_dir.glob("*.png")) if charts_dir.is_dir() else []
    _step.log(SCRIPT, f"docs: charts built ({len(chart_files)} PNG, manifest {'ok' if manifest else 'empty'})")
    if (charts_dir / "index.json").exists():
        artifacts.append(str(charts_dir / "index.json"))

    # ---- stage 3: PDF renders, strictly sequential (one browser at a time)
    browsers = render_pdf._browsers()
    browser = Path(args.browser) if args.browser else (browsers[0] if browsers else None)
    if browser is None or not Path(browser).exists():
        gap = "no Chromium-based browser (Chrome/Edge) found; set LORN_BROWSER or pass --browser. PDFs were NOT rendered and existing PDFs were left untouched."
        _step.log(SCRIPT, f"PARTIAL: {gap}")
        return _step.emit(SCRIPT, "partial", {**lint_counts, "rendered": 0}, [gap], artifacts, time.time() - t0, exit_code=4)
    docs = docs if not args.no_render else docs
    render_results: dict[str, dict] = {}
    pages: dict[str, int | None] = {}
    failed: list[str] = []
    for kind in ("detailed", "brief", "digest", "update"):
        md = docs.get(kind)
        if md is None:
            continue
        t_r = time.time()
        r = render_pdf.render(md, run_dir, timeout=args.timeout, browser=Path(browser))
        secs = round(time.time() - t_r, 2)
        pdf = Path(r["pdf"]) if r.get("pdf") else md.with_suffix(".pdf")
        n = _pdf_pages(pdf) if r.get("status") == "ok" else None
        render_results[kind] = {"md": md.name, "pdf": pdf.name, "status": r.get("status"), "bytes": r.get("bytes"),
                                "engine": r.get("engine"), "seconds": secs, "pages": n, "error": r.get("error")}
        pages[kind] = n
        if r.get("status") != "ok":
            failed.append(f"{md.name}: {r.get('error')}")
            _step.log(SCRIPT, f"docs: RENDER FAILED {md.name}: {r.get('error')}")
            continue
        need = MIN_PAGES.get(kind, 1)
        if n is None or n < 1:
            failed.append(f"{pdf.name}: PDF unreadable or has no pages")
            _step.log(SCRIPT, f"docs: PAGE-COUNT CHECK FAILED {pdf.name}: cannot read page count")
            continue
        if n < need:
            failed.append(f"{pdf.name}: only {n} page(s), expected at least {need}")
            _step.log(SCRIPT, f"docs: PAGE-COUNT CHECK FAILED {pdf.name}: {n} page(s), expected at least {need}")
            continue
        _step.log(SCRIPT, f"docs: rendered {md.name} -> {pdf.name} ({r.get('bytes', 0):,} bytes, {n} pages, {secs}s)")
        artifacts.append(str(pdf))

    total_pages = sum(n for n in pages.values() if isinstance(n, int))
    counts = {**lint_counts, "rendered": sum(1 for r in render_results.values() if r["status"] == "ok"),
              "charts": len(chart_files), "pages": total_pages}
    for k, n in pages.items():
        if isinstance(n, int):
            counts[f"pages_{k}"] = n
    warnings = [f"{f['file']}: {f['message']}" for f in lint_warnings]
    summary = {"ticker": ticker, "run": str(run_dir), "lint": findings, "charts": len(chart_files), "renders": render_results,
               "pages": pages, "engine": "chromium", "browser": str(browser)}
    if failed:
        summary["failed"] = failed
        out = run_dir / ".lorn" / "docs.json"
        _step.write_json(out, summary)
        artifacts.append(str(out))
        return _step.emit(SCRIPT, "failed", counts, warnings + failed, artifacts, time.time() - t0)
    if args.no_render:
        summary["note"] = "--no-render: existing PDFs were not regenerated; the bundle was not sealed"
        out = run_dir / ".lorn" / "docs.json"
        _step.write_json(out, summary)
        artifacts.append(str(out))
        return _step.emit(SCRIPT, "ok", counts, warnings, artifacts, time.time() - t0)

    # ---- stage 4: seal the finished bundle, then check it
    # Only a complete, verified run is sealed: a valid recalculated workbook and a chart
    # manifest that says it used the calculated values. If the final check fails, the new
    # seal is removed, so a failed run never leaves a seal that looks valid.
    seal_path = run_dir / _step.SEAL_NAME
    if calc_json is None or calc is None:
        msg = f"no valid recalculated .calc.json in {run_dir.name}; the bundle is not sealed. Run pipeline.py build first."
        _step.log(SCRIPT, f"GATE FAILED: {msg}")
        return _step.emit(SCRIPT, "failed", counts, warnings + [msg], artifacts, time.time() - t0)
    chart_index = _step.get_json(charts_dir / "index.json", {})
    if not isinstance(chart_index, dict) or chart_index.get("usesCalculatedWorkbook") is not True:
        msg = "charts/index.json does not say it used the calculated workbook; the bundle is not sealed"
        _step.log(SCRIPT, f"GATE FAILED: {msg}")
        return _step.emit(SCRIPT, "failed", counts, warnings + [msg], artifacts, time.time() - t0)
    try:
        manifest = _step.build_manifest(run_dir, analysis, calc)
        _step.write_manifest(run_dir, manifest)
    except OSError as exc:
        msg = f"could not write {_step.SEAL_NAME}: {exc}"
        _step.log(SCRIPT, f"GATE FAILED: {msg}")
        return _step.emit(SCRIPT, "failed", counts, warnings + [msg], artifacts, time.time() - t0)
    artifacts.append(str(seal_path))
    counts["sealed_files"] = len(manifest.get("files") or {})
    _step.log(SCRIPT, f"docs: sealed {counts['sealed_files']} deliverable(s) in {_step.SEAL_NAME} (source fingerprint {str(manifest.get('sourceFingerprint'))[:12]})")
    res = co.check(run_dir)
    out = run_dir / ".lorn" / "docs.json"
    _step.write_json(out, {**summary, "seal": {k: manifest.get(k) for k in ("schema", "generatorVersion", "sourceFingerprint", "ticker", "runDate")}, "check": res})
    artifacts.append(str(out))
    out_warnings = [f"{Path(str(f.get('path') or '')).name + ': ' if f.get('path') else ''}{f.get('message')}" for f in res.get("findings", []) if f.get("severity") == "Warning"]
    counts["check_criticals"] = res.get("critical", 0)
    counts["check_warnings"] = res.get("warning", 0)
    if res.get("status") != "pass":
        try:
            seal_path.unlink()
            _step.log(SCRIPT, f"docs: removed the new {_step.SEAL_NAME} because the final check failed")
        except OSError:
            pass
        _step.log(SCRIPT, f"GATE FAILED: check_outputs found {res.get('critical')} critical issue(s) after rendering:")
        for f in res.get("findings", []):
            if f.get("severity") == "Critical":
                _step.log(SCRIPT, f"  [Critical] {f.get('area')}: {f.get('message')}")
        crit_msgs = [f"{f.get('area')}: {f.get('message')}" for f in res.get("findings", []) if f.get("severity") == "Critical"]
        return _step.emit(SCRIPT, "failed", counts, warnings + crit_msgs, artifacts, time.time() - t0)
    _step.log(SCRIPT, f"docs: check_outputs PASS ({res.get('warning', 0)} warning(s)); {counts['rendered']} PDF(s), {total_pages} page(s)")
    for f in res.get("findings", []):
        if f.get("severity") == "Warning":
            _step.log(SCRIPT, f"  [Warning] {f.get('area')}: {f.get('message')}")
    return _step.emit(SCRIPT, "ok", counts, warnings + out_warnings, artifacts, time.time() - t0)


# =========================================================================== ship
SHIP_EXCLUDE_DIRS = {".lorn", "__pycache__", ".pytest_cache"}
SHIP_EXCLUDE_SUFFIXES = (".recalc.xlsx",)


def _bundle_files(run_dir: Path) -> list[Path]:
    out = []
    for p in sorted(run_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(run_dir)
        if any(part in SHIP_EXCLUDE_DIRS for part in rel.parts):
            continue
        if p.name.endswith(SHIP_EXCLUDE_SUFFIXES):
            continue
        out.append(p)
    return out


def cmd_ship(args, t0: float) -> int:
    run_dir = Path(args.run).resolve()
    try:
        analysis = _load_analysis(run_dir)
        ticker, date = _ticker_date(analysis)
    except BadInput as exc:
        _step.log(SCRIPT, f"ERROR: {exc}")
        return _step.emit(SCRIPT, "failed", {}, [str(exc)], [], time.time() - t0, exit_code=2)
    if args.to:
        dest = Path(args.to).expanduser().resolve()
    else:
        downloads = Path(os.environ.get("LORN_SHIP_DIR") or (Path.home() / "Downloads"))
        dest = (downloads / run_dir.name).resolve()
    # refuse obviously destructive destinations
    if dest == run_dir or run_dir in dest.parents or dest in run_dir.parents:
        msg = f"destination {dest} overlaps the run folder {run_dir}; choose a folder outside it"
        _step.log(SCRIPT, f"ERROR: {msg}")
        return _step.emit(SCRIPT, "failed", {}, [msg], [], time.time() - t0, exit_code=2)
    if dest.exists() and not dest.is_dir():
        msg = f"destination exists and is not a folder: {dest}"
        _step.log(SCRIPT, f"ERROR: {msg}")
        return _step.emit(SCRIPT, "failed", {}, [msg], [], time.time() - t0, exit_code=2)
    exists_nonempty = dest.is_dir() and any(dest.iterdir())
    files = _bundle_files(run_dir)
    total_bytes = sum(p.stat().st_size for p in files)
    if args.dry_run:
        _step.log(SCRIPT, f"ship: --dry-run would copy {len(files)} file(s), {total_bytes:,} bytes: {run_dir} -> {dest}")
        for p in files:
            _step.log(SCRIPT, f"  {p.relative_to(run_dir).as_posix()}")
        return _step.emit(SCRIPT, "ok", {"dry_run": 1, "files": len(files), "bytes": total_bytes, "copied": 0}, [], [], time.time() - t0)
    if exists_nonempty and not args.force:
        msg = f"destination already exists and is not empty: {dest} (pass --force to replace it)"
        _step.log(SCRIPT, f"ERROR: {msg}")
        return _step.emit(SCRIPT, "failed", {}, [msg], [], time.time() - t0, exit_code=2)

    if not files:
        msg = f"nothing to ship: {run_dir} has no files"
        _step.log(SCRIPT, f"ERROR: {msg}")
        return _step.emit(SCRIPT, "failed", {}, [msg], [], time.time() - t0, exit_code=2)
    t_c = time.time()
    try:
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True, exist_ok=True)
        for p in files:
            rel = p.relative_to(run_dir)
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)
    except OSError as exc:
        msg = f"copy to {dest} failed: {exc}"
        _step.log(SCRIPT, f"ERROR: {msg}")
        return _step.emit(SCRIPT, "failed", {}, [msg], [], time.time() - t0, exit_code=2)
    copy_secs = round(time.time() - t_c, 2)
    _step.log(SCRIPT, f"ship: copied {len(files)} file(s), {total_bytes:,} bytes in {copy_secs}s -> {dest}")

    # ---- re-run the checker on the COPY, not the original
    import check_outputs as co
    res = co.check(dest)
    counts = {"files": len(files), "bytes": total_bytes, "copied": len(files), "copy_seconds": copy_secs,
              "verified": 1 if res.get("status") == "pass" else 0, "check_criticals": res.get("critical", 0),
              "check_warnings": res.get("warning", 0)}
    summary = {"ticker": ticker, "from": str(run_dir), "to": str(dest), "files": len(files), "bytes": total_bytes,
               "check": res, "artifact": "ship"}
    out_path = run_dir / ".lorn" / "ship.json"
    artifacts = [str(dest)]
    try:
        _step.write_json(out_path, summary)
        artifacts.append(str(out_path))
    except OSError:
        pass
    if res.get("status") != "pass":
        _step.log(SCRIPT, f"GATE FAILED: check_outputs on the shipped copy found {res.get('critical')} critical issue(s):")
        for f in res.get("findings", []):
            if f.get("severity") == "Critical":
                _step.log(SCRIPT, f"  [Critical] {f.get('area')}: {f.get('message')}")
        crit = [f"{f.get('area')}: {f.get('message')}" for f in res.get("findings", []) if f.get("severity") == "Critical"]
        return _step.emit(SCRIPT, "failed", counts, crit, artifacts, time.time() - t0)
    _step.log(SCRIPT, f"ship: check_outputs on the copy PASS ({res.get('warning', 0)} warning(s)): {dest}")
    warns = [f"{f.get('area')}: {f.get('message')}" for f in res.get("findings", []) if f.get("severity") == "Warning"]
    return _step.emit(SCRIPT, "ok", counts, warns, artifacts, time.time() - t0)


# =========================================================================== CLI
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="pipeline.py",
        description="Batched, self-checking Lorn pipeline steps: build (build -> recalc -> validate, no auto-patch), "
                    "docs (text lint -> charts -> sequential PDF render -> page counts -> seal -> output check), "
                    "ship (copy bundle to Downloads and re-check the copy). Every subcommand prints one @@lorn-step marker line.",
    )
    sub = ap.add_subparsers(dest="command", required=True, metavar="{build,docs,ship}")

    b = sub.add_parser("build", help="build the model workbook, recalculate it and validate it against analysis.json (never edits analysis.json)")
    b.add_argument("run", help="run folder containing analysis.json and the Markdown reports")
    b.add_argument("--no-rebuild", action="store_true", help="reuse the existing Lorn_<T>_Model_*.xlsx instead of rebuilding it from analysis.json")
    b.add_argument("--timeout", type=int, default=240, help="LibreOffice timeout in seconds (default 240)")
    b.add_argument("--dry-run", action="store_true", help="report what would happen; write nothing")
    b.set_defaults(func=cmd_build)

    d = sub.add_parser("docs", help="text-lint the reports first, then build charts, render PDFs sequentially, check page counts, seal the bundle (bundle_manifest.json) and run the output checker")
    d.add_argument("run", help="run folder containing analysis.json and the Markdown reports")
    d.add_argument("--lint-only", action="store_true", help="stop after the text lint (no charts, no renders, no seal)")
    d.add_argument("--dry-run", action="store_true", help="run the text lint only; render and write nothing (no seal)")
    d.add_argument("--no-render", action="store_true", help="skip the PDF renders (charts and lint still run); no seal and no output check")
    d.add_argument("--timeout", type=int, default=90, help="per-PDF browser timeout in seconds (default 90)")
    d.add_argument("--browser", default=None, help="path to the Chrome/Edge executable (default: first found by render_pdf)")
    d.set_defaults(func=cmd_docs)

    s = sub.add_parser("ship", help="copy the bundle to ~/Downloads/<run folder> (or --to DEST) and re-run the output checker on the copy")
    s.add_argument("run", help="run folder to ship")
    s.add_argument("--to", default=None, metavar="DEST", help="destination folder for the bundle (default: <Downloads>/<run folder name>)")
    s.add_argument("--force", action="store_true", help="replace DEST if it already exists and is not empty")
    s.add_argument("--dry-run", action="store_true", help="list what would be copied; copy nothing")
    s.set_defaults(func=cmd_ship)
    return ap


def main(argv: list[str] | None = None) -> int:
    t0 = time.time()
    ap = build_parser()
    args = ap.parse_args(argv)
    return args.func(args, t0)


if __name__ == "__main__":
    raise SystemExit(main())
