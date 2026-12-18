"""Tests for the model pipeline: build → recalc → validate, plus a deliberately broken copy."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from openpyxl import load_workbook

from conftest import ROOT, SCRIPTS, run_script

sys.path.insert(0, str(SCRIPTS))


EXPECTED_SHEETS = ["Cover", "Assumptions", "Revenue", "IS", "BS", "CF", "WACC", "DCF", "Comps", "Scenarios", "Checks", "Charts"]


def test_built_workbook_structure(built_run):
    wb = load_workbook(built_run["xlsx"], data_only=False)
    assert wb.sheetnames == EXPECTED_SHEETS
    # Forecast cells are formulas, not constants.
    for sheet, col in (("IS", "F"), ("BS", "F"), ("CF", "F"), ("DCF", "F"), ("Revenue", "F")):
        ws = wb[sheet]
        formulas = sum(1 for row in range(6, 40) if isinstance(ws[f"{col}{row}"].value, str) and ws[f"{col}{row}"].value.startswith("="))
        assert formulas >= 3, f"{sheet}!{col} has too few formulas ({formulas})"
    dcf = wb["DCF"]
    for addr in ("E37", "E46", "E55"):
        assert isinstance(dcf[addr].value, str) and dcf[addr].value.startswith("="), addr
    assert wb["Checks"]["B5"].value and "AND" in str(wb["Checks"]["B5"].value)


def test_recalc_succeeds_without_error_cells(built_run):
    calc = built_run["calc"]
    assert calc.get("recalculated") is True, calc.get("status")
    assert calc.get("status") == "ok"
    assert not calc.get("error_cells"), calc.get("error_cells")[:5]


def test_validate_model_passes_on_fresh_build(built_run):
    proc = run_script("validate_model.py", str(built_run["analysis"]), str(built_run["xlsx"]), "--json")
    res = json.loads(proc.stdout)
    assert proc.returncode == 0, res.get("findings")
    assert res["status"] == "pass"
    assert not [f for f in res["findings"] if f["severity"] == "Critical"]


def test_recalculated_values_tie_to_analysis(built_run, example_analysis):
    vals = built_run["calc"]["values"]
    v = example_analysis["valuation"]
    assert abs(vals["DCF!C28"] - v["perShare"]["dcf"]) < 0.01
    assert abs(vals["Scenarios!B72"] - v["priceTarget"]) < 0.01
    assert vals["Scenarios!B75"] == v["rating"]
    assert vals["Checks!B5"] is True
    # The three sensitivity grid centres equal the base DCF value.
    for addr in ("DCF!E37", "DCF!E46", "DCF!E55"):
        assert abs(vals[addr] - vals["DCF!C28"]) < 0.01, addr
    # WACC +100 bp lowers value; the grid's centre column (g at base) ties to the WACC grid maths.
    assert vals["DCF!E39"] < vals["DCF!E37"] < vals["DCF!E35"]
    assert abs(vals["DCF!E39"] - vals["DCF!E48"]) < 0.01  # both hold g at base and exit multiple at base


def test_validator_fails_on_broken_calc(tmp_path, built_run, example_analysis):
    """A deliberately corrupted calculation cache (failed check + wrong target) must be rejected."""
    xlsx = tmp_path / built_run["xlsx"].name
    shutil.copy2(built_run["xlsx"], xlsx)
    calc = json.loads(json.dumps(built_run["calc"]))
    calc["values"]["Checks!B5"] = False
    calc["values"]["Scenarios!B72"] = 99.99
    calc["values"]["DCF!C28"] = 99.99
    bad = tmp_path / "corrupted.calc.json"
    bad.write_text(json.dumps(calc), encoding="utf-8")
    proc = run_script("validate_model.py", str(built_run["analysis"]), str(xlsx), "--calc-json", str(bad), "--json")
    res = json.loads(proc.stdout)
    assert proc.returncode == 1
    assert res["status"] == "fail"
    msgs = " | ".join(f["message"] for f in res["findings"] if f["severity"] == "Critical")
    assert "Checks" in msgs or "check" in msgs.lower()
    assert "target" in msgs.lower() or "priceTarget" in msgs or "DCF" in msgs


def test_validator_recalculates_when_cache_missing(tmp_path, built_run):
    """With no cached calc JSON the validator recalculates the workbook itself before judging it."""
    xlsx = tmp_path / built_run["xlsx"].name
    shutil.copy2(built_run["xlsx"], xlsx)
    proc = run_script("validate_model.py", str(built_run["analysis"]), str(xlsx), "--json")
    res = json.loads(proc.stdout)
    assert res["recalc"], "validator should report a recalculation"
    assert res["recalc"]["recalculated"] is True
    assert proc.returncode == 0, [f for f in res["findings"] if f["severity"] == "Critical"]
    assert res["status"] == "pass"
