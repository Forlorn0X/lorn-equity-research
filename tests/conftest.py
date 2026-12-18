"""Shared pytest fixtures for the Lorn Equity Research test suite."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
TESTS = ROOT / "tests"
EXAMPLE = ROOT / "examples" / "acme" / "Lorn_ACME_20261218"
FIXTURE_PDF = TESTS / "fixtures" / "filings" / "sample_idx_filing.pdf"

for p in (str(ROOT), str(SCRIPTS), str(TESTS)):
    if p not in sys.path:
        sys.path.insert(0, p)


def run_script(name: str, *args: str, timeout: int = 300) -> subprocess.CompletedProcess:
    """Run a script in scripts/ with the current Python interpreter."""
    cmd = [sys.executable, str(SCRIPTS / name), *[str(a) for a in args]]
    return subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout)


@pytest.fixture(scope="session")
def root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def example_dir() -> Path:
    return EXAMPLE


@pytest.fixture(scope="session")
def example_analysis(example_dir: Path) -> dict:
    return json.loads((example_dir / "analysis.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def built_run(tmp_path_factory) -> dict:
    """Build a fresh workbook from the example analysis.json and recalculate it once."""
    out = tmp_path_factory.mktemp("lorn_built")
    analysis = out / "analysis.json"
    shutil.copy2(EXAMPLE / "analysis.json", analysis)
    b = run_script("build_model.py", str(analysis), "--out", str(out))
    assert b.returncode == 0, b.stdout + b.stderr
    xlsx = out / "Lorn_ACME_Model_20261218.xlsx"
    assert xlsx.exists(), b.stdout
    r = run_script("recalc.py", str(xlsx))
    calc = json.loads((out / "Lorn_ACME_Model_20261218.calc.json").read_text(encoding="utf-8"))
    return {"dir": out, "analysis": analysis, "xlsx": xlsx, "calc": calc, "recalc_proc": r}
