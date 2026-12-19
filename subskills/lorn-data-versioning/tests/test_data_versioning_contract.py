"""Skill contract tests: docs, offline dependencies, schemas, demo stability, twin copies."""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
DEMO_RUN = ROOT / "demo" / "run"
IGNORED_TWIN_PARTS = {"__pycache__", ".pytest_cache"}
ALLOWED_SCRIPT_IMPORTS = {"__future__", "argparse", "hashlib", "json", "os", "re", "sys",
                          "pathlib", "snapshot_inputs"}
BANNED_IMPORTS = {"arcticdb", "qlib", "rdagent", "requests", "urllib", "socket", "http", "time",
                  "datetime", "random", "secrets", "subprocess"}
DEMO_ID = "sha256:7561e596ba67801cd6b4d8073b216b4216e3c464fbd241017d965bc578b80a84"
GENERATED = {"snapshot.json", "run.manifest.json"}
TEXT_SUFFIXES = {".md", ".py", ".json", ".txt"}

sys.path.insert(0, str(SCRIPTS))
import run_manifest as rm  # noqa: E402
import snapshot_inputs as si  # noqa: E402


def run_cli(script: str, *args: object) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *[str(a) for a in args]],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120, env=env,
    )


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


def twin_paths() -> tuple[Path, Path, Path] | None:
    root = ROOT.resolve()
    if root.parent.name == "subskills":
        main = root.parents[1]
        sibling = main.parent / root.name
    else:
        sibling = root
        main = root.parent / "lorn-equity-research"
    twin = main / "subskills" / root.name
    if not (main / "SKILL.md").exists() or not twin.exists():
        return None
    return sibling, twin, main


def tree_snapshot(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and not any(part in IGNORED_TWIN_PARTS for part in p.parts)
        and p.suffix != ".pyc"
    }


class TestDocsContract:
    def test_skill_frontmatter_and_sections(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        assert text.startswith("---\n")
        front = text.split("---", 2)[1]
        fields = {}
        for line in front.strip().splitlines():
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
        assert fields["name"] == "lorn-data-versioning"
        assert 80 <= len(fields["description"]) <= 1024
        assert fields["license"] == "MIT"
        for needle in ("## Use when", "## Do not use when", "## Commands",
                       "snapshot_inputs.py", "run_manifest.py", "--snapshot", "--verify",
                       "snapshot.schema.json", "references/snapshot-policy.md"):
            assert needle in text, needle

    def test_reference_docs_cover_the_contract(self):
        expected = {
            "arcticdb-concepts.md": ["ArcticDB", "append", "Pinning", "content-addressed",
                                     "snapshot_id", "does **not** promise", "NOTICE.md"],
            "snapshot-policy.md": ["must be snapshotted", "never be snapshotted", "collision",
                                   "Retention", "hash-mismatch", "id-mismatch", "refresh",
                                   "Reproducing or auditing", "Limits"],
        }
        for name, needles in expected.items():
            path = ROOT / "references" / name
            assert path.is_file(), name
            text = path.read_text(encoding="utf-8")
            assert len(text.splitlines()) > 40, name
            for needle in needles:
                assert needle.lower() in text.lower(), (name, needle)

    def test_local_markdown_links_resolve(self):
        link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        docs = [ROOT / "SKILL.md", ROOT / "demo" / "README.md", *sorted((ROOT / "references").glob("*.md"))]
        for md in docs:
            text = md.read_text(encoding="utf-8")
            for target in link_re.findall(text):
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                clean = target.split("#")[0]
                assert (md.parent / clean).exists(), f"{md.relative_to(ROOT)}: broken link {target}"

    def test_no_placeholders_absolute_paths_or_secrets_in_shipped_files(self):
        pattern = re.compile(r"\b(TODO|TBD|FIXME)\b|lorem ipsum|C:[\\/]Users|/home/|picol", re.IGNORECASE)
        for path in sorted(ROOT.rglob("*")):
            rel = path.relative_to(ROOT)
            if not path.is_file() or any(part in IGNORED_TWIN_PARTS for part in path.parts):
                continue
            if rel.parts[0] == "tests" or path.suffix not in TEXT_SUFFIXES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            assert not pattern.search(text), f"forbidden marker in {path.relative_to(ROOT)}: {pattern.search(text).group(0)!r}"

    def test_demo_readme_lists_reproducible_commands(self):
        readme = (ROOT / "demo" / "README.md").read_text(encoding="utf-8")
        for needle in ("python scripts/snapshot_inputs.py demo/run --out demo/run/snapshot.json",
                       "python scripts/run_manifest.py demo/run",
                       "python scripts/run_manifest.py --verify demo/run/run.manifest.json",
                       "synthetic", DEMO_ID, "DRIFT: 1 changed"):
            assert needle in readme, needle


class TestDependencyContract:
    def test_only_two_scripts_using_stdlib_and_sibling_module(self):
        scripts = sorted(SCRIPTS.glob("*.py"))
        assert [p.name for p in scripts] == ["run_manifest.py", "snapshot_inputs.py"]
        for script in scripts:
            roots = imported_roots(script)
            assert roots <= ALLOWED_SCRIPT_IMPORTS, f"{script.name}: {sorted(roots - ALLOWED_SCRIPT_IMPORTS)}"
            assert not roots & BANNED_IMPORTS, f"{script.name}: {sorted(roots & BANNED_IMPORTS)}"
        assert "arcticdb" not in imported_roots(SCRIPTS / "snapshot_inputs.py")
        assert "snapshot_inputs" in imported_roots(SCRIPTS / "run_manifest.py")

    def test_no_vendored_third_party_trees(self):
        files = {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file()
                 and not any(part in IGNORED_TWIN_PARTS for part in p.parts)}
        assert not [f for f in files if "arcticdb" in f.lower() and not f.startswith("references/")]
        assert not [f for f in files if f.endswith((".so", ".dll", ".pyd"))]

    def test_scripts_source_has_no_clock_random_or_network_tokens(self):
        banned = re.compile(r"\b(time\.time|datetime\.now|random\.|urandom|urlopen|requests\.|socket\.)")
        for script in sorted(SCRIPTS.glob("*.py")):
            assert not banned.search(script.read_text(encoding="utf-8")), script.name


class TestSchemaContract:
    def test_snapshot_schema_is_2020_12_with_exact_required_fields(self):
        schema = json.loads((ROOT / "assets" / "snapshot.schema.json").read_text(encoding="utf-8"))
        assert "2020-12" in schema["$schema"]
        assert schema["additionalProperties"] is False
        assert schema["required"] == ["schema", "algorithm", "snapshot_id", "file_count", "total_bytes", "files"]
        assert schema["properties"]["files"]["items"]["required"] == ["path", "sha256", "size_bytes"]
        assert schema["properties"]["schema"] == {"const": "lorn.snapshot/1"}

    def test_manifest_schema_is_2020_12_with_exact_required_fields(self):
        schema = json.loads((ROOT / "assets" / "run-manifest.schema.json").read_text(encoding="utf-8"))
        assert "2020-12" in schema["$schema"]
        assert schema["additionalProperties"] is False
        assert schema["required"] == ["schema", "snapshot_id", "snapshot_file", "snapshot_file_sha256",
                                      "output_count", "total_bytes", "outputs"]
        assert schema["properties"]["outputs"]["items"]["required"] == ["path", "sha256", "size_bytes"]
        assert schema["properties"]["schema"] == {"const": "lorn.run-manifest/1"}


class TestDemo:
    def test_committed_demo_validates_and_verifies_cleanly(self):
        snap = json.loads((DEMO_RUN / "snapshot.json").read_text(encoding="utf-8"))
        manifest = json.loads((DEMO_RUN / "run.manifest.json").read_text(encoding="utf-8"))
        assert si.validate_snapshot_doc(snap) == snap["snapshot_id"] == DEMO_ID
        rm.validate_manifest_doc(manifest)
        assert manifest["snapshot_id"] == DEMO_ID
        assert manifest["snapshot_file"] == "snapshot.json"
        assert [e["path"] for e in manifest["outputs"]] == [
            "Lorn_DEMO_Plain_Brief_2026-12-18.md", "analysis.json", "notes/run_notes.md"]
        result = rm.verify_manifest(DEMO_RUN / "run.manifest.json")
        assert result["status"] == "ok" and result["checked"] == 3
        verify = run_cli("run_manifest.py", "--verify", DEMO_RUN / "run.manifest.json")
        assert verify.returncode == 0
        assert verify.stdout == (ROOT / "demo" / "verify.txt").read_text(encoding="utf-8")

    def test_two_fresh_runs_are_byte_identical_and_match_committed_demo(self, tmp_path):
        inputs = [p for p in DEMO_RUN.rglob("*") if p.is_file()
                  and p.relative_to(DEMO_RUN).parts[0] not in ("sources",)
                  and p.name not in GENERATED and p.suffix != ".pyc"]
        copies = [tmp_path / "run1", tmp_path / "run2"]
        for run in copies:
            shutil.copytree(DEMO_RUN / "sources", run / "sources")
            for path in inputs:
                rel = path.relative_to(DEMO_RUN)
                target = run / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
            snap_proc = run_cli("snapshot_inputs.py", run)
            assert snap_proc.returncode == 0, snap_proc.stderr
            man_proc = run_cli("run_manifest.py", run)
            assert man_proc.returncode == 0, man_proc.stderr
        for name in ("snapshot.json", "run.manifest.json"):
            first = (copies[0] / name).read_bytes()
            second = (copies[1] / name).read_bytes()
            committed = (DEMO_RUN / name).read_bytes()
            assert first == second == committed, name
        id_from_scratch = json.loads((copies[0] / "snapshot.json").read_text(encoding="utf-8"))["snapshot_id"]
        assert id_from_scratch == DEMO_ID
        outputs = []
        for run in copies:
            proc = run_cli("run_manifest.py", "--verify", run / "run.manifest.json")
            assert proc.returncode == 0
            outputs.append(proc.stdout)
        assert outputs[0] == outputs[1] == (ROOT / "demo" / "verify.txt").read_text(encoding="utf-8")

    def test_tampering_a_demo_copy_is_detected(self, tmp_path):
        run = tmp_path / "run"
        shutil.copytree(DEMO_RUN, run)
        note = run / "notes" / "run_notes.md"
        original = note.read_bytes()
        note.write_bytes(original + b"!")
        proc = run_cli("run_manifest.py", "--verify", run / "run.manifest.json")
        assert proc.returncode == 1
        assert proc.stdout.startswith("DRIFT: 1 changed\n")
        assert "notes/run_notes.md" in proc.stdout
        assert f"expected sha256:{hashlib.sha256(original).hexdigest()} ({len(original)} bytes)" in proc.stdout
        assert f"actual sha256:{hashlib.sha256(original + b'!').hexdigest()} ({len(original) + 1} bytes)" in proc.stdout


class TestTwinCopy:
    def test_sibling_and_main_skill_copies_are_identical(self):
        paths = twin_paths()
        if paths is None:
            pytest.skip("standalone install: sibling or main-skill twin copy is not present")
        sibling, twin, _main = paths
        left, right = tree_snapshot(sibling), tree_snapshot(twin)
        assert sorted(left) == sorted(right)
        for rel in sorted(left):
            assert left[rel] == right[rel], rel
