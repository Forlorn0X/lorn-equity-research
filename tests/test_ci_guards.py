"""Guards for the CI pipeline itself.

Two failure modes this pins down:

1. A script keeps its functions intact but its command-line entry point breaks
   (bad argparse wiring, an import that only fails when run as a script). The
   linter only compiles the files, so it cannot see this. Every script must at
   least answer ``--help`` with exit code 0.
2. The CI workflow silently loses a gate. If a step is dropped, CI stays green
   while no longer checking what it claims, so the workflow is checked here.
"""
from __future__ import annotations

import subprocess
import sys

import pytest

from conftest import ROOT, SCRIPTS

SCRIPTS_UNDER_TEST = sorted(SCRIPTS.glob("*.py"))
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"

# Commands the workflow must run; dropping any of them is a regression.
REQUIRED_CI_COMMANDS = [
    "scripts/lint_skill.py",
    "pytest tests",
    "scripts/check_outputs.py",
    "scripts/validate_model.py",
]


@pytest.mark.parametrize("script", SCRIPTS_UNDER_TEST, ids=lambda p: p.name)
def test_script_entry_point_answers_help(script):
    """Each script's CLI must start and print usage, not crash on import or argparse."""
    proc = subprocess.run(
        [sys.executable, str(script), "--help"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, f"{script.name} --help exited {proc.returncode}\n{proc.stderr}"
    assert "usage" in proc.stdout.lower(), f"{script.name} --help printed no usage line"


def test_ci_workflow_keeps_its_gates():
    """The CI workflow must still run every gate it is meant to run."""
    assert WORKFLOW.exists(), f"missing {WORKFLOW}"
    text = WORKFLOW.read_text(encoding="utf-8")
    missing = [cmd for cmd in REQUIRED_CI_COMMANDS if cmd not in text]
    assert not missing, f"ci.yml no longer runs: {missing}"


def test_ci_workflow_runs_on_windows_and_linux():
    """Path bugs only show on Windows, so both runners must stay in the matrix."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "ubuntu-latest" in text, "ci.yml no longer runs on Linux"
    assert "windows-latest" in text, "ci.yml no longer runs on Windows"
