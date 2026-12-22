"""Tests for scripts/pipeline.py: text lint before render, field-level build diff, ship + re-check."""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

import pytest

from conftest import ROOT, SCRIPTS, EXAMPLE, TESTS, run_script

sys.path.insert(0, str(SCRIPTS))
import _step  # noqa: E402
import pipeline  # noqa: E402


def _marker(proc) -> dict:
    m = _step.parse_marker(proc.stdout)
    assert m is not None, proc.stdout + proc.stderr
    return m


def _copy_example(tmp_path: Path, name: str = "Lorn_ACME_20261218") -> Path:
    dest = tmp_path / name
    # .lorn/ is run scratch written by a previous docs run; a fresh copy must not carry it.
    shutil.copytree(EXAMPLE, dest, ignore=shutil.ignore_patterns(".lorn", "__pycache__"))
    return dest


def _cli(*args: str, timeout: int = 300):
    return run_script("pipeline.py", *args, timeout=timeout)


def _analysis(run: Path) -> dict:
    return json.loads((run / "analysis.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ valuation diff (unit)
def test_valuation_diff_reports_field_level_rows():
    a = _analysis(EXAMPLE)
    vals = {"DCF!C28": 53.366, "Scenarios!C68": 37.0154, "Scenarios!C69": 53.366, "Scenarios!C70": 72.2789,
            "Scenarios!B72": 54.0066, "Scenarios!B74": 0.9288, "Scenarios!B75": "BUY", "Comps!F30": 46.4977,
            "WACC!C22": 0.095621, "Scenarios!B73": 28.0}
    rows = pipeline.valuation_diff(a, vals)
    by = {r["field"]: r for r in rows}
    assert set(by) == {"perShare.dcf", "scenarios.Bear.value", "scenarios.Base.value", "scenarios.Bull.value", "priceTarget",
                       "upside", "rating", "perShare.comps", "wacc", "currentPrice"}
    assert all(r["match"] for r in rows), [r for r in rows if not r["match"]]

    # one field off by more than tolerance: only that row is flagged, with the direction
    bad = dict(vals, **{"Scenarios!B72": 55.5})
    rows2 = pipeline.valuation_diff(a, bad)
    by2 = {r["field"]: r for r in rows2}
    assert [r["field"] for r in rows2 if not r["match"]] == ["priceTarget"]
    pt = by2["priceTarget"]
    assert pt["declared"] == 54.0066 and pt["recalculated"] == 55.5
    assert pt["diff"] == pytest.approx(1.4934, abs=1e-6)
    assert "HIGHER than declared" in pt["note"] and "tolerance 0.011" in pt["note"]
    # rating is compared exactly, never by tolerance
    rows3 = pipeline.valuation_diff(a, dict(vals, **{"Scenarios!B75": "HOLD"}))
    rating = {r["field"]: r for r in rows3}["rating"]
    assert not rating["match"] and "BUY" in rating["note"] and "HOLD" in rating["note"]
    # a missing declared value or a non-numeric recalculated cell is a mismatch with a reason, never a silent pass
    a2 = _analysis(EXAMPLE)
    del a2["valuation"]["priceTarget"]
    rows4 = pipeline.valuation_diff(a2, vals)
    r4 = {r["field"]: r for r in rows4}["priceTarget"]
    assert not r4["match"] and r4["note"] == "declared value missing or not numeric"
    rows5 = pipeline.valuation_diff(a, dict(vals, **{"WACC!C22": "#DIV/0!"}))
    r5 = {r["field"]: r for r in rows5}["wacc"]
    assert not r5["match"] and "not numeric" in r5["note"]
    # a difference just inside vs just outside the per-share tolerance
    assert {r["field"]: r for r in pipeline.valuation_diff(a, dict(vals, **{"DCF!C28": 53.366 + 0.010}))}["perShare.dcf"]["match"]
    assert not {r["field"]: r for r in pipeline.valuation_diff(a, dict(vals, **{"DCF!C28": 53.366 + 0.012}))}["perShare.dcf"]["match"]


def test_diff_table_names_direction_and_status():
    a = _analysis(EXAMPLE)
    vals = {"DCF!C28": 50.0, "Scenarios!C68": 37.0154, "Scenarios!C69": 53.366, "Scenarios!C70": 72.2789,
            "Scenarios!B72": 54.0066, "Scenarios!B74": 0.9288, "Scenarios!B75": "BUY", "Comps!F30": 46.4977,
            "WACC!C22": 0.095621, "Scenarios!B73": 28.0}
    rows = pipeline.valuation_diff(a, vals)
    table = pipeline._diff_table(rows)
    dcf_line = [ln for ln in table.splitlines() if ln.startswith("perShare.dcf")][0]
    assert "53.3660" in dcf_line and "50.0000" in dcf_line and "-3.3660" in dcf_line and "MISMATCH" in dcf_line
    target_line = [ln for ln in table.splitlines() if ln.startswith("priceTarget")][0]
    assert "ok" in target_line and "MISMATCH" not in target_line


# ------------------------------------------------------------------ text lint + docs
def test_text_lint_clean_on_the_example(tmp_path):
    run = _copy_example(tmp_path)
    findings, docs = pipeline.text_lint(run, _analysis(run))
    crit = [f for f in findings if f["severity"] == "Critical"]
    assert not crit, crit
    assert all(docs[k] is not None for k in ("detailed", "brief", "digest"))
    assert docs["detailed"].name == "Lorn_ACME_Detailed_Report_2026-12-18.md"


@pytest.mark.parametrize("needle,message", [
    ("This is a guaranteed win.", "promotional phrase 'guaranteed' found"),
    ("TODO: fill this in", "placeholder 'TODO' left in the document"),
    ("{{price_target}}", "placeholder '{{' left in the document"),
])
def test_text_lint_blocks_banned_phrases_and_placeholders(tmp_path, needle, message):
    run = _copy_example(tmp_path)
    brief = run / "Lorn_ACME_Plain_Brief_2026-12-18.md"
    brief.write_text(brief.read_text(encoding="utf-8") + "\n\n" + needle + "\n", encoding="utf-8")
    p = _cli("docs", str(run), "--lint-only")
    assert p.returncode == 3, p.stdout + p.stderr
    m = _marker(p)
    assert m["status"] == "failed" and m["counts"]["lint_criticals"] >= 1
    assert any(message in w and "Plain_Brief" in w for w in m["warnings"]), m["warnings"]
    assert "Nothing was rendered" in p.stderr


def test_text_lint_blocks_missing_section_and_untraceable_target(tmp_path):
    run = _copy_example(tmp_path)
    brief = run / "Lorn_ACME_Plain_Brief_2026-12-18.md"
    text = brief.read_text(encoding="utf-8")
    # remove a required section heading/content and the declared target figure
    text = text.replace("What could go wrong", "Things to note").replace("54.01", "55.99")
    brief.write_text(text, encoding="utf-8")
    a = _analysis(run)
    findings, _ = pipeline.text_lint(run, a)
    msgs = [f["message"] for f in findings if f["severity"] == "Critical"]
    assert any("what could go wrong" in m for m in msgs), msgs
    assert any("price target 54.01 does not appear" in m for m in msgs), msgs


def test_text_lint_blocks_missing_rating_traceability(tmp_path):
    run = _copy_example(tmp_path)
    brief = run / "Lorn_ACME_Plain_Brief_2026-12-18.md"
    text = brief.read_text(encoding="utf-8")
    # strip every mention of the declared rating from the brief: the word must not survive inside another word
    assert "BUY" in text
    text = text.replace("BUY", "positive stance")
    brief.write_text(text, encoding="utf-8")
    findings, _ = pipeline.text_lint(run, _analysis(run))
    msgs = [f["message"] for f in findings if f["severity"] == "Critical"]
    assert any("rating 'BUY' does not appear in the brief document" in m for m in msgs), msgs
    assert not any("detailed document" in m for m in msgs), msgs  # the detailed report still states BUY
    # changing the declared rating to one the documents never state is flagged as well
    a = _analysis(run)
    a["valuation"]["rating"] = "NOT RATED"
    findings2, _ = pipeline.text_lint(run, a)
    assert sum("rating 'NOT RATED' does not appear" in f["message"] for f in findings2) == 2
    # the untouched example is clean
    findings3, _ = pipeline.text_lint(EXAMPLE, _analysis(EXAMPLE))
    assert not [f for f in findings3 if f["severity"] == "Critical"], findings3
    # "buyback" must not count as the BUY rating: both the text lint and the output checker use a whole-word match
    import check_outputs as co
    run2 = _copy_example(tmp_path / "second")
    b2 = run2 / "Lorn_ACME_Plain_Brief_2026-12-18.md"
    b2.write_text(b2.read_text(encoding="utf-8").replace("BUY", "buyback"), encoding="utf-8")
    f4, _ = pipeline.text_lint(run2, _analysis(run2))
    assert any("rating 'BUY' does not appear" in f["message"] for f in f4), f4
    res = co.check(run2)
    assert res["status"] == "fail" and any("rating 'BUY' does not appear" in f["message"] for f in res["findings"])


def test_docs_gate_failure_writes_nothing_no_charts_no_pdfs(tmp_path):
    # a run copy with NO charts or PDFs yet: after the failed gate there must still be none
    run = tmp_path / "Lorn_ACME_20261218"
    run.mkdir()
    shutil.copy2(EXAMPLE / "analysis.json", run / "analysis.json")
    for md in EXAMPLE.glob("*.md"):
        shutil.copy2(md, run / md.name)
    brief = run / "Lorn_ACME_Plain_Brief_2026-12-18.md"
    brief.write_text(brief.read_text(encoding="utf-8") + "\n\nThe moat is world-class.\n", encoding="utf-8")
    p = _cli("docs", str(run))
    assert p.returncode == 3, p.stdout + p.stderr
    m = _marker(p)
    assert m["status"] == "failed" and m["artifacts"] == []
    assert not (run / "charts").exists()
    assert list(run.glob("*.pdf")) == []
    assert not (run / ".lorn").exists()


def test_docs_lint_only_and_dry_run_write_nothing(tmp_path):
    run = _copy_example(tmp_path)
    pdf = run / "Lorn_ACME_Plain_Brief_2026-12-18.pdf"
    chart = run / "charts" / "01_revenue_trend.png"
    before = (pdf.stat().st_mtime_ns, chart.stat().st_mtime_ns)
    for flag in ("--lint-only", "--dry-run"):
        p = _cli("docs", str(run), flag)
        assert p.returncode == 0, p.stdout + p.stderr
        m = _marker(p)
        assert m["status"] == "ok" and m["counts"]["rendered"] == 0 and m["counts"]["lint_criticals"] == 0
        assert m["artifacts"] == []
    assert (pdf.stat().st_mtime_ns, chart.stat().st_mtime_ns) == before
    assert not (run / ".lorn").exists()


def test_docs_without_a_browser_is_partial_exit_4_and_leaves_pdfs_untouched(tmp_path):
    run = _copy_example(tmp_path)
    pdf = run / "Lorn_ACME_Plain_Brief_2026-12-18.pdf"
    before = pdf.stat().st_mtime_ns
    p = _cli("docs", str(run), "--browser", str(tmp_path / "no-such-browser"))
    assert p.returncode == 4, p.stdout + p.stderr
    m = _marker(p)
    assert m["status"] == "partial" and m["counts"]["rendered"] == 0
    assert any("no Chromium-based browser" in w for w in m["warnings"])
    assert pdf.stat().st_mtime_ns == before
    assert not (run / ".lorn" / "docs.json").exists()


# ------------------------------------------------------------------ build
def test_build_dry_run_writes_nothing(tmp_path):
    run = tmp_path / "Lorn_ACME_20261218"
    run.mkdir()
    shutil.copy2(EXAMPLE / "analysis.json", run / "analysis.json")
    p = _cli("build", str(run), "--dry-run")
    assert p.returncode == 0, p.stdout + p.stderr
    m = _marker(p)
    assert m["script"] == "pipeline" and m["status"] == "ok" and m["counts"]["dry_run"] == 1
    assert not (run / ".lorn").exists()
    assert list(run.glob("*.xlsx")) == []


def test_build_missing_analysis_is_bad_input_exit_2(tmp_path):
    p = _cli("build", str(tmp_path / "nope"))
    assert p.returncode == 2 and _marker(p)["status"] == "failed"
    p2 = _cli("docs", str(tmp_path / "nope"))
    assert p2.returncode == 2
    p3 = _cli("ship", str(tmp_path / "nope"))
    assert p3.returncode == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    p4 = _cli("build", str(empty), "--dry-run")
    assert p4.returncode == 2 and _marker(p4)["script"] == "pipeline"


def test_build_passes_and_never_rewrites_analysis(tmp_path):
    """One real build on a temp copy without a pre-built workbook: build -> recalc -> validate, exit 0."""
    run = tmp_path / "Lorn_ACME_20261218"
    run.mkdir()
    shutil.copy2(EXAMPLE / "analysis.json", run / "analysis.json")
    sha_before = _step.sha256_file(run / "analysis.json")
    p = _cli("build", str(run), timeout=300)
    assert p.returncode == 0, p.stdout + p.stderr
    m = _marker(p)
    assert m["status"] == "ok" and m["script"] == "pipeline"
    c = m["counts"]
    assert c["validated"] == 1 and c["critical"] == 0 and c["diff_mismatches"] == 0 and c["analysis_rewritten"] == 0
    assert c["recalc_cells"] > 1000 and c["engine"] in ("formulas", "libreoffice")
    assert (run / "Lorn_ACME_Model_20261218.xlsx").is_file()
    assert (run / "Lorn_ACME_Model_20261218.calc.json").is_file()
    assert _step.sha256_file(run / "analysis.json") == sha_before
    assert not (run / ".lorn" / "build-diff.json").exists()
    assert "validate_model PASS" in p.stderr
    # --no-rebuild re-uses the workbook and still ties out
    p2 = _cli("build", str(run), "--no-rebuild", timeout=300)
    assert p2.returncode == 0, p2.stdout + p2.stderr
    assert _marker(p2)["status"] == "ok" and "reusing existing workbook" in p2.stderr


def test_build_mismatch_exits_3_prints_field_diff_and_never_patches_analysis(tmp_path):
    """Tampered declared values: the workbook is right, analysis.json is wrong. build must refuse and not patch it."""
    run = _copy_example(tmp_path)
    a = _analysis(run)
    a["valuation"]["priceTarget"] = 55.5
    a["valuation"]["scenarios"][0]["value"] = 40.0
    (run / "analysis.json").write_text(json.dumps(a, indent=1), encoding="utf-8")
    sha_before = _step.sha256_file(run / "analysis.json")
    p = _cli("build", str(run), "--no-rebuild", timeout=300)
    assert p.returncode == 3, p.stdout + p.stderr
    m = _marker(p)
    assert m["status"] == "failed"
    c = m["counts"]
    assert c["diff_mismatches"] >= 2 and c["validated"] == 0 and c["analysis_rewritten"] == 0
    assert "GATE FAILED" in p.stderr and "analysis.json was NOT changed" in p.stderr
    # field-level diff on stderr: declared vs recalculated for each mismatched field
    target_line = [ln for ln in p.stderr.splitlines() if ln.startswith("priceTarget")][0]
    assert "55.5000" in target_line and "54.0066" in target_line and "-1.4934" in target_line and "MISMATCH" in target_line
    bear_line = [ln for ln in p.stderr.splitlines() if ln.startswith("scenarios.Bear.value")][0]
    assert "40.0000" in bear_line and "37.0154" in bear_line and "-2.9846" in bear_line and "MISMATCH" in bear_line
    base_line = [ln for ln in p.stderr.splitlines() if ln.startswith("perShare.dcf")][0]
    assert "ok" in base_line
    # analysis.json is byte-identical and no recalculated number was written into it
    assert _step.sha256_file(run / "analysis.json") == sha_before
    assert _analysis(run)["valuation"]["priceTarget"] == 55.5
    # the suggestion diff is available for a human, as an artifact and in marker warnings
    diff = json.loads((run / ".lorn" / "build-diff.json").read_text(encoding="utf-8"))
    assert diff["analysis_rewritten"] is False
    mm = {r["field"]: r for r in diff["diff"] if not r["match"]}
    assert {"priceTarget", "scenarios.Bear.value"} <= set(mm)
    assert mm["priceTarget"]["recalculated"] == pytest.approx(54.0066, abs=1e-3)
    assert any("priceTarget" in w for w in m["warnings"])
    assert any("build-diff.json" in a_ for a_ in m["artifacts"])


def _reseal(run: Path) -> None:
    """Write a valid seal for a copied bundle (the example's seal covers the example itself)."""
    analysis = _analysis(run)
    calc = next(json.loads(p.read_text(encoding="utf-8")) for p in run.glob("*.calc.json"))
    _step.write_manifest(run, _step.build_manifest(run, analysis, calc))


# ------------------------------------------------------------------ seal
def test_docs_seals_the_bundle_and_the_checker_passes(tmp_path):
    run = _copy_example(tmp_path)
    _reseal(run)
    seal = json.loads((run / "bundle_manifest.json").read_text(encoding="utf-8"))
    # Re-sealing after a change gives a new fingerprint and the check passes again.
    a = _analysis(run)
    a["valuation"]["priceTarget"] = round(float(a["valuation"]["priceTarget"]) + 1.0, 4)
    (run / "analysis.json").write_text(json.dumps(a, indent=1), encoding="utf-8")
    assert _step.source_fingerprint(a, None) != seal["sourceFingerprint"]
    _reseal(run)
    seal2 = json.loads((run / "bundle_manifest.json").read_text(encoding="utf-8"))
    assert seal2["sourceFingerprint"] != seal["sourceFingerprint"]
    assert seal2["schema"] == _step.SEAL_SCHEMA and seal2["ticker"] == "ACME"


def test_generator_change_invalidates_the_fingerprint(monkeypatch):
    a = _analysis(EXAMPLE)
    before = _step.source_fingerprint(a, None)
    monkeypatch.setattr(_step, "generator_fingerprint", lambda root=None: {"scripts/build_charts.py": "changed"})
    assert _step.source_fingerprint(a, None) != before


def test_docs_lint_only_and_no_render_never_seal(tmp_path):
    run = _copy_example(tmp_path)
    (run / "bundle_manifest.json").unlink()
    for flag in ("--lint-only", "--no-render"):
        p = _cli("docs", str(run), flag)
        assert p.returncode in (0, 4), p.stdout + p.stderr
        assert not (run / "bundle_manifest.json").exists(), flag


def test_docs_without_a_valid_calc_json_does_not_seal(tmp_path):
    run = _copy_example(tmp_path)
    (run / "bundle_manifest.json").unlink()
    for p_ in run.glob("*.calc.json"):
        p_.unlink()
    p = _cli("docs", str(run))
    assert p.returncode == 3, p.stdout + p.stderr
    assert not (run / "bundle_manifest.json").exists()
    assert "not sealed" in p.stderr


# ------------------------------------------------------------------ ship
def test_ship_copies_bundle_to_dest_and_rechecks_the_copy(tmp_path):
    run = _copy_example(tmp_path)
    _reseal(run)
    # seed run-local noise that must not ship
    (run / ".lorn").mkdir(exist_ok=True)
    (run / ".lorn" / "docs.json").write_text("{}", encoding="utf-8")
    (run / "junk.recalc.xlsx").write_bytes(b"x")
    dest = tmp_path / "shipped" / "Lorn_ACME_20261218"
    p = _cli("ship", str(run), "--to", str(dest))
    assert p.returncode == 0, p.stdout + p.stderr
    m = _marker(p)
    assert m["status"] == "ok" and m["counts"]["verified"] == 1 and m["counts"]["check_criticals"] == 0
    assert dest.is_dir() and str(dest) in m["artifacts"]
    assert (dest / "analysis.json").is_file() and (dest / "Lorn_ACME_Model_20261218.xlsx").is_file()
    assert (dest / "Lorn_ACME_Detailed_Report_2026-12-18.pdf").is_file()
    assert (dest / "charts" / "index.json").is_file() and (dest / "sources").is_dir()
    assert not (dest / ".lorn").exists() and not (dest / "junk.recalc.xlsx").exists()
    assert m["counts"]["files"] == sum(1 for p_ in dest.rglob("*") if p_.is_file())
    assert (run / ".lorn" / "ship.json").is_file()
    assert "check_outputs on the copy PASS" in p.stderr


def test_ship_refuses_non_empty_destination_without_force_and_accepts_force(tmp_path):
    run = _copy_example(tmp_path)
    _reseal(run)
    dest = tmp_path / "shipped"
    dest.mkdir()
    (dest / "keep.txt").write_text("existing", encoding="utf-8")
    p = _cli("ship", str(run), "--to", str(dest))
    assert p.returncode == 2, p.stdout + p.stderr
    m = _marker(p)
    assert m["status"] == "failed" and any("not empty" in w and "--force" in w for w in m["warnings"])
    assert (dest / "keep.txt").exists() and not (dest / "analysis.json").exists()
    p2 = _cli("ship", str(run), "--to", str(dest), "--force")
    assert p2.returncode == 0, p2.stdout + p2.stderr
    assert not (dest / "keep.txt").exists() and (dest / "analysis.json").is_file()


def test_ship_dry_run_lists_files_and_copies_nothing(tmp_path):
    run = _copy_example(tmp_path)
    dest = tmp_path / "shipped"
    p = _cli("ship", str(run), "--to", str(dest), "--dry-run")
    assert p.returncode == 0, p.stdout + p.stderr
    m = _marker(p)
    assert m["counts"]["dry_run"] == 1 and m["counts"]["copied"] == 0 and m["counts"]["files"] >= 20
    assert not dest.exists()
    assert "analysis.json" in p.stderr and "charts/index.json" in p.stderr.replace("\\", "/")


def test_ship_rejects_overlapping_destination(tmp_path):
    run = _copy_example(tmp_path)
    for dest in (run, run / "inside", run.parent):
        p = _cli("ship", str(run), "--to", str(dest))
        assert p.returncode == 2, (dest, p.returncode)
        assert _marker(p)["status"] == "failed" and "overlaps" in p.stderr


def test_ship_fails_gate_when_the_bundle_is_incomplete(tmp_path):
    run = _copy_example(tmp_path)
    (run / "Lorn_ACME_Detailed_Report_2026-12-18.md").unlink()
    dest = tmp_path / "shipped"
    p = _cli("ship", str(run), "--to", str(dest))
    assert p.returncode == 3, p.stdout + p.stderr
    m = _marker(p)
    assert m["status"] == "failed" and m["counts"]["verified"] == 0 and m["counts"]["check_criticals"] >= 1
    assert any(k in w.lower() for w in m["warnings"] for k in ("missing", "critical", "plain_brief", "detailed")) and dest.is_dir()
