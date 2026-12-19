"""Tests for snapshot_inputs.py: content addressing, immutability and refusals."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
FIXTURE = HERE / "fixtures" / "run_clean"

sys.path.insert(0, str(SCRIPTS))
import snapshot_inputs as si  # noqa: E402

# Hand-checked constants: SHA-256 of each fixture file (computed outside snapshot_inputs)
# and the canonical id: sha256(concat path + NUL + sha256 + LF, sorted by path).
CLEAN_FILES = [
    {"path": "analysis.json", "sha256": "3858aa5161a021d759b48346a5e274da75f4682705d66ebaf14c96273cccc6ec", "size_bytes": 217},
    {"path": "sources/S1_annual.md", "sha256": "1c6b4212db34e5b0d71f4390ae71cdc388da78b216887839bfb1754d293f51c5", "size_bytes": 70},
    {"path": "sources/empty.bin", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "size_bytes": 0},
    {"path": "sources/nested/S2_market.json", "sha256": "e8077a1b8cb87d81774bdfc7c25d1818212974f1a3737c0c5d8fdb0453af1759", "size_bytes": 81},
]
CLEAN_ID = "sha256:d94fbbf02c4ef5ddd64032dc52e1cf6fca7b78b25b2001da3e3423c012669542"
CLEAN_DOC = {
    "schema": "lorn.snapshot/1",
    "algorithm": "sha256",
    "snapshot_id": CLEAN_ID,
    "file_count": 4,
    "total_bytes": 368,
    "files": CLEAN_FILES,
}


def cli(*args: object) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "snapshot_inputs.py"), *[str(a) for a in args]],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120,
    )


def make_dir_link(target: Path, link: Path) -> None:
    """Create a directory link without needing administrator rights.

    Windows junctions and POSIX directory symlinks both make the link a reparse
    point / symlink that the scripts must refuse to follow.
    """
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


@pytest.fixture
def run_copy(tmp_path: Path) -> Path:
    dst = tmp_path / "run"
    shutil.copytree(FIXTURE, dst)
    return dst


def entries_by_path(doc: dict) -> dict[str, dict]:
    return {entry["path"]: entry for entry in doc["files"]}


class TestHandChecked:
    def test_fixture_snapshot_equals_independent_constants(self):
        doc = si.snapshot_run(FIXTURE)
        assert doc == CLEAN_DOC
        # Rebuild the id from the constants without calling the implementation.
        payload = "".join(f"{e['path']}\0{e['sha256']}\n" for e in CLEAN_FILES).encode("utf-8")
        assert doc["snapshot_id"] == "sha256:" + hashlib.sha256(payload).hexdigest() == CLEAN_ID
        assert doc["total_bytes"] == sum(e["size_bytes"] for e in CLEAN_FILES) == 368

    def test_empty_file_uses_the_known_sha256_of_empty_input(self):
        doc = si.snapshot_run(FIXTURE)
        assert entries_by_path(doc)["sources/empty.bin"]["sha256"] == (
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")

    def test_canonical_bytes_are_lf_utf8_json_without_paths_or_timestamps(self, run_copy):
        doc = si.snapshot_run(run_copy)
        data = si.canonical_snapshot_bytes(doc)
        assert data.endswith(b"\n") and not data.endswith(b"\n\n")
        assert b"\r\n" not in data
        assert json.loads(data.decode("utf-8")) == CLEAN_DOC
        assert str(run_copy).encode() not in data
        text = data.decode("utf-8")
        assert "tmp" not in text and "2026-12" not in text and "C:" not in text


class TestIdentity:
    def test_same_content_gives_same_id_in_two_different_locations(self, tmp_path):
        left, right = tmp_path / "alpha", tmp_path / "beta"
        shutil.copytree(FIXTURE, left)
        shutil.copytree(FIXTURE, right)
        a = cli(left, "--json")
        b = cli(right, "--json")
        assert a.returncode == 0 and b.returncode == 0, a.stderr + b.stderr
        assert a.stdout == b.stdout
        assert json.loads(a.stdout)["snapshot_id"] == CLEAN_ID
        assert (left / "snapshot.json").read_bytes() == (right / "snapshot.json").read_bytes()
        assert (left / "snapshot.json").read_bytes() == si.canonical_snapshot_bytes(CLEAN_DOC)

    def test_one_byte_changed_gives_a_new_id_and_only_that_entry_changes(self, run_copy):
        before = si.snapshot_run(run_copy)
        target = run_copy / "sources" / "S1_annual.md"
        target.write_bytes(target.read_bytes() + b"!")
        after = si.snapshot_run(run_copy)
        assert after["snapshot_id"] != before["snapshot_id"] != ""
        assert after["snapshot_id"] == si.compute_snapshot_id(after["files"])
        old, new = entries_by_path(before), entries_by_path(after)
        assert new["sources/S1_annual.md"]["size_bytes"] == old["sources/S1_annual.md"]["size_bytes"] + 1
        assert new["sources/S1_annual.md"]["sha256"] != old["sources/S1_annual.md"]["sha256"]
        for path in ("analysis.json", "sources/empty.bin", "sources/nested/S2_market.json"):
            assert new[path] == old[path]

    def test_one_changed_byte_in_analysis_json_also_changes_the_id(self, run_copy):
        target = run_copy / "analysis.json"
        target.write_bytes(target.read_bytes().replace(b"Fixture Clean Co", b"Fixture Clean Cp"))
        doc = si.snapshot_run(run_copy)
        assert doc["snapshot_id"] != CLEAN_ID
        assert entries_by_path(doc)["analysis.json"]["size_bytes"] == 217

    def test_rename_with_identical_content_gives_a_new_id(self, run_copy):
        before = si.snapshot_run(run_copy)
        source = run_copy / "sources" / "nested" / "S2_market.json"
        source.rename(source.with_name("S2_market_v2.json"))
        after = si.snapshot_run(run_copy)
        assert after["snapshot_id"] != before["snapshot_id"]
        paths = [entry["path"] for entry in after["files"]]
        assert paths == sorted(paths)
        assert "sources/nested/S2_market_v2.json" in paths and "sources/nested/S2_market.json" not in paths
        assert entries_by_path(after)["sources/nested/S2_market_v2.json"]["sha256"] == (
            entries_by_path(before)["sources/nested/S2_market.json"]["sha256"])

    def test_sorted_order_uses_code_points_and_unicode_names_are_kept_utf8(self, run_copy):
        (run_copy / "sources" / "Z_last.txt").write_bytes(b"z")
        (run_copy / "sources" / "a_first.txt").write_bytes(b"a")
        (run_copy / "sources" / "zażółć.txt").write_bytes("żółć\n".encode("utf-8"))
        doc = si.snapshot_run(run_copy)
        paths = [entry["path"] for entry in doc["files"]]
        assert paths == sorted(paths)
        assert paths[0] == "analysis.json" and paths[-1] == "sources/zażółć.txt"
        data = si.canonical_snapshot_bytes(doc)
        assert "sources/zażółć.txt".encode("utf-8") in data
        assert b"\\u017c" not in data  # not ASCII-escaped


class TestWritingAndRefusals:
    def test_cli_writes_default_snapshot_and_prints_summary(self, run_copy):
        proc = cli(run_copy)
        assert proc.returncode == 0, proc.stderr
        out = run_copy / "snapshot.json"
        assert out.is_file()
        assert proc.stdout.splitlines() == [
            f"snapshot_id: {CLEAN_ID}", "files: 4 (368 bytes)", "written: " + out.as_posix()]
        assert json.loads(out.read_text(encoding="utf-8")) == CLEAN_DOC

    def test_rerun_with_same_content_is_unchanged_exit_zero(self, run_copy):
        first = cli(run_copy)
        assert first.returncode == 0
        before = (run_copy / "snapshot.json").read_bytes()
        second = cli(run_copy)
        assert second.returncode == 0
        assert "unchanged:" in second.stdout and "written:" not in second.stdout
        assert (run_copy / "snapshot.json").read_bytes() == before

    def test_out_in_new_directory_is_created(self, tmp_path, run_copy):
        out = tmp_path / "records" / "nested" / "inputs.json"
        proc = cli(run_copy, "--out", out)
        assert proc.returncode == 0, proc.stderr
        assert out.read_bytes() == si.canonical_snapshot_bytes(CLEAN_DOC)

    def test_immutable_refuses_overwrite_when_a_new_snapshot_differs(self, run_copy):
        assert cli(run_copy).returncode == 0
        old = (run_copy / "snapshot.json").read_bytes()
        target = run_copy / "sources" / "S1_annual.md"
        target.write_bytes(target.read_bytes() + b"changed")
        proc = cli(run_copy)
        assert proc.returncode == 3
        assert "refused" in proc.stderr and "immutable snapshot" in proc.stderr
        assert "new --out path" in proc.stderr
        assert (run_copy / "snapshot.json").read_bytes() == old
        assert proc.stdout == ""

        versioned = run_copy / "snapshots" / "v2.json"
        proc2 = cli(run_copy, "--out", versioned)
        assert proc2.returncode == 0, proc2.stderr
        assert proc2.stdout.splitlines()[0].startswith("snapshot_id: sha256:")
        assert json.loads(versioned.read_text(encoding="utf-8"))["snapshot_id"] != CLEAN_ID
        assert (run_copy / "snapshot.json").read_bytes() == old

    def test_same_id_with_different_bytes_is_a_collision_hard_error(self, run_copy):
        assert cli(run_copy).returncode == 0
        out = run_copy / "snapshot.json"
        doc = json.loads(out.read_text(encoding="utf-8"))
        # Same valid document and same snapshot_id, different bytes (extra trailing space).
        tampered = (json.dumps(doc, indent=4) + "\n\n").encode("utf-8")
        out.write_bytes(tampered)
        proc = cli(run_copy)
        assert proc.returncode == 3
        assert "collision" in proc.stderr and CLEAN_ID in proc.stderr
        assert "refusing to overwrite" in proc.stderr
        assert out.read_bytes() == tampered

    def test_invalid_existing_file_is_never_overwritten(self, run_copy):
        out = run_copy / "snapshot.json"
        out.write_bytes(b"not a snapshot\n")
        proc = cli(run_copy)
        assert proc.returncode == 3
        assert "refusing to overwrite" in proc.stderr
        assert out.read_bytes() == b"not a snapshot\n"

    def test_tampered_existing_snapshot_with_stale_id_is_refused(self, run_copy):
        assert cli(run_copy).returncode == 0
        out = run_copy / "snapshot.json"
        doc = json.loads(out.read_text(encoding="utf-8"))
        doc["files"][1]["sha256"] = "0" * 64  # breaks snapshot_id but keeps the claimed id
        out.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8", newline="\n")
        tampered = out.read_bytes()
        proc = cli(run_copy)
        assert proc.returncode == 3
        assert "invalid or tampered" in proc.stderr
        assert out.read_bytes() == tampered

    @pytest.mark.parametrize("break_it,needle", [
        ("no_sources", "sources/"),
        ("no_analysis", "analysis.json"),
        ("empty_sources", "no files"),
        ("missing_run", "run folder not found"),
    ])
    def test_bad_run_layout_is_refused(self, tmp_path, run_copy, break_it, needle):
        if break_it == "no_sources":
            shutil.rmtree(run_copy / "sources")
        elif break_it == "no_analysis":
            (run_copy / "analysis.json").unlink()
        elif break_it == "empty_sources":
            shutil.rmtree(run_copy / "sources")
            (run_copy / "sources").mkdir()
        else:
            run_copy = tmp_path / "does_not_exist"
        proc = cli(run_copy)
        assert proc.returncode == 3
        assert needle in proc.stderr
        assert not (run_copy / "snapshot.json").exists()

    def test_directory_link_inside_sources_is_refused(self, tmp_path, run_copy):
        outside = tmp_path / "outside_dir"
        outside.mkdir()
        (outside / "hidden.md").write_text("outside\n", encoding="utf-8")
        make_dir_link(outside, run_copy / "sources" / "linked")
        proc = cli(run_copy)
        assert proc.returncode == 3
        assert "symlinks are not allowed" in proc.stderr
        assert not (run_copy / "snapshot.json").exists()

    def test_missing_argument_is_usage_error_two(self):
        proc = cli()
        assert proc.returncode == 2

    def test_validate_snapshot_doc_rejects_unsorted_or_wrong_id(self):
        doc = json.loads(json.dumps(CLEAN_DOC))
        doc["files"][0], doc["files"][1] = doc["files"][1], doc["files"][0]
        with pytest.raises(si.SnapshotError):
            si.validate_snapshot_doc(doc)
        doc = json.loads(json.dumps(CLEAN_DOC))
        doc["files"][1]["size_bytes"] = 71
        with pytest.raises(si.SnapshotError):
            si.validate_snapshot_doc(doc)
        doc = json.loads(json.dumps(CLEAN_DOC))
        doc["files"][1]["path"] = "../escape.md"
        with pytest.raises(si.SnapshotError):
            si.validate_snapshot_doc(doc)
