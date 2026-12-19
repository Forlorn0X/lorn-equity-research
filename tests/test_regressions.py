"""Regression tests for the issues found in the final review before publishing.

Each test reproduces a bug that was fixed, so it fails again if the fix is undone.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from conftest import EXAMPLE, ROOT, SCRIPTS, run_script

sys.path.insert(0, str(SCRIPTS))
import check_outputs  # noqa: E402
import recalc  # noqa: E402
import render_pdf  # noqa: E402


def _analysis() -> dict:
    return json.loads((EXAMPLE / "analysis.json").read_text(encoding="utf-8"))


def _write(tmp_path: Path, data: dict) -> Path:
    p = tmp_path / "analysis.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


# ---------- validate_model: declared tie-outs must be enforced ----------

def test_validate_fails_when_declared_dcf_is_missing(tmp_path):
    a = _analysis()
    del a["valuation"]["perShare"]["dcf"]
    proc = run_script("validate_model.py", str(_write(tmp_path, a)), str(EXAMPLE / "Lorn_ACME_Model_20261218.xlsx"))
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "perShare.dcf" in proc.stdout + proc.stderr


def test_validate_handles_fewer_than_three_scenarios(tmp_path):
    a = _analysis()
    a["valuation"]["scenarios"] = a["valuation"]["scenarios"][:2]
    proc = run_script("validate_model.py", str(_write(tmp_path, a)), str(EXAMPLE / "Lorn_ACME_Model_20261218.xlsx"))
    out = proc.stdout + proc.stderr
    assert "Traceback" not in out, out
    assert proc.returncode != 0
    assert "Bull" in out


# ---------- check_outputs: null fields are findings, not crashes ----------

def test_check_outputs_reports_null_valuation_and_sources(tmp_path):
    run_dir = tmp_path / "run"
    shutil.copytree(EXAMPLE, run_dir)
    a = _analysis()
    a["valuation"] = None
    a["sources"] = None
    (run_dir / "analysis.json").write_text(json.dumps(a), encoding="utf-8")
    res = check_outputs.check(run_dir)  # must not raise
    assert res["status"] == "fail"


# ---------- recalc: calc cache stores file names, never absolute paths ----------

def test_calc_cache_has_no_absolute_paths(tmp_path):
    """Recalculate a copy of the shipped workbook and inspect the cache it writes."""
    xlsx = tmp_path / EXAMPLE.joinpath("Lorn_ACME_Model_20261218.xlsx").name
    shutil.copy2(EXAMPLE / "Lorn_ACME_Model_20261218.xlsx", xlsx)
    values = recalc.recalc(xlsx, timeout=240)
    assert values, "recalculation returned nothing"
    calc = json.loads((tmp_path / (xlsx.stem + ".calc.json")).read_text(encoding="utf-8"))
    for key in ("xlsx", "calc_json"):
        value = calc.get(key) or ""
        assert ":" not in value and "\\" not in value and "/" not in value, f"{key} leaks a path: {value!r}"
    assert calc["xlsx"].endswith(".xlsx")


# ---------- render_pdf: a stale PDF must never pass as this run's result ----------

def test_render_removes_stale_pdf_when_no_browser(tmp_path, monkeypatch):
    md = tmp_path / "Lorn_ACME_Test_2026-12-18.md"
    md.write_text((EXAMPLE / "Lorn_ACME_Plain_Brief_2026-12-18.md").read_text(encoding="utf-8"), encoding="utf-8")
    stale = tmp_path / "Lorn_ACME_Test_2026-12-18.pdf"
    stale.write_bytes((EXAMPLE / "Lorn_ACME_Plain_Brief_2026-12-18.pdf").read_bytes())
    monkeypatch.setattr(render_pdf, "_browsers", lambda: iter([]))
    res = render_pdf.render(md)
    assert res["status"] == "error"
    assert not stale.exists(), "the stale PDF survived a failed render"
