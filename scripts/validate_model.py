#!/usr/bin/env python3
"""Validate a Lorn Equity Research workbook against the model spec and analysis.json.

Two layers:
  Structural  — tabs, headers, formulas everywhere in forecast columns, blue input
                cells with source comments, no stray constants.
  Recalculated — Checks tab all TRUE, zero error cells, and the recalculated
                valuation (DCF value, scenario values, price target, rating, comps
                cross-check) agrees with the valuation block in analysis.json.

Severity: Critical fails the run (exit 1); Warning and Info are reported only.

Usage:
    python validate_model.py analysis.json model.xlsx [--calc-json PATH] [--json] [--out report.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import recalc as recalc_mod  # noqa: E402

REQUIRED_SHEETS = ["Cover", "Assumptions", "Revenue", "IS", "BS", "CF", "WACC", "DCF", "Comps", "Scenarios", "Checks", "Charts"]
BLUE = "0000CC"
FORECAST_STATEMENT_SHEETS = ["Revenue", "IS", "CF", "BS"]
CHECK_ROWS = list(range(6, 27))
ERROR_PREFIXES = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!")


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def validate(analysis_path: Path, xlsx_path: Path, calc_json: Path | None = None, rerun: bool = False) -> dict:
    from openpyxl import load_workbook

    findings: list[dict] = []

    def add(sev: str, area: str, msg: str, locator: str = ""):
        findings.append({"severity": sev, "area": area, "message": msg, "locator": locator})

    analysis = json.loads(Path(analysis_path).read_text(encoding="utf-8"))
    xlsx_path = Path(xlsx_path)
    if not xlsx_path.exists():
        add("Critical", "files", f"Workbook not found: {xlsx_path}")
        return _finish(findings, None, None, None)
    wb = load_workbook(xlsx_path, data_only=False)

    # ---------- structural ----------
    if wb.sheetnames != REQUIRED_SHEETS:
        add("Critical", "structure", f"Sheet tabs/order mismatch. Expected {REQUIRED_SHEETS}, found {wb.sheetnames}")
    hist = analysis["history"]

    def _yr(x):
        s_ = str(x or "").upper().replace(" ", "")
        return s_[2:] if s_.startswith("FY") and len(s_) > 2 and s_[2].isdigit() else s_

    expected_years = list(hist["periods"]) + list(hist["forecastYears"])
    for name in ("Revenue", "IS", "CF", "BS", "DCF"):
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        if name == "DCF":
            got = [ws.cell(row=4, column=c).value for c in range(6, 11)]
            if [_yr(x) for x in got] != [_yr(x) for x in hist["forecastYears"]]:
                add("Critical", "headers", f"DCF row 4 forecast headers should be {hist['forecastYears']}, found {got}")
        else:
            got = [ws.cell(row=4, column=c).value for c in range(3, 11)]
            if [_yr(x) for x in got] != [_yr(x) for x in expected_years]:
                add("Critical", "headers", f"{name}!C4:J4 should be {expected_years}, found {got}")

    # Forecast columns: every populated numeric cell must be a formula (no hard-coded outputs).
    for name in FORECAST_STATEMENT_SHEETS + ["DCF"]:
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        hard = []
        n_formula = 0
        for row in ws.iter_rows(min_col=6, max_col=10):
            for c in row:
                v = c.value
                if isinstance(v, str) and v.startswith("="):
                    n_formula += 1
                elif _num(v) or isinstance(v, bool):
                    hard.append(f"{c.coordinate}={v!r}")
        if hard:
            add("Critical", "formulas", f"{name}: {len(hard)} hard-coded value(s) in forecast columns F:J (forecasts must be formulas): {', '.join(hard[:8])}", name)
        if n_formula < 20:
            add("Warning", "formulas", f"{name}: only {n_formula} formulas found in forecast columns F:J", name)

    # Assumptions: drivers blue + commented; terminal values and thresholds blue + commented.
    if "Assumptions" in wb.sheetnames:
        ws = wb["Assumptions"]
        for r in list(range(7, 22)) + [24, 25, 26, 27, 31, 32]:
            for col in "CDEFGHIJ":
                c = ws[f"{col}{r}"]
                if not _num(c.value) and not isinstance(c.value, str):
                    continue
                if c.font is None or (c.font.color is None or c.font.color.rgb is None or not str(c.font.color.rgb).endswith(BLUE)):
                    add("Warning", "input-style", f"Assumptions!{col}{r} is an input but not styled blue", f"Assumptions!{col}{r}")
                if c.comment is None:
                    add("Critical", "provenance", f"Assumptions!{col}{r} has no source comment", f"Assumptions!{col}{r}")
    for sheet, rng in (("WACC", ["C6", "C7", "C8", "C10", "C13", "C14"]), ("Revenue", [f"{c}{r}" for c in "CDE" for r in (7, 8, 9, 15)]),
                       ("IS", [f"{c}{r}" for c in "CDE" for r in (23,)])):
        if sheet not in wb.sheetnames:
            continue
        ws = wb[sheet]
        for coord in rng:
            c = ws[coord]
            if _num(c.value) and c.comment is None:
                add("Warning", "provenance", f"{sheet}!{coord} is a hard-coded input without a source comment", f"{sheet}!{coord}")
    if "Cover" in wb.sheetnames:
        cover_text = " ".join(str(c.value) for row in wb["Cover"].iter_rows() for c in row if c.value is not None)
        if "not investment advice" not in cover_text.lower():
            add("Warning", "disclaimer", "Cover does not contain the 'not investment advice' disclaimer")

    # ---------- recalculated ----------
    calc = None
    if calc_json and Path(calc_json).exists() and not rerun:
        calc = recalc_mod.load_calc(Path(calc_json))
    if calc is None or calc.get("status") != "ok":
        if xlsx_path.exists():
            calc = recalc_mod.recalc(xlsx_path, Path(calc_json) if calc_json else None)
    if not calc or calc.get("status") != "ok" or not calc.get("recalculated"):
        add("Critical", "recalc", f"Workbook could not be recalculated ({calc.get('reason') or calc.get('error') if calc else 'no result'}); declared valuation is unverified.")
        return _finish(findings, analysis, None, None)
    if calc.get("error_cells"):
        add("Critical", "errors", f"{len(calc['error_cells'])} error cells: {', '.join(calc['error_cells'][:12])}")
    v = calc["values"]

    # Checks tab
    if "Checks" in wb.sheetnames:
        ws = wb["Checks"]
        for r in CHECK_ROWS:
            val = v.get(f"Checks!B{r}")
            if val is True:
                continue
            label = ws[f"A{r}"].value
            if val is None or (isinstance(val, str) and val.startswith("#")):
                add("Critical", "checks", f"Check row {r} did not evaluate: {label} -> {val!r}", f"Checks!B{r}")
            else:
                add("Critical", "checks", f"Check FAILED: {label} -> {val!r}", f"Checks!B{r}")
        if v.get("Checks!B5") is not True:
            add("Critical", "checks", f"Master check Checks!B5 is not TRUE (value: {v.get('Checks!B5')!r})", "Checks!B5")

    # Valuation tie-out against analysis.json
    val_block = analysis.get("valuation", {})
    tol_ps = 0.011
    dcf_v = v.get("DCF!C28")
    dcf_decl = val_block.get("perShare", {}).get("dcf")
    if not _num(dcf_v):
        add("Critical", "valuation", f"DCF!C28 is not numeric: {dcf_v!r}")
    elif not _num(dcf_decl):
        add("Critical", "valuation", f"analysis.json valuation.perShare.dcf is missing or not numeric: {dcf_decl!r}")
    elif abs(dcf_v - dcf_decl) > tol_ps:
        add("Critical", "valuation", f"DCF base value {dcf_v:.4f} != analysis.json valuation.perShare.dcf {dcf_decl}")
    scenarios = val_block.get("scenarios") or []
    if len(scenarios) != 3:
        add("Critical", "valuation", f"analysis.json valuation.scenarios must have Bear, Base and Bull, found {len(scenarios)}")
    for idx, roi, sname in ((0, "Scenarios!C68", "Bear"), (1, "Scenarios!C69", "Base"), (2, "Scenarios!C70", "Bull")):
        got = v.get(roi)
        declared = scenarios[idx].get("value") if idx < len(scenarios) else None
        if not _num(got):
            add("Critical", "valuation", f"{roi} ({sname}) is not numeric: {got!r}")
        elif not _num(declared):
            add("Critical", "valuation", f"analysis.json {sname} scenario value is missing or not numeric: {declared!r}")
        elif abs(got - declared) > tol_ps:
            add("Critical", "valuation", f"{roi} ({sname}) = {got:.4f} != analysis.json scenario value {declared}")
    pt = v.get("Scenarios!B72")
    if not _num(pt):
        add("Critical", "valuation", f"Scenarios!B72 (price target) is not numeric: {pt!r}")
    else:
        if val_block.get("priceTarget") is not None and abs(pt - val_block["priceTarget"]) > tol_ps:
            add("Critical", "valuation", f"Price target {pt:.4f} != analysis.json valuation.priceTarget {val_block['priceTarget']}")
        cur = v.get("Scenarios!B73")
        if _num(cur) and cur > 0:
            up = pt / cur - 1
            if val_block.get("upside") is not None and abs(up - val_block["upside"]) > 0.001:
                add("Warning", "valuation", f"Upside {up:.4%} differs from analysis.json {val_block['upside']:.4%}")
    rating = v.get("Scenarios!B75")
    if rating != val_block.get("rating"):
        add("Critical", "valuation", f"Workbook rating {rating!r} != analysis.json rating {val_block.get('rating')!r}")
    comps_v = v.get("Comps!F30")
    if not _num(comps_v):
        add("Critical", "valuation", f"Comps!F30 is not numeric: {comps_v!r}")
    elif val_block.get("perShare", {}).get("comps") is not None and abs(comps_v - val_block["perShare"]["comps"]) > tol_ps:
        add("Critical", "valuation", f"Comps implied value {comps_v:.4f} != analysis.json valuation.perShare.comps {val_block['perShare']['comps']}")
    wacc_v = v.get("WACC!C22")
    if not _num(wacc_v) or not (0 < wacc_v < 1):
        add("Critical", "valuation", f"WACC!C22 out of range: {wacc_v!r}")
    elif val_block.get("wacc") is not None and abs(wacc_v - val_block["wacc"]) > 0.0005:
        add("Warning", "valuation", f"Recalculated WACC {wacc_v:.4%} differs from analysis.json {val_block['wacc']:.4%}")

    aligned = {
        "dcfPerShare": dcf_v, "bear": v.get("Scenarios!C68"), "base": v.get("Scenarios!C69"), "bull": v.get("Scenarios!C70"),
        "priceTarget": pt, "upside": v.get("Scenarios!B74"), "rating": rating, "compsPerShare": comps_v, "wacc": wacc_v,
        "currentPrice": v.get("Scenarios!B73"), "gridCentres": [v.get("DCF!E37"), v.get("DCF!E46"), v.get("DCF!E55")],
    }
    return _finish(findings, analysis, calc, aligned)


def _finish(findings: list[dict], analysis, calc, aligned) -> dict:
    counts = {"Critical": 0, "Warning": 0, "Info": 0}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    return {
        "status": "pass" if counts["Critical"] == 0 else "fail",
        "critical": counts["Critical"], "warnings": counts["Warning"], "infos": counts["Info"],
        "findings": findings,
        "ticker": (analysis or {}).get("company", {}).get("ticker"),
        "recalc": {k: calc.get(k) for k in ("engine", "engine_version", "status", "recalculated", "cell_count", "error_cells", "calc_json")} if calc else None,
        "aligned": aligned,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate a Lorn Equity Research Excel model.")
    ap.add_argument("analysis", help="path to analysis.json")
    ap.add_argument("xlsx", help="path to the model workbook")
    ap.add_argument("--calc-json", default=None, help="path to cached calculation JSON (default: next to workbook)")
    ap.add_argument("--rerun", action="store_true", help="ignore cached calc JSON and recalculate")
    ap.add_argument("--json", action="store_true", help="print JSON to stdout")
    ap.add_argument("--out", default=None, help="also write the report JSON to this path")
    args = ap.parse_args(argv)
    res = validate(Path(args.analysis), Path(args.xlsx), Path(args.calc_json) if args.calc_json else None, args.rerun)
    if args.out:
        Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
    else:
        print(f"[validate] {res['status'].upper()}: {res['critical']} critical, {res['warnings']} warnings, {res['infos']} info")
        for f in res["findings"]:
            print(f"  [{f['severity']}] {f['area']}: {f['message']}" + (f" ({f['locator']})" if f["locator"] else ""))
        if res.get("aligned"):
            a = res["aligned"]
            print(f"  Recalculated: target {a['priceTarget']:.2f}, rating {a['rating']}, scenarios Bear/Base/Bull {a['bear']:.2f}/{a['base']:.2f}/{a['bull']:.2f}, comps {a['compsPerShare']:.2f}, WACC {a['wacc']:.2%}")
    return 0 if res["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
