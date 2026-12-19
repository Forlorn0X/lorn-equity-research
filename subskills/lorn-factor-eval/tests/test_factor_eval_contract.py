"""Skill contract tests: docs, offline dependencies, demo stability, twin copies."""
from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
FIXTURES = HERE / "fixtures"
DEMO = ROOT / "demo"

ALLOWED_SCRIPT_IMPORTS = {
    "__future__", "argparse", "collections", "csv", "datetime", "io", "json", "math",
    "numpy", "pandas", "pathlib", "re", "sys", "typing",
}
FORBIDDEN_ANYWHERE = {"qlib", "rdagent", "arcticdb", "scipy", "sklearn", "torch", "tensorflow"}
IGNORED_TWIN_PARTS = {"__pycache__", ".pytest_cache"}


def run_cli(script: str, *args: str) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(SCRIPTS / script), *args]
    return subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=120)


def imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                roots.add(node.module.split(".")[0])
    return roots


def twin_paths() -> tuple[Path, Path, Path]:
    """Return (sibling copy, copy inside the main skill, main skill root)."""
    root = ROOT.resolve()
    if root.parent.name == "subskills":
        main = root.parents[1]
        sibling = main.parent / root.name
    else:
        sibling = root
        main = root.parent / "lorn-equity-research"
    twin = main / "subskills" / root.name
    return sibling, twin, main


class DependencyContractTest(unittest.TestCase):
    def test_scripts_import_only_stdlib_numpy_pandas_and_never_qlib(self):
        scripts = sorted(SCRIPTS.glob("*.py"))
        self.assertEqual([p.name for p in scripts],
                         ["backtest_hygiene.py", "experiment_log.py", "factor_stats.py"])
        for script in scripts:
            roots = imported_roots(script)
            self.assertTrue(roots <= ALLOWED_SCRIPT_IMPORTS, f"{script.name}: {sorted(roots - ALLOWED_SCRIPT_IMPORTS)}")
            self.assertNotIn("qlib", roots, script.name)
            self.assertFalse(roots & FORBIDDEN_ANYWHERE, script.name)
            source = script.read_text(encoding="utf-8")
            self.assertNotIn("import qlib", source)
            self.assertNotIn("from qlib", source)

    def test_all_python_files_in_skill_never_import_qlib_or_friends(self):
        for path in sorted(ROOT.rglob("*.py")):
            if any(part in IGNORED_TWIN_PARTS for part in path.parts):
                continue
            roots = imported_roots(path)
            self.assertFalse(roots & FORBIDDEN_ANYWHERE, f"{path.relative_to(ROOT)}: {sorted(roots & FORBIDDEN_ANYWHERE)}")

    def test_scripts_have_no_network_or_clock_imports(self):
        banned = {"socket", "urllib", "http", "requests", "ftplib", "smtplib", "time", "random", "secrets"}
        for script in sorted(SCRIPTS.glob("*.py")):
            roots = imported_roots(script)
            self.assertFalse(roots & banned, f"{script.name}: {sorted(roots & banned)}")


class DocsContractTest(unittest.TestCase):
    def test_skill_frontmatter_and_trigger_sections(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        front = text.split("---", 2)[1]
        fields = {}
        for line in front.strip().splitlines():
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
        self.assertEqual(fields["name"], "lorn-factor-eval")
        self.assertGreaterEqual(len(fields["description"]), 80)
        self.assertLessEqual(len(fields["description"]), 1024)
        self.assertEqual(fields["license"], "MIT")
        for needle in ("## Use when", "## Do not use when", "## Claim only what the stats support",
                       "factors.csv", "backtest_hygiene.py", "experiment_log.py",
                       "assets/experiment-log.schema.json"):
            self.assertIn(needle, text)

    def test_reference_files_exist_and_cover_the_contract(self):
        expected = {
            "qlib-concepts.md": ["Point-in-time", "RankIC", "ICIR", "decay", "Lookahead checklist", "Qlib"],
            "rd-agent-loop.md": ["hypothesis", "rejected", "inconclusive", "append", "RD-Agent"],
            "factor-checklist.md": ["- [ ]", "factor_stats.py", "backtest_hygiene.py", "experiment_log.py"],
        }
        for name, needles in expected.items():
            path = ROOT / "references" / name
            self.assertTrue(path.exists(), name)
            text = path.read_text(encoding="utf-8")
            self.assertGreater(len(text.splitlines()), 30, name)
            for needle in needles:
                self.assertIn(needle.lower(), text.lower(), f"{name}: {needle}")
            # no placeholder markers in the shipped docs
            for banned in ("TODO", "TBD", "FIXME", "lorem ipsum"):
                self.assertNotIn(banned.lower(), text.lower(), name)

    def test_schema_is_valid_json_2020_12(self):
        schema = json.loads((ROOT / "assets" / "experiment-log.schema.json").read_text(encoding="utf-8"))
        self.assertIn("2020-12", schema["$schema"])
        self.assertEqual(schema["required"], ["id", "date", "hypothesis", "change", "data_snapshot",
                                              "metrics", "verdict", "notes"])

    def test_demo_readme_lists_reproducible_commands(self):
        readme = (DEMO / "README.md").read_text(encoding="utf-8")
        for needle in ("scripts/factor_stats.py tests/fixtures/factors.csv",
                       "scripts/backtest_hygiene.py tests/fixtures/backtest_clean.json",
                       "scripts/backtest_hygiene.py tests/fixtures/backtest_flagged.json",
                       "scripts/experiment_log.py append demo/experiment_log.jsonl",
                       "scripts/experiment_log.py verify demo/experiment_log.jsonl",
                       "synthetic"):
            self.assertIn(needle, readme)


class DemoStabilityTest(unittest.TestCase):
    def build_demo(self, out: Path) -> dict[str, int]:
        codes = {}
        proc = run_cli("factor_stats.py", "tests/fixtures/factors.csv",
                       "--out-json", str(out / "factor_stats.json"), "--out-md", str(out / "factor_stats.md"))
        codes["factor_stats"] = proc.returncode
        proc = run_cli("backtest_hygiene.py", "tests/fixtures/backtest_clean.json",
                       "--out-json", str(out / "backtest_clean.json"), "--out-md", str(out / "backtest_clean.md"))
        codes["backtest_clean"] = proc.returncode
        proc = run_cli("backtest_hygiene.py", "tests/fixtures/backtest_flagged.json",
                       "--out-md", str(out / "backtest_flagged.md"))
        codes["backtest_flagged"] = proc.returncode
        for name in ("exp-0001.json", "exp-0002.json", "exp-0003.json"):
            proc = run_cli("experiment_log.py", "append", str(out / "experiment_log.jsonl"),
                           str(FIXTURES / "experiments" / name))
            self.assertEqual(proc.returncode, 0, proc.stderr)
        return codes

    def test_two_runs_are_byte_identical_and_match_committed_demo(self):
        files = ["factor_stats.json", "factor_stats.md", "backtest_clean.json", "backtest_clean.md",
                 "backtest_flagged.md", "experiment_log.jsonl"]
        with tempfile.TemporaryDirectory() as tmp:
            runs = [Path(tmp) / "run1", Path(tmp) / "run2"]
            for out in runs:
                out.mkdir()
                codes = self.build_demo(out)
                self.assertEqual(codes, {"factor_stats": 0, "backtest_clean": 0, "backtest_flagged": 1})
            for name in files:
                first = (runs[0] / name).read_bytes()
                second = (runs[1] / name).read_bytes()
                committed = (DEMO / name).read_bytes()
                self.assertEqual(first, second, f"{name} differs between two runs")
                self.assertEqual(first, committed, f"committed demo/{name} is stale")

    def test_committed_demo_passes_verify_and_has_expected_numbers(self):
        proc = run_cli("experiment_log.py", "verify", "demo/experiment_log.jsonl")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("OK: 3 entries (promising 1, rejected 1, inconclusive 1)", proc.stdout)
        stats = json.loads((DEMO / "factor_stats.json").read_text(encoding="utf-8"))
        self.assertEqual(stats["input_rows"], 96)
        self.assertEqual([f["factor_name"] for f in stats["factors"]], ["earnings_revision", "price_momentum"])
        clean = json.loads((DEMO / "backtest_clean.json").read_text(encoding="utf-8"))
        self.assertEqual((clean["status"], clean["passed"], clean["failed"]), ("PASS", 7, 0))
        flagged = (DEMO / "backtest_flagged.md").read_text(encoding="utf-8")
        self.assertIn("Overall: **FAIL** (1 PASS, 6 FAIL)", flagged)
        log_lines = (DEMO / "experiment_log.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(log_lines), 3)
        self.assertEqual([json.loads(line)["verdict"] for line in log_lines],
                         ["promising", "rejected", "inconclusive"])
        for text_file in [DEMO / name for name in files_in_demo()]:
            text = text_file.read_text(encoding="utf-8")
            self.assertNotIn("TODO", text)
            self.assertNotIn("C:\\Users", text)
            self.assertNotIn("C:/Users", text)


def files_in_demo() -> list[str]:
    return ["factor_stats.json", "factor_stats.md", "backtest_clean.json", "backtest_clean.md",
            "backtest_flagged.md", "experiment_log.jsonl", "README.md"]


class TwinCopyAndRouterTest(unittest.TestCase):
    def test_sibling_and_main_skill_subskill_copies_are_identical(self):
        sibling, twin, _main = twin_paths()
        if not twin.exists() or not sibling.exists():
            self.skipTest("standalone install: the twin copy is not present")
        def snapshot(root: Path) -> dict[str, bytes]:
            return {
                str(p.relative_to(root)).replace("\\", "/"): p.read_bytes()
                for p in sorted(root.rglob("*"))
                if p.is_file() and not any(part in IGNORED_TWIN_PARTS for part in p.parts)
                and p.suffix != ".pyc"
            }
        left, right = snapshot(sibling), snapshot(twin)
        self.assertEqual(sorted(left), sorted(right))
        for rel in sorted(left):
            self.assertEqual(left[rel], right[rel], rel)

    def test_router_registers_the_subskill_if_main_skill_is_present(self):
        _sibling, _twin, main = twin_paths()
        skill_md = main / "SKILL.md"
        if not skill_md.exists():
            self.skipTest("standalone install: main router is not present")
        router = skill_md.read_text(encoding="utf-8")
        self.assertIn("references/core-subskills.md", router)
        self.assertIn("lorn-factor-eval", router)
        self.assertLessEqual(len(router.splitlines()), 278, "router grew beyond baseline 238 + 40 lines")
        index = main / "references" / "core-subskills.md"
        self.assertTrue(index.exists())
        text = index.read_text(encoding="utf-8")
        for name in ("lorn-factor-eval", "lorn-risk-analytics", "lorn-data-versioning", "peer-screen.md"):
            self.assertIn(name, text)
        self.assertTrue((main / "subskills" / "lorn-factor-eval" / "SKILL.md").exists())


if __name__ == "__main__":
    unittest.main()
