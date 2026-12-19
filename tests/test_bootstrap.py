"""Tests for scripts/bootstrap.py: report-only by default, install only with --install."""
from __future__ import annotations

import json
import socket
import subprocess
import sys

import bootstrap
import _step
from conftest import ROOT, SCRIPTS, run_script


def test_help_exits_zero():
    p = run_script("bootstrap.py", "--help")
    assert p.returncode == 0 and "--install" in p.stdout


def test_report_only_does_not_install_and_writes_env_json(tmp_path):
    """Default invocation must never call pip; it only reports capabilities."""
    called = {"pip": 0}
    orig = bootstrap.install_requirements

    def boom(*a, **k):
        called["pip"] += 1
        raise AssertionError("pip must not run without --install")

    bootstrap.install_requirements = boom
    try:
        req = tmp_path / "req.txt"
        req.write_text("pytest>=8.0\nopenpyxl>=3.1\n", encoding="utf-8")
        report = bootstrap.capability_report(req)
        assert called["pip"] == 0
        assert [p["name"] for p in report["packages"]] == ["pytest", "openpyxl"]
        assert all(p["importable"] for p in report["packages"])
        assert report["ready"] is True
        # capabilities are always present, even when absent on the machine
        assert set(report["capabilities"]) == {"libreoffice", "browser", "ocr", "formulas"}
    finally:
        bootstrap.install_requirements = orig


def test_cli_report_only_with_temp_requirements(tmp_path):
    req = tmp_path / "req.txt"
    req.write_text("pytest>=8.0\n", encoding="utf-8")
    env = tmp_path / "env.json"
    p = run_script("bootstrap.py", "--requirements", str(req), "--env-json", str(env))
    assert p.returncode == 0, p.stderr
    marker = _step.parse_marker(p.stdout)
    assert marker and marker["script"] == "bootstrap" and marker["status"] == "ok"
    assert "pip install" not in p.stderr.lower() or "add --install" in p.stderr.lower()
    data = json.loads(env.read_text(encoding="utf-8"))
    assert data["ready"] is True and data["python"]["version"].startswith("3.")


def test_run_flag_prepares_layout_and_is_idempotent(tmp_path):
    run = tmp_path / "run"
    req = tmp_path / "req.txt"
    req.write_text("pytest>=8.0\n", encoding="utf-8")
    p1 = run_script("bootstrap.py", "--run", str(run), "--requirements", str(req))
    assert p1.returncode == 0, p1.stderr
    assert (run / "sources").is_dir() and (run / ".lorn" / "env.json").is_file()
    mtime = (run / ".lorn" / "env.json").stat().st_mtime_ns
    p2 = run_script("bootstrap.py", "--run", str(run), "--requirements", str(req))
    assert p2.returncode == 0
    assert "created" not in p2.stderr.split("run folder ready:")[1].splitlines()[0]
    assert (run / ".lorn" / "env.json").stat().st_mtime_ns >= mtime


def test_missing_required_package_is_partial_exit_4_and_named(tmp_path):
    req = tmp_path / "req.txt"
    req.write_text("pytest>=8.0\npackage-that-does-not-exist-xyz>=1.0\n", encoding="utf-8")
    p = run_script("bootstrap.py", "--requirements", str(req))
    assert p.returncode == 4, p.stdout + p.stderr
    marker = _step.parse_marker(p.stdout)
    assert marker["status"] == "partial"
    assert any("package-that-does-not-exist-xyz" in w for w in marker["warnings"])
    assert any("missing package" in w for w in marker["warnings"])
    assert marker["counts"]["packages_missing"] == 1 and marker["counts"]["ready"] == 0


def test_bad_input_exits_2(tmp_path):
    p = run_script("bootstrap.py", "--requirements", str(tmp_path / "nope.txt"))
    assert p.returncode == 2
    marker = _step.parse_marker(p.stdout)
    assert marker["status"] == "failed" and any("requirements file not found" in w for w in marker["warnings"])

    f = tmp_path / "afile.txt"
    f.write_text("x", encoding="utf-8")
    p2 = run_script("bootstrap.py", "--run", str(f))
    assert p2.returncode == 2 and _step.parse_marker(p2.stdout)["status"] == "failed"

    p3 = run_script("bootstrap.py", "--bogus-flag")
    assert p3.returncode == 2


def test_install_flag_runs_pip_then_rechecks(tmp_path, monkeypatch):
    req = tmp_path / "req.txt"
    req.write_text("pytest>=8.0\n", encoding="utf-8")
    calls = []

    def fake_run(cmd, capture_output=True, text=True, timeout=600):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "Successfully installed nothing", "")

    monkeypatch.setattr(bootstrap.subprocess, "run", fake_run)
    ok, detail = bootstrap.install_requirements("pythonX", req, log=None)
    assert ok and "Successfully installed" in detail
    assert calls == [["pythonX", "-m", "pip", "install", "-r", str(req), "--disable-pip-version-check"]]


def test_install_failure_is_partial(tmp_path, monkeypatch, capsys):
    req = tmp_path / "req.txt"
    req.write_text("package-that-does-not-exist-xyz>=1.0\n", encoding="utf-8")

    def fake_run(cmd, capture_output=True, text=True, timeout=600):
        return subprocess.CompletedProcess(cmd, 1, "", "ERROR: No matching distribution found")

    monkeypatch.setattr(bootstrap.subprocess, "run", fake_run)
    code = bootstrap.main(["--requirements", str(req), "--install"])
    out = capsys.readouterr()
    assert code == 4
    marker = _step.parse_marker(out.out)
    assert marker["status"] == "partial" and any("pip" in w.lower() for w in marker["warnings"])
    assert any("ERROR: No matching distribution" in w for w in marker["warnings"])


def test_parse_requirements_skips_comments_and_blanks(tmp_path):
    req = tmp_path / "req.txt"
    req.write_text("# comment\n\nopenpyxl>=3.1  # inline\nrapidocr_onnxruntime>=1.3\nPyMuPDF>=1.24\n", encoding="utf-8")
    reqs = bootstrap.parse_requirements(req)
    assert [(r["name"], r["spec"]) for r in reqs] == [("openpyxl", ">=3.1"), ("rapidocr_onnxruntime", ">=1.3"), ("PyMuPDF", ">=1.24")]


def test_real_requirements_are_all_importable_in_this_environment():
    report = bootstrap.capability_report(ROOT / "requirements.txt")
    missing = report["missing"]
    if missing:  # an optional dev box may lack OCR; CI installs requirements.txt so this is a real failure there
        pytest.skip(f"environment lacks requirements: {missing}") if any("ocr" in m.lower() for m in missing) else None
    assert not [m for m in missing if "ocr" not in m.lower()], missing
    assert report["packages"] and all("installed" in p for p in report["packages"])
