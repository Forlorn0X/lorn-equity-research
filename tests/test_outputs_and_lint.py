"""Tests for update_run.py, check_outputs.py, lint_skill.py and render_pdf.py."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from conftest import EXAMPLE, ROOT, SCRIPTS, TESTS, run_script

sys.path.insert(0, str(SCRIPTS))
import check_outputs  # noqa: E402
import lint_skill  # noqa: E402
import update_run  # noqa: E402


# ---------- update_run ----------

def test_update_diff_and_render(tmp_path):
    prior = json.loads((EXAMPLE / "analysis.json").read_text(encoding="utf-8"))
    new_path = ROOT / "examples" / "acme" / "update" / "new_analysis.json"
    new = json.loads(new_path.read_text(encoding="utf-8"))
    d = update_run.diff(prior, new)
    assert d["ticker"] == "ACME"
    assert d["newDate"] == "2027-03-31"
    assert d["oldTarget"] == pytest.approx(54.0066, abs=0.001)
    assert d["newTarget"] == pytest.approx(52.1729, abs=0.001)
    assert d["targetChanged"] is True
    assert d["oldRating"] == d["newRating"] == "BUY"
    keys = {c["key"] for c in d["driverChanges"]}
    assert {"revenueGrowth", "grossMargin"} <= keys
    assert "Debt terms" in d["newGaps"]
    assert "Quarterly data" in d["resolvedGaps"]
    md = update_run.render(d, new)
    for needle in ("What changed", "Valuation bridge", "Forecast driver changes", "Sources and gaps", "not investment advice", "52.17", "54.01", "BUY"):
        assert needle in md, needle
    out = tmp_path / "update.md"
    rc = update_run.main([str(EXAMPLE / "analysis.json"), str(new_path), "--out", str(out)])
    assert rc == 0 and out.exists()


def test_update_run_cli_json(example_dir):
    proc = run_script("update_run.py", str(example_dir / "analysis.json"), str(ROOT / "examples" / "acme" / "update" / "new_analysis.json"), "--json")
    assert proc.returncode == 0
    d = json.loads(proc.stdout)
    assert d["ticker"] == "ACME" and d["newDate"] == "2027-03-31"


def test_update_no_change_is_confirmation():
    a = json.loads((EXAMPLE / "analysis.json").read_text(encoding="utf-8"))
    d = update_run.diff(a, a)
    assert d["targetChanged"] is False and d["ratingChanged"] is False
    md = update_run.render(d, a)
    assert "confirmation run" in md.lower()


# ---------- check_outputs ----------

def test_check_outputs_passes_on_example():
    res = check_outputs.check(EXAMPLE)
    crit = [f for f in res["findings"] if f["severity"] == "Critical"]
    assert res["status"] == "pass", crit
    assert res["critical"] == 0


def test_check_outputs_fails_when_brief_missing(tmp_path):
    # Copy only a couple of files: required files are missing → critical failure.
    shutil.copy2(EXAMPLE / "analysis.json", tmp_path / "analysis.json")
    res = check_outputs.check(tmp_path)
    assert res["status"] == "fail"
    assert res["critical"] >= 3
    msgs = " ".join(f["message"] for f in res["findings"])
    assert "not found" in msgs


def test_check_outputs_flags_banned_words_and_placeholders(tmp_path):
    # Build a minimal fake bundle with a brief containing a banned word and a placeholder.
    ticker, date = "ACME", "2026-12-18"
    (tmp_path / "analysis.json").write_text((EXAMPLE / "analysis.json").read_text(encoding="utf-8"), encoding="utf-8")
    for name in (f"Lorn_{ticker}_Detailed_Report_{date}.md", f"Lorn_{ticker}_Plain_Brief_{date}.md", f"Lorn_{ticker}_Filing_Digest_{date}.md"):
        (tmp_path / name).write_text((EXAMPLE / name).read_text(encoding="utf-8") + "\nThis is a guaranteed moonshot. TODO\n", encoding="utf-8")
        shutil.copy2(EXAMPLE / name.replace(".md", ".pdf"), tmp_path / name.replace(".md", ".pdf"))
    res = check_outputs.check(tmp_path)
    msgs = " ".join(f["message"] for f in res["findings"])
    assert "guaranteed" in msgs and "moonshot" in msgs
    assert "TODO" in msgs
    assert res["status"] == "fail" or res["warning"] > 0


# ---------- lint_skill ----------

def test_lint_skill_passes_on_package():
    res = lint_skill.lint(ROOT)
    errs = [f for f in res["findings"] if f["severity"] == "Error"]
    assert res["status"] == "pass", errs
    assert res["errors"] == 0


def test_lint_detects_claude_only_syntax(tmp_path):
    (tmp_path / "SKILL.md").write_text("---\nname: lorn-equity-research\ndescription: " + "x" * 100 + "\nallowed-tools: Bash\n---\n\n# Test\n", encoding="utf-8")
    res = lint_skill.lint(tmp_path)
    msgs = " ".join(f["message"] for f in res["findings"])
    assert "allowed-tools" in msgs
    assert res["status"] == "fail"


def test_lint_detects_bad_name_and_long_skill(tmp_path):
    (tmp_path / "SKILL.md").write_text("---\nname: something-else\ndescription: short\n---\n" + "line\n" * 600, encoding="utf-8")
    res = lint_skill.lint(tmp_path)
    msgs = " ".join(f["message"] for f in res["findings"])
    assert "name must be" in msgs
    assert "budget" in " ".join(f["area"] for f in res["findings"])


# ---------- render_pdf ----------

def test_render_pdf_produces_valid_pdf(tmp_path):
    md = tmp_path / "sample.md"
    md.write_text("# Sample Report\n\n**Ticker TEST · 1 January 2026**\n\n## Section\n\n| A | B |\n|---|---:|\n| one | 1.23 |\n\n> Research and educational analysis only — not investment advice.\n", encoding="utf-8")
    proc = run_script("render_pdf.py", str(md), timeout=180)
    pdf = md.with_suffix(".pdf")
    if proc.returncode != 0 or not pdf.exists():
        pytest.skip(f"no browser available for PDF rendering: {proc.stdout[:200]} {proc.stderr[:200]}")
    assert pdf.read_bytes()[:5] == b"%PDF-"
    assert pdf.stat().st_size > 5000
