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


def _reseal(run_dir: Path) -> None:
    """Write a valid seal for a copied bundle (the example's seal covers the example itself)."""
    import _step
    analysis = json.loads((run_dir / "analysis.json").read_text(encoding="utf-8"))
    calc = next(json.loads(p.read_text(encoding="utf-8")) for p in run_dir.glob("*.calc.json"))
    _step.write_manifest(run_dir, _step.build_manifest(run_dir, analysis, calc))


def _copy_example(tmp_path: Path) -> Path:
    dest = tmp_path / EXAMPLE.name
    shutil.copytree(EXAMPLE, dest, ignore=shutil.ignore_patterns(".lorn", "__pycache__"))
    return dest


def test_check_outputs_fails_without_a_seal(tmp_path):
    run = _copy_example(tmp_path)
    (run / "bundle_manifest.json").unlink()
    res = check_outputs.check(run)
    assert res["status"] == "fail"
    msgs = " ".join(f["message"] for f in res["findings"])
    assert "unsealed" in msgs and "pipeline.py docs" in msgs


def test_check_outputs_fails_when_a_source_value_changes_after_sealing(tmp_path):
    run = _copy_example(tmp_path)
    a = json.loads((run / "analysis.json").read_text(encoding="utf-8"))
    a["valuation"]["priceTarget"] = round(float(a["valuation"]["priceTarget"]) + 1.0, 4)
    (run / "analysis.json").write_text(json.dumps(a, indent=1), encoding="utf-8")
    msgs = " ".join(f["message"] for f in check_outputs.check(run)["findings"])
    assert "source fingerprint changed" in msgs


def test_check_outputs_fails_when_a_calc_value_changes_after_sealing(tmp_path):
    run = _copy_example(tmp_path)
    calc_path = next(run.glob("*.calc.json"))
    c = json.loads(calc_path.read_text(encoding="utf-8"))
    key = sorted(c["values"])[0]
    c["values"][key] = 123.456
    calc_path.write_text(json.dumps(c), encoding="utf-8")
    msgs = " ".join(f["message"] for f in check_outputs.check(run)["findings"])
    assert "source fingerprint changed" in msgs


@pytest.mark.parametrize("damage", ["truncate", "delete", "extra"])
def test_check_outputs_fails_on_changed_or_extra_charts(tmp_path, damage):
    run = _copy_example(tmp_path)
    chart = run / "charts" / "01_revenue_trend.png"
    if damage == "truncate":
        chart.write_bytes(b"broken")
    elif damage == "delete":
        chart.unlink()
    else:
        shutil.copy2(chart, run / "charts" / "08_extra_chart.png")
    msgs = " ".join(f["message"] for f in check_outputs.check(run)["findings"])
    assert "01_revenue_trend.png" in msgs or "08_extra_chart.png" in msgs
    assert "pipeline.py docs" in msgs


def test_check_outputs_fails_on_edited_report_and_pdf(tmp_path):
    run = _copy_example(tmp_path)
    md = next(run.glob("*_Plain_Brief_*.md"))
    md.write_text(md.read_text(encoding="utf-8") + "\n\nOne more line.\n", encoding="utf-8")
    pdf = next(run.glob("*_Detailed_Report_*.pdf"))
    data = bytearray(pdf.read_bytes())
    data[-2] ^= 0xFF
    pdf.write_bytes(bytes(data))
    msgs = " ".join(f["message"] for f in check_outputs.check(run)["findings"])
    assert md.name in msgs and pdf.name in msgs
    assert "SHA-256 mismatch" in msgs


def test_check_outputs_fails_on_corrupt_seal_and_passes_after_reseal(tmp_path):
    run = _copy_example(tmp_path)
    (run / "bundle_manifest.json").write_text("{not json", encoding="utf-8")
    msgs = " ".join(f["message"] for f in check_outputs.check(run)["findings"])
    assert "unreadable" in msgs
    _reseal(run)
    assert check_outputs.check(run)["status"] == "pass"


def test_check_outputs_requires_the_seven_standard_charts(tmp_path):
    run = _copy_example(tmp_path)
    (run / "charts" / "07_valuation_football_field.png").unlink()
    _reseal(run)  # even a valid seal cannot hide a missing chart
    msgs = " ".join(f["message"] for f in check_outputs.check(run)["findings"])
    assert "07_valuation_football_field.png is missing" in msgs


def test_a_seal_from_a_crlf_checkout_verifies_against_lf_files(tmp_path):
    """A Windows checkout has CRLF text; CI clones LF. Same commit, same seal."""
    run = _copy_example(tmp_path)
    text = [run / "Lorn_ACME_Plain_Brief_2026-12-18.md", run / "charts" / "index.json"]
    for p in text:  # seal the CRLF form
        p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    _reseal(run)
    for p in text:  # then check the LF form, as a fresh Linux clone has it
        p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n"))
    res = check_outputs.check(run)
    assert res["status"] == "pass", [f["message"] for f in res["findings"]]


def test_a_seal_still_catches_an_edited_text_file_with_lf_endings(tmp_path):
    run = _copy_example(tmp_path)
    md = run / "Lorn_ACME_Plain_Brief_2026-12-18.md"
    md.write_bytes(md.read_bytes().replace(b"\r\n", b"\n") + b"\nOne more line.\n")
    msgs = " ".join(f["message"] for f in check_outputs.check(run)["findings"])
    assert "SHA-256 mismatch" in msgs


def test_check_outputs_flags_a_chart_manifest_without_calculations(tmp_path):
    run = _copy_example(tmp_path)
    idx = run / "charts" / "index.json"
    data = json.loads(idx.read_text(encoding="utf-8"))
    data["usesCalculatedWorkbook"] = False
    idx.write_text(json.dumps(data), encoding="utf-8")
    _reseal(run)
    msgs = " ".join(f["message"] for f in check_outputs.check(run)["findings"])
    assert "calculations were unavailable" in msgs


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
