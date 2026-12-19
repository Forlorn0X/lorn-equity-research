"""Tests for scripts/explore.py: DCF parity gate, assumption grid, solver."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from conftest import ROOT, SCRIPTS, EXAMPLE, run_script

sys.path.insert(0, str(SCRIPTS))
import _step  # noqa: E402
import explore  # noqa: E402

NVDA_RUN = Path(r"C:\Users\picol\Downloads\Lorn_NVDA_2026-12-19")


def _example_copy(tmp_path: Path) -> Path:
    """ACME example with its workbook + calc cache: the parity gate runs without recalculation."""
    run = tmp_path / "Lorn_ACME_20261218"
    shutil.copytree(EXAMPLE, run)
    return run


def _cli(*args: str) -> "subprocess.CompletedProcess":
    return run_script("explore.py", *args)


def _marker(proc) -> dict:
    m = _step.parse_marker(proc.stdout)
    assert m is not None, proc.stdout + proc.stderr
    return m


# ------------------------------------------------------------------ parity gate on the example
def test_example_parity_passes_and_reports_the_case(tmp_path):
    run = _example_copy(tmp_path)
    out = tmp_path / "explore.json"
    p = _cli("--run", str(run), "--json-out", str(out))
    assert p.returncode == 0, p.stdout + p.stderr
    m = _marker(p)
    assert m["script"] == "explore" and m["status"] == "ok"
    assert m["counts"]["parity_checks"] == 9
    assert m["counts"]["parity_max_diff"] <= explore.TOL_PARITY
    assert m["artifacts"] == [str(out)]
    res = json.loads(out.read_text(encoding="utf-8"))
    cur = res["current"]
    assert cur["wacc"] == pytest.approx(0.09562054074931334, abs=1e-9)
    assert cur["dcfPerShare"] == pytest.approx(53.365997906636586, abs=1e-6)
    assert cur["bear"] == pytest.approx(37.015377948131274, abs=1e-6)
    assert cur["base"] == pytest.approx(53.365997906636586, abs=1e-6)
    assert cur["bull"] == pytest.approx(72.27887649716867, abs=1e-6)
    assert cur["priceTarget"] == pytest.approx(54.006562564643275, abs=1e-6)
    assert cur["upside"] == pytest.approx(0.928805805880117, abs=1e-9)
    assert cur["rating"] == "BUY" and cur["currentPrice"] == 28.0
    assert res["declaredDcfDiff"] == pytest.approx(0.0, abs=1e-4)
    par = res["parity"]
    assert par["status"] == "pass" and par["recalculatedNow"] is False
    cells = {r["cell"]: r for r in par["rows"]}
    assert set(cells) == {"WACC!C22", "DCF!C28", "Scenarios!C68", "Scenarios!C69", "Scenarios!C70", "Scenarios!B72",
                          "DCF!E37", "DCF!E46", "DCF!E55"}
    assert all(r["ok"] and r["diff"] <= 0.01 for r in par["rows"])
    assert any("PASS" in line for line in p.stderr.splitlines())


def test_parity_failure_exits_3_prints_the_diff_and_writes_no_artifact(tmp_path):
    run = _example_copy(tmp_path)
    calc = run / "Lorn_ACME_Model_20261218.calc.json"
    data = json.loads(calc.read_text(encoding="utf-8"))
    data["values"]["Scenarios!B72"] = 60.0      # 6 dollars off the declared target
    data["values"]["Scenarios!C70"] = 80.0      # bull case off too
    calc.write_text(json.dumps(data), encoding="utf-8")
    out = tmp_path / "explore.json"
    p = _cli("--run", str(run), "--json-out", str(out), "--grid", "beta=1.0,1.2")
    assert p.returncode == 3, p.stdout + p.stderr
    m = _marker(p)
    assert m["status"] == "failed" and m["contract"] == "lorn.step/1"
    assert "parity gate failed" in m["warnings"]
    assert m["artifacts"] == [] and not out.exists(), "a failed gate must not write outputs"
    # the failing cells are named with their diff; passing cells are not flagged
    assert "Scenarios!B72" in p.stderr and "NO" in p.stderr
    assert "Scenarios!C70" in p.stderr
    line = [ln for ln in p.stderr.splitlines() if "Scenarios!B72" in ln][-1]
    assert "60.0000" in line and "54.0066" in line
    assert "GATE FAILED" in p.stderr
    # worst per-share diff: the bull case is 80 vs 72.2789; the target is 60 vs 54.0066
    assert m["counts"]["parity_max_diff"] == pytest.approx(80.0 - 72.27887649716867, abs=1e-5)


def test_parity_tolerance_is_one_cent_not_ten(tmp_path):
    run = _example_copy(tmp_path)
    calc = run / "Lorn_ACME_Model_20261218.calc.json"
    data = json.loads(calc.read_text(encoding="utf-8"))
    data["values"]["DCF!C28"] += 0.0105          # just over a cent
    calc.write_text(json.dumps(data), encoding="utf-8")
    p = _cli("--run", str(run), "--quiet")
    assert p.returncode == 3, p.stdout + p.stderr
    assert _marker(p)["status"] == "failed"
    # under a cent passes
    data["values"]["DCF!C28"] -= 0.009
    calc.write_text(json.dumps(data), encoding="utf-8")
    p2 = _cli("--run", str(run), "--quiet")
    assert p2.returncode == 0, p2.stdout + p2.stderr


def test_missing_calc_triggers_recalculation_then_passes(tmp_path):
    """No calc cache next to the workbook: explore.py recalculates it once (pure-Python engine here)."""
    run = tmp_path / "run"
    run.mkdir()
    shutil.copy2(EXAMPLE / "analysis.json", run / "analysis.json")
    shutil.copy2(EXAMPLE / "Lorn_ACME_Model_20261218.xlsx", run / "Lorn_ACME_Model_20261218.xlsx")
    out = tmp_path / "r.json"
    p = run_script("explore.py", "--run", str(run), "--json-out", str(out), "--quiet", timeout=300)
    assert p.returncode == 0, p.stdout + p.stderr
    res = json.loads(out.read_text(encoding="utf-8"))
    assert res["parity"]["status"] == "pass" and res["parity"]["recalculatedNow"] is True
    assert res["parity"]["calc_json"] == str(run / "Lorn_ACME_Model_20261218.calc.json")
    assert (run / "Lorn_ACME_Model_20261218.calc.json").is_file()


def test_no_workbook_means_bad_input_not_a_silent_skip(tmp_path):
    run = _example_copy(tmp_path)
    (run / "Lorn_ACME_Model_20261218.xlsx").unlink()
    p = _cli("--run", str(run), "--quiet")
    # no workbook to compare: the case is still computed and the marker says parity was skipped
    assert p.returncode == 0, p.stdout + p.stderr
    m = _marker(p)
    assert any("no workbook found" in w for w in m["warnings"]) and "parity_checks" not in m["counts"]
    # an explicit --workbook that does not exist is bad input
    p2 = _cli("--run", str(run), "--workbook", str(tmp_path / "nope.xlsx"))
    assert p2.returncode == 2
    assert _marker(p2)["status"] == "failed"
    # --analysis without a sibling workbook is bad input unless --no-parity is explicit
    bad = tmp_path / "analysis_only"
    bad.mkdir()
    shutil.copy2(EXAMPLE / "analysis.json", bad / "analysis.json")
    p4 = _cli("--analysis", str(bad / "analysis.json"))
    assert p4.returncode == 2 and "no workbook next to" in p4.stderr
    p5 = _cli("--analysis", str(bad / "analysis.json"), "--no-parity", "--quiet")
    assert p5.returncode == 0, p5.stdout + p5.stderr
    assert _marker(p5)["status"] == "ok"


def test_missing_assumption_is_bad_input_and_never_defaulted(tmp_path):
    run = _example_copy(tmp_path)
    a = json.loads((run / "analysis.json").read_text(encoding="utf-8"))
    del a["assumptions"]["waccInputs"]["erp"]
    (run / "analysis.json").write_text(json.dumps(a), encoding="utf-8")
    p = _cli("--run", str(run), "--no-parity")
    assert p.returncode == 2, p.stdout + p.stderr
    m = _marker(p)
    assert m["status"] == "failed" and any("waccInputs.erp" in w for w in m["warnings"])
    # a scenario delta block with a missing field is also refused, not zero-filled
    a2 = json.loads((EXAMPLE / "analysis.json").read_text(encoding="utf-8"))
    del a2["valuation"]["scenarioDeltas"]["Bull"]["exitMultiple"]
    with pytest.raises(explore.BadInput):
        explore.Inputs(a2)
    # a driver list of the wrong length is refused
    a3 = json.loads((EXAMPLE / "analysis.json").read_text(encoding="utf-8"))
    a3["assumptions"]["drivers"]["revenueGrowth"] = [0.05, 0.04]
    with pytest.raises(explore.BadInput):
        explore.Inputs(a3)


def test_bad_flags_and_keys_exit_2(tmp_path):
    run = _example_copy(tmp_path)
    cases = [
        ("--run", str(tmp_path / "missing")),
        ("--run", str(run), "--grid", "noSuchKey=1,2"),
        ("--run", str(run), "--grid", "beta"),
        ("--run", str(run), "--grid", "beta=1,abc"),
        ("--run", str(run), "--grid", "beta=[1,2,3]"),
        ("--run", str(run), "--grid", "revenueGrowth=[0.1,0.1,0.1,0.1,0.1],0.2"),
        ("--run", str(run), "--grid", "beta=1,2", "--grid", "waccInputs.beta=1,2"),
        ("--run", str(run), "--solve", "noSuchKey"),
        ("--run", str(run), "--solve", "beta", "--solve-value", "0"),
        ("--run", str(run), "--solve", "exitWeight"),
        ("--run", str(run), "--grid", "beta=1,2,3,4,5,6,7", "--grid", "erp=0.04,0.05", "--grid", "riskFree=0.04,0.05", "--grid", "growthRate=0.02,0.03", "--grid", "exitMultiple=9,10", "--grid", "grossMargin=0.4,0.5", "--grid", "sgaPctRev=0.1,0.2"),
    ]
    for args in cases:
        p = _cli(*args, "--no-parity", "--quiet")
        assert p.returncode == 2, (args, p.returncode, p.stdout[-300:], p.stderr[-300:])
        m = _marker(p)
        assert m["status"] == "failed" and m["contract"] == "lorn.step/1", args


# ------------------------------------------------------------------ grid
def test_beta_grid_is_monotonic_and_matches_the_case_at_base_beta(tmp_path):
    run = _example_copy(tmp_path)
    out = tmp_path / "grid.json"
    p = _cli("--run", str(run), "--grid", "beta=0.8,1.1,1.4", "--json-out", str(out), "--quiet")
    assert p.returncode == 0, p.stdout + p.stderr
    m = _marker(p)
    assert m["counts"]["grid_points"] == 3
    rows = json.loads(out.read_text(encoding="utf-8"))["grid"]
    assert [r["set"]["beta"] for r in rows] == [0.8, 1.1, 1.4]
    assert [r["dcf"] for r in rows] == sorted([r["dcf"] for r in rows], reverse=True), "higher beta -> higher WACC -> lower DCF"
    assert [r["wacc"] for r in rows] == sorted([r["wacc"] for r in rows])
    assert rows[1]["wacc"] == pytest.approx(0.09562054074931334, abs=1e-9)
    assert rows[1]["dcf"] == pytest.approx(53.365997906636586, abs=1e-6)
    assert rows[1]["target"] == pytest.approx(54.006562564643275, abs=1e-6)
    for r in rows:
        assert {"set", "wacc", "dcf", "bear", "base", "bull", "target", "upside", "rating"} <= set(r)
        assert r["bear"] < r["dcf"] < r["bull"]
        # rating follows the stated thresholds on the row's own numbers
        assert r["rating"] == ("BUY" if r["upside"] >= 0.15 else "SELL" if r["upside"] <= -0.10 else "HOLD")


def test_exit_multiple_grid_and_two_axis_cartesian_product(tmp_path):
    run = _example_copy(tmp_path)
    out = tmp_path / "grid2.json"
    p = _cli("--run", str(run), "--grid", "exitMultiple=8,10,12", "--grid", "grossMargin=0.415,0.43", "--json-out", str(out), "--quiet")
    assert p.returncode == 0, p.stdout + p.stderr
    rows = json.loads(out.read_text(encoding="utf-8"))["grid"]
    assert len(rows) == 6
    assert [(r["set"]["exitMultiple"], r["set"]["grossMargin"]) for r in rows] == [
        (8, 0.415), (8, 0.43), (10, 0.415), (10, 0.43), (12, 0.415), (12, 0.43)]
    # more exit multiple -> higher terminal value -> higher DCF ; higher gross margin -> higher DCF
    by = {(r["set"]["exitMultiple"], r["set"]["grossMargin"]): r["dcf"] for r in rows}
    assert by[(8, 0.415)] < by[(10, 0.415)] < by[(12, 0.415)]
    assert by[(10, 0.415)] < by[(10, 0.43)]
    # the base point (exit 10, gross margin at the model's first forecast year 41.5% applied to all five years)
    assert by[(10, 0.415)] == pytest.approx(49.19298878480607, abs=1e-4)
    assert by[(10, 0.43)] == pytest.approx(53.918815648021784, abs=1e-4)  # flat 43% is close to the model's rising 41.5% -> 43% margin path


def test_grid_scalar_applies_to_all_five_years_and_paths_are_supported(tmp_path):
    run = _example_copy(tmp_path)
    a = json.loads((EXAMPLE / "analysis.json").read_text(encoding="utf-8"))
    base_g = a["assumptions"]["drivers"]["revenueGrowth"]
    assert len(base_g) == 5
    out = tmp_path / "g.json"
    # a path equal to the model's own growth path must reproduce the base case exactly
    path = "[" + ",".join(str(x) for x in base_g) + "]"
    p = _cli("--run", str(run), "--grid", f"revenueGrowth={path}", "--json-out", str(out), "--quiet")
    assert p.returncode == 0, p.stdout + p.stderr
    rows = json.loads(out.read_text(encoding="utf-8"))["grid"]
    assert rows[0]["set"]["revenueGrowth"] == base_g
    assert rows[0]["dcf"] == pytest.approx(53.365997906636586, abs=1e-6)
    # the same growth applied uniformly to all five years is a different (higher) value here
    p2 = _cli("--run", str(run), "--grid", f"revenueGrowth={base_g[0]}", "--json-out", str(out), "--quiet")
    assert p2.returncode == 0, p2.stdout + p2.stderr
    assert json.loads(out.read_text(encoding="utf-8"))["grid"][0]["dcf"] > 53.365997906636586
    # terminal growth and risk-free keys resolve to their sections
    assert explore.resolve_key("terminalGrowth") == ("terminal", "growthRate")
    assert explore.resolve_key("rf") == ("waccInputs", "riskFree")
    p3 = _cli("--run", str(run), "--grid", "terminalGrowth=0.02,0.03", "--grid", "riskFree=0.04,0.05", "--quiet")
    assert p3.returncode == 0, p3.stdout + p3.stderr
    assert _marker(p3)["counts"]["grid_points"] == 4
    # paths-only series, semicolon separated
    p4 = _cli("--run", str(run), "--grid", "revenueGrowth=[0.08,0.07,0.06,0.05,0.04];[0.10,0.08,0.06,0.05,0.04]", "--quiet")
    assert p4.returncode == 0, p4.stdout + p4.stderr
    assert _marker(p4)["counts"]["grid_points"] == 2


# ------------------------------------------------------------------ solver
def test_solver_exit_multiple_for_a_50_dollar_value(tmp_path):
    run = _example_copy(tmp_path)
    out = tmp_path / "solve.json"
    p = _cli("--run", str(run), "--solve", "exitMultiple", "--solve-value", "50", "--json-out", str(out))
    assert p.returncode == 0, p.stdout + p.stderr
    m = _marker(p)
    assert m["counts"]["solve_status"] == "solved"
    assert m["counts"]["solve_solution"] == pytest.approx(8.575661, abs=1e-5)
    sol = json.loads(out.read_text(encoding="utf-8"))["solve"]
    assert sol["key"] == "exitMultiple" and sol["mode"] == "base"
    assert sol["solution"] == pytest.approx(8.575661296272301, abs=1e-6)
    assert sol["checkValue"] == pytest.approx(50.0, abs=1e-8)
    assert abs(sol["residual"]) < 1e-8
    assert sol["weightedTargetAtSolution"] == pytest.approx(50.6341, abs=1e-3)
    assert sol["upsideAtSolution"] == pytest.approx(0.80836, abs=1e-4)
    assert sol["ratingAtSolution"] == "BUY"
    assert "8.5757x" in p.stderr and "50.0000" in p.stderr


def test_solver_defaults_to_the_share_price_and_reproduces_the_base_case(tmp_path):
    run = _example_copy(tmp_path)
    out = tmp_path / "solve_beta.json"
    # the beta that makes the Base DCF equal the current price (28.0) is far above the base 1.1
    p = _cli("--run", str(run), "--solve", "beta", "--json-out", str(out), "--quiet")
    assert p.returncode == 0, p.stdout + p.stderr
    sol = json.loads(out.read_text(encoding="utf-8"))["solve"]
    assert sol["targetValue"] == 28.0 and sol["status"] == "solved"
    assert sol["solution"] > 1.1 and sol["checkValue"] == pytest.approx(28.0, abs=1e-7)
    # solving for the base value itself returns the base input unchanged
    p2 = _cli("--run", str(run), "--solve", "beta", "--solve-value", "53.365997906636586", "--json-out", str(out), "--quiet")
    assert p2.returncode == 0, p2.stdout + p2.stderr
    sol2 = json.loads(out.read_text(encoding="utf-8"))["solve"]
    assert sol2["solution"] == pytest.approx(1.1, abs=1e-9)
    # the solved input really reproduces the target through a grid evaluation
    p3 = _cli("--run", str(run), "--grid", f"beta={sol['solution']}", "--json-out", str(out), "--quiet")
    assert p3.returncode == 0, p3.stdout + p3.stderr
    assert json.loads(out.read_text(encoding="utf-8"))["grid"][0]["dcf"] == pytest.approx(28.0, abs=1e-6)


def test_solver_on_the_weighted_target_mode(tmp_path):
    run = _example_copy(tmp_path)
    out = tmp_path / "solve_target.json"
    p = _cli("--run", str(run), "--solve", "exitMultiple", "--solve-target", "target", "--solve-value", "50", "--json-out", str(out))
    assert p.returncode == 0, p.stdout + p.stderr
    sol = json.loads(out.read_text(encoding="utf-8"))["solve"]
    assert sol["mode"] == "target" and sol["status"] == "solved"
    assert sol["checkValue"] == pytest.approx(50.0, abs=1e-7)
    assert sol["solution"] < 10.0  # the target is below the base DCF, so the exit multiple needed is lower than 10x
    assert "weightedTargetAtSolution" not in sol
    assert "exitMultiple = " in p.stderr and "probability-weighted target" in p.stderr


def test_solver_reports_no_solution_with_a_warning_when_the_value_never_crosses(tmp_path):
    run = _example_copy(tmp_path)
    out = tmp_path / "solve_none.json"
    # a gross margin of at most 99% can never produce a $100,000 per-share value
    p = _cli("--run", str(run), "--solve", "grossMargin", "--solve-value", "100000", "--json-out", str(out), "--quiet")
    assert p.returncode == 0, p.stdout + p.stderr
    m = _marker(p)
    assert m["status"] == "ok" and m["counts"]["solve_status"] == "no_solution"
    assert any("no_solution" in w for w in m["warnings"])
    sol = json.loads(out.read_text(encoding="utf-8"))["solve"]
    assert sol["status"] == "no_solution" and "solution" not in sol
    assert "never crosses" in sol["note"] and "$" not in sol["note"]


def test_driver_solve_applies_uniformly_and_reports_the_unit(tmp_path):
    run = _example_copy(tmp_path)
    out = tmp_path / "solve_driver.json"
    p = _cli("--run", str(run), "--solve", "grossMargin", "--solve-value", "60", "--json-out", str(out))
    assert p.returncode == 0, p.stdout + p.stderr
    sol = json.loads(out.read_text(encoding="utf-8"))["solve"]
    assert sol["status"] == "solved" and sol["appliedAs"] == "uniform across all five forecast years"
    assert 0.44 < sol["solution"] < 0.46 and sol["checkValue"] == pytest.approx(60.0, abs=1e-6)
    # check by grid: a uniform gross margin at the solved level reproduces $60
    p2 = _cli("--run", str(run), "--grid", f"grossMargin={sol['solution']}", "--json-out", str(out), "--quiet")
    assert json.loads(out.read_text(encoding="utf-8"))["grid"][0]["dcf"] == pytest.approx(60.0, abs=1e-5)


# ------------------------------------------------------------------ real NVDA regression (read-only on a temp copy)
@pytest.mark.skipif(not (NVDA_RUN / "analysis.json").is_file(), reason="local NVDA regression run not present on this machine")
def test_nvda_regression_parity_grid_and_solver_on_a_temp_copy(tmp_path):
    run = tmp_path / "Lorn_NVDA_2026-12-19"
    run.mkdir()
    for name in ("analysis.json", "Lorn_NVDA_Model_20261219.xlsx", "Lorn_NVDA_Model_20261219.calc.json"):
        shutil.copy2(NVDA_RUN / name, run / name)
    out = tmp_path / "nvda.json"
    p = run_script("explore.py", "--run", str(run), "--grid", "beta=1.8,2.1,2.36,2.6",
                   "--solve", "beta", "--solve-value", "141.22", "--json-out", str(out), "--quiet")
    assert p.returncode == 0, p.stdout + p.stderr
    m = _marker(p)
    assert m["counts"]["parity_checks"] == 9 and m["counts"]["parity_max_diff"] <= 0.01
    res = json.loads(out.read_text(encoding="utf-8"))
    cur = res["current"]
    assert cur["dcfPerShare"] == pytest.approx(177.00288093382673, abs=1e-4)
    assert cur["bear"] == pytest.approx(107.50251616565163, abs=1e-3)
    assert cur["bull"] == pytest.approx(280.22821927271053, abs=1e-3)
    assert cur["priceTarget"] == pytest.approx(176.79783917115094, abs=1e-3)
    assert cur["wacc"] == pytest.approx(0.16792034099574385, abs=1e-7)
    assert cur["currentPrice"] == 141.22 and cur["rating"] == "BUY"
    grid = res["grid"]
    assert [round(r["dcf"], 2) for r in grid] == [208.58, 190.42, 177.00, 166.10]
    sol = res["solve"]
    assert sol["status"] == "solved" and sol["checkValue"] == pytest.approx(141.22, abs=1e-5)
    assert sol["solution"] == pytest.approx(3.268206, abs=2e-3) or sol["solution"] > 2.6
    assert not (NVDA_RUN / "explore.json").exists()  # never writes into the real run
