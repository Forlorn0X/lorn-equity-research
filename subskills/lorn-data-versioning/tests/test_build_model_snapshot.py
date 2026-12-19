"""Integration tests for build_model.py --snapshot and default-off compatibility.

These tests need the main skill (scripts/build_model.py and examples/acme). They
run in place from subskills/lorn-data-versioning/tests and, on this machine, from
the sibling copy ../lorn-data-versioning/tests; standalone installs skip.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
HELPER = HERE / "helpers" / "frozen_build.py"


def main_skill() -> Path | None:
    if ROOT.parent.name == "subskills":
        main = ROOT.parents[1]
    else:
        main = ROOT.parent / "lorn-equity-research"
    return main if (main / "scripts" / "build_model.py").is_file() else None


MAIN = main_skill()
EXAMPLE = (MAIN / "examples" / "acme" / "Lorn_ACME_20261218") if MAIN else None
BASELINE = (MAIN.parent / "lorn-equity-research.baseline-2026-12-20") if MAIN else None
XLSX_NAME = "Lorn_ACME_Model_20261218.xlsx"

pytestmark = pytest.mark.skipif(
    MAIN is None or EXAMPLE is None or not (EXAMPLE / "analysis.json").is_file(),
    reason="main skill (scripts/build_model.py and examples/acme) not present next to this sub-skill",
)


def run_py(script: Path, *args: object, cwd: Path | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(
        [sys.executable, str(script), *[str(a) for a in args]],
        cwd=str(cwd or ROOT), capture_output=True, text=True, timeout=300, env=env,
    )


def copy_analysis(out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    target = out / "analysis.json"
    shutil.copy2(EXAMPLE / "analysis.json", target)
    return target


def make_example_run(tmp_path: Path, name: str = "run") -> Path:
    run = tmp_path / name
    run.mkdir(parents=True)
    shutil.copy2(EXAMPLE / "analysis.json", run / "analysis.json")
    shutil.copytree(EXAMPLE / "sources", run / "sources")
    return run


def zip_members(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as zf:
        return {name: zf.read(name) for name in zf.namelist()}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


CORE_TIMESTAMP = re.compile(rb"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
CORE_MEMBER = "docProps/core.xml"
CURRENT_BUILDER = MAIN / "scripts" / "build_model.py" if MAIN else None
BASELINE_BUILDER = (BASELINE / "scripts" / "build_model.py") if BASELINE else None


class TestDefaultOutputUnchanged:
    def test_default_build_matches_baseline_byte_for_byte_with_frozen_clock(self, tmp_path):
        if BASELINE_BUILDER is None or not BASELINE_BUILDER.is_file():
            pytest.skip("baseline copy lorn-equity-research.baseline-2026-12-20 is not present")
        outputs = {}
        for label, builder in (("current", CURRENT_BUILDER), ("baseline", BASELINE_BUILDER)):
            out = tmp_path / label
            analysis = copy_analysis(out)
            proc = run_py(HELPER, builder, analysis, out)
            assert proc.returncode == 0, proc.stdout + proc.stderr
            assert proc.stdout.strip().splitlines() == [str(out / XLSX_NAME)]
            assert not (out / "snapshot.json").exists()
            assert not (out / "run.manifest.json").exists()
            outputs[label] = (out / XLSX_NAME).read_bytes()
        assert outputs["current"] == outputs["baseline"]

    def test_unfrozen_builds_differ_only_in_the_xlsx_save_timestamp(self, tmp_path):
        if BASELINE_BUILDER is None or not BASELINE_BUILDER.is_file():
            pytest.skip("baseline copy lorn-equity-research.baseline-2026-12-20 is not present")
        built = {}
        for label, builder in (("current", CURRENT_BUILDER), ("baseline", BASELINE_BUILDER)):
            out = tmp_path / label
            analysis = copy_analysis(out)
            proc = run_py(builder, analysis, "--out", out)
            assert proc.returncode == 0, proc.stdout + proc.stderr
            assert proc.stdout.strip().splitlines() == [str(out / XLSX_NAME)]
            assert sorted(p.name for p in out.iterdir()) == [XLSX_NAME, "analysis.json"]
            built[label] = zip_members(out / XLSX_NAME)
        assert list(built["current"]) == list(built["baseline"])
        for name in built["current"]:
            left, right = built["current"][name], built["baseline"][name]
            if name == CORE_MEMBER:
                assert CORE_TIMESTAMP.sub(b"<ts>", left) == CORE_TIMESTAMP.sub(b"<ts>", right)
            else:
                assert left == right, f"zip member differs from baseline: {name}"

    def test_build_creates_no_snapshot_artifacts_without_the_flag(self, tmp_path):
        out = tmp_path / "plain"
        analysis = copy_analysis(out)
        proc = run_py(CURRENT_BUILDER, analysis, "--out", out)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert [line for line in proc.stdout.splitlines() if line.strip()] == [str(out / XLSX_NAME)]
        assert sorted(p.name for p in out.iterdir()) == [XLSX_NAME, "analysis.json"]
        assert proc.stderr == ""

    def test_help_lists_snapshot_flag(self):
        proc = run_py(CURRENT_BUILDER, "--help")
        assert proc.returncode == 0
        assert "--snapshot" in proc.stdout and "manifest" in proc.stdout.lower()


class TestSnapshotFlag:
    def test_snapshot_flag_keeps_the_workbook_bytes_identical_to_a_default_build(self, tmp_path):
        default = tmp_path / "default"
        analysis = copy_analysis(default)
        proc_default = run_py(HELPER, CURRENT_BUILDER, analysis, default)
        assert proc_default.returncode == 0, proc_default.stdout + proc_default.stderr
        run = make_example_run(tmp_path, "with_snapshot")
        proc = run_py(HELPER, CURRENT_BUILDER, run / "analysis.json", run, "--snapshot")
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert (default / XLSX_NAME).read_bytes() == (run / XLSX_NAME).read_bytes()
        assert (run / "snapshot.json").is_file() and (run / "run.manifest.json").is_file()

    def test_snapshot_flag_writes_linked_snapshot_and_manifest_that_verify(self, tmp_path):
        run = make_example_run(tmp_path)
        proc = run_py(CURRENT_BUILDER, str(run / "analysis.json"), "--out", str(run), "--snapshot")
        assert proc.returncode == 0, proc.stdout + proc.stderr
        snap = json.loads((run / "snapshot.json").read_text(encoding="utf-8"))
        manifest = json.loads((run / "run.manifest.json").read_text(encoding="utf-8"))
        lines = proc.stdout.strip().splitlines()
        assert lines == [str(run / XLSX_NAME), f"snapshot_id: {snap['snapshot_id']}", "manifest: run.manifest.json"]

        # Independent snapshot run in a different --out file gives identical bytes.
        check = tmp_path / "recheck.json"
        p2 = run_py(SCRIPTS / "snapshot_inputs.py", run, "--out", check)
        assert p2.returncode == 0, p2.stderr
        assert check.read_bytes() == (run / "snapshot.json").read_bytes()

        assert snap["schema"] == "lorn.snapshot/1" and snap["file_count"] >= 3
        paths = [entry["path"] for entry in snap["files"]]
        assert paths[0] == "analysis.json"
        assert all(p.startswith("sources/") for p in paths[1:])
        assert len(paths[1:]) == sum(1 for p in (run / "sources").rglob("*") if p.is_file())
        for entry in snap["files"]:
            data = (run / entry["path"]).read_bytes()
            assert entry["sha256"] == sha(data) and entry["size_bytes"] == len(data)

        assert manifest["schema"] == "lorn.run-manifest/1"
        assert manifest["snapshot_id"] == snap["snapshot_id"]
        assert manifest["snapshot_file"] == "snapshot.json"
        assert manifest["snapshot_file_sha256"] == sha((run / "snapshot.json").read_bytes())
        assert [entry["path"] for entry in manifest["outputs"]] == [XLSX_NAME, "analysis.json"]
        for entry in manifest["outputs"]:
            data = (run / entry["path"]).read_bytes()
            assert entry["sha256"] == sha(data) and entry["size_bytes"] == len(data)
        assert not any(p.startswith("sources/") for p in (e["path"] for e in manifest["outputs"]))

        verify = run_py(SCRIPTS / "run_manifest.py", "--verify", run / "run.manifest.json")
        assert verify.returncode == 0, verify.stdout + verify.stderr
        assert verify.stdout.startswith("OK: 2 outputs verified, snapshot link ok (")
        assert snap["snapshot_id"] in verify.stdout

    def test_tampered_output_after_snapshot_build_is_caught_then_rebuild_refreshes(self, tmp_path):
        run = make_example_run(tmp_path)
        build = run_py(CURRENT_BUILDER, str(run / "analysis.json"), "--out", str(run), "--snapshot")
        assert build.returncode == 0, build.stderr
        manifest_before = (run / "run.manifest.json").read_bytes()
        xlsx = run / XLSX_NAME
        xlsx.write_bytes(xlsx.read_bytes() + b"\x00")
        verify = run_py(SCRIPTS / "run_manifest.py", "--verify", run / "run.manifest.json")
        assert verify.returncode == 1
        assert verify.stdout.startswith("DRIFT: 1 changed\n")
        assert f"changed  {XLSX_NAME}" in verify.stdout
        assert (run / "run.manifest.json").read_bytes() == manifest_before

        rebuilt = run_py(CURRENT_BUILDER, str(run / "analysis.json"), "--out", str(run), "--snapshot")
        assert rebuilt.returncode == 0, rebuilt.stdout + rebuilt.stderr
        assert run_py(SCRIPTS / "run_manifest.py", "--verify", run / "run.manifest.json").returncode == 0

    def test_snapshot_flag_refuses_a_run_folder_without_sources(self, tmp_path):
        out = tmp_path / "out"
        analysis = copy_analysis(out)
        proc = run_py(CURRENT_BUILDER, analysis, "--out", out, "--snapshot")
        assert proc.returncode == 3
        assert "--snapshot failed" in proc.stderr and "sources/" in proc.stderr
        assert (out / XLSX_NAME).is_file()
        assert not (out / "snapshot.json").exists() and not (out / "run.manifest.json").exists()

    def test_snapshot_flag_refuses_when_analysis_is_not_in_the_out_folder(self, tmp_path):
        source_run = make_example_run(tmp_path, "elsewhere")
        out = tmp_path / "out"
        out.mkdir()
        shutil.copytree(EXAMPLE / "sources", out / "sources")
        proc = run_py(CURRENT_BUILDER, str(source_run / "analysis.json"), "--out", str(out), "--snapshot")
        assert proc.returncode == 3
        assert "--snapshot needs --out to be the folder that holds analysis.json and sources/" in proc.stderr
        assert not (out / "snapshot.json").exists() and not (out / "run.manifest.json").exists()

    def test_snapshot_flag_reports_missing_subskill_scripts(self, tmp_path):
        isolated = tmp_path / "isolated" / "scripts"
        isolated.mkdir(parents=True)
        copied_builder = isolated / "build_model.py"
        shutil.copy2(CURRENT_BUILDER, copied_builder)
        run = make_example_run(tmp_path)
        proc = run_py(copied_builder, str(run / "analysis.json"), "--out", str(run), "--snapshot")
        assert proc.returncode == 2
        assert "subskills/lorn-data-versioning/scripts" in proc.stderr
        assert (run / XLSX_NAME).is_file()
        assert not (run / "snapshot.json").exists() and not (run / "run.manifest.json").exists()
