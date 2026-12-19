"""Tests for run_manifest.py: snapshot-to-output linkage, tamper detection, immutability."""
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

CLEAN_ID = "sha256:d94fbbf02c4ef5ddd64032dc52e1cf6fca7b78b25b2001da3e3423c012669542"
ANALYSIS_SHA = "3858aa5161a021d759b48346a5e274da75f4682705d66ebaf14c96273cccc6ec"
XLSX_BYTES = b"PK\x03\x04synthetic workbook fixture bytes\x00\xff\n"
PNG_BYTES = b"\x89PNG\r\n\x1a\nsynthetic chart fixture\n"
SNAPSHOT_KEYS = ["schema", "algorithm", "snapshot_id", "file_count", "total_bytes", "files"]


def cli(script: str, *args: object, cwd: Path | None = None, no_bytecode: bool = False) -> subprocess.CompletedProcess:
    env = None
    if no_bytecode:
        import os
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *[str(a) for a in args]],
        cwd=str(cwd or ROOT), capture_output=True, text=True, timeout=120, env=env,
    )


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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


def make_run(tmp_path: Path, name: str = "run", outputs: bool = True) -> Path:
    run = tmp_path / name
    shutil.copytree(FIXTURE, run)
    if outputs:
        (run / "Lorn_FIX_Model_20261218.xlsx").write_bytes(XLSX_BYTES)
        (run / "charts").mkdir()
        (run / "charts" / "01_revenue_trend.png").write_bytes(PNG_BYTES)
        # Neighbours that must never be listed as outputs:
        (run / "snapshots").mkdir()
        (run / "snapshots" / "old.json").write_bytes(b"{}\n")
        (run / ".lorn").mkdir()
        (run / ".lorn" / "cache.bin").write_bytes(b"cache")
        (run / "__pycache__").mkdir()
        (run / "__pycache__" / "x.pyc").write_bytes(b"pyc")
        (run / "scratch.tmp").write_bytes(b"temp")
    return run


def with_snapshot(run: Path) -> Path:
    proc = cli("snapshot_inputs.py", run)
    assert proc.returncode == 0, proc.stderr
    return run


def expected_output_entries(run: Path) -> list[dict]:
    return [
        {"path": "Lorn_FIX_Model_20261218.xlsx", "sha256": sha(XLSX_BYTES), "size_bytes": len(XLSX_BYTES)},
        {"path": "analysis.json", "sha256": ANALYSIS_SHA, "size_bytes": 217},
        {"path": "charts/01_revenue_trend.png", "sha256": sha(PNG_BYTES), "size_bytes": len(PNG_BYTES)},
    ]


class TestManifestCreation:
    def test_hand_checked_manifest_links_clean_snapshot_to_outputs(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        proc = cli("run_manifest.py", run)
        assert proc.returncode == 0, proc.stderr
        out = run / "run.manifest.json"
        doc = json.loads(out.read_text(encoding="utf-8"))
        snap_bytes = (run / "snapshot.json").read_bytes()
        outputs = expected_output_entries(run)
        expected = {
            "schema": "lorn.run-manifest/1",
            "snapshot_id": CLEAN_ID,
            "snapshot_file": "snapshot.json",
            "snapshot_file_sha256": sha(snap_bytes),
            "output_count": 3,
            "total_bytes": len(XLSX_BYTES) + 217 + len(PNG_BYTES),
            "outputs": outputs,
        }
        assert doc == expected
        assert list(doc.keys()) == list(expected.keys())
        assert out.read_bytes() == (json.dumps(expected, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        assert b"\r\n" not in out.read_bytes()
        assert str(tmp_path).encode() not in out.read_bytes()
        listed = [entry["path"] for entry in doc["outputs"]]
        assert listed == sorted(listed)
        for hidden in ("sources/S1_annual.md", "snapshot.json", "run.manifest.json",
                       "snapshots/old.json", ".lorn/cache.bin", "__pycache__/x.pyc", "scratch.tmp"):
            assert hidden not in listed
        assert proc.stdout.splitlines() == [
            f"snapshot_id: {CLEAN_ID}", f"outputs: 3 ({expected['total_bytes']} bytes)",
            "written: " + out.as_posix()]

    def test_cli_json_prints_the_manifest_document(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        proc = cli("run_manifest.py", run, "--json")
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.encode("utf-8") == (run / "run.manifest.json").read_bytes()
        assert json.loads(proc.stdout)["snapshot_id"] == CLEAN_ID

    def test_same_inputs_and_outputs_give_byte_identical_manifests_anywhere(self, tmp_path):
        left = with_snapshot(make_run(tmp_path, "left"))
        right = with_snapshot(make_run(tmp_path, "right"))
        assert cli("run_manifest.py", left).returncode == 0
        assert cli("run_manifest.py", right).returncode == 0
        assert (left / "run.manifest.json").read_bytes() == (right / "run.manifest.json").read_bytes()
        first = (left / "run.manifest.json").read_bytes()
        again = cli("run_manifest.py", left)
        assert again.returncode == 0 and "unchanged:" in again.stdout and "written:" not in again.stdout
        assert (left / "run.manifest.json").read_bytes() == first

    def test_snapshot_under_snapshots_dir_is_referenced_and_not_listed_as_output(self, tmp_path):
        run = make_run(tmp_path)
        snap = run / "snapshots" / "inputs-2026-12-18.json"
        assert cli("snapshot_inputs.py", run, "--out", snap).returncode == 0
        proc = cli("run_manifest.py", run, "--snapshot", snap)
        assert proc.returncode == 0, proc.stderr
        doc = json.loads((run / "run.manifest.json").read_text(encoding="utf-8"))
        assert doc["snapshot_file"] == "snapshots/inputs-2026-12-18.json"
        assert doc["snapshot_id"] == CLEAN_ID
        assert [e["path"] for e in doc["outputs"]] == [
            "Lorn_FIX_Model_20261218.xlsx", "analysis.json", "charts/01_revenue_trend.png"]
        verify = cli("run_manifest.py", "--verify", run / "run.manifest.json")
        assert verify.returncode == 0, verify.stdout + verify.stderr

    def test_snapshot_outside_run_folder_or_at_other_root_name_is_refused(self, tmp_path):
        run = make_run(tmp_path)
        outside = tmp_path / "outside.json"
        assert cli("snapshot_inputs.py", run, "--out", outside).returncode == 0
        proc = cli("run_manifest.py", run, "--snapshot", outside)
        assert proc.returncode == 2 and "inside the run folder" in proc.stderr
        assert not (run / "run.manifest.json").exists()
        elsewhere = run / "elsewhere.json"
        assert cli("snapshot_inputs.py", run, "--out", elsewhere).returncode == 0
        proc2 = cli("run_manifest.py", run, "--snapshot", elsewhere)
        assert proc2.returncode == 2 and "store the snapshot at snapshot.json or under snapshots/" in proc2.stderr
        assert not (run / "run.manifest.json").exists()

    def test_no_outputs_is_refused(self, tmp_path):
        # A run holding only sources/ and snapshot.json has no outputs to record.
        run = with_snapshot(make_run(tmp_path, outputs=False))
        (run / "analysis.json").unlink()
        proc = cli("run_manifest.py", run)
        assert proc.returncode == 2 and "no output files found" in proc.stderr
        assert not (run / "run.manifest.json").exists()

    def test_invalid_snapshot_is_refused(self, tmp_path):
        run = make_run(tmp_path)
        (run / "snapshot.json").write_bytes(b"not json\n")
        proc = cli("run_manifest.py", run)
        assert proc.returncode == 2 and "snapshot is not valid JSON" in proc.stderr
        doc = si.snapshot_run(run)
        doc["files"][1]["sha256"] = "0" * 64
        (run / "snapshot.json").write_bytes(si.canonical_snapshot_bytes(doc))
        proc2 = cli("run_manifest.py", run)
        assert proc2.returncode == 2 and "snapshot is invalid" in proc2.stderr
        assert not (run / "run.manifest.json").exists()

    def test_missing_snapshot_file_is_refused(self, tmp_path):
        run = make_run(tmp_path)
        proc = cli("run_manifest.py", run)
        assert proc.returncode == 2 and "snapshot file not found" in proc.stderr


class TestVerify:
    def test_verify_ok_human_and_json(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        assert cli("run_manifest.py", run).returncode == 0
        proc = cli("run_manifest.py", "--verify", run / "run.manifest.json")
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == f"OK: 3 outputs verified, snapshot link ok ({CLEAN_ID})\n"
        js = cli("run_manifest.py", "--verify", run / "run.manifest.json", "--json")
        assert js.returncode == 0
        res = json.loads(js.stdout)
        assert res["status"] == "ok" and res["checked"] == 3 and res["differences"] == []
        assert res["snapshot_id"] == CLEAN_ID
        assert res["snapshot_link"] == {
            "file": "snapshot.json", "status": "ok",
            "expected_sha256": sha((run / "snapshot.json").read_bytes()),
            "actual_sha256": sha((run / "snapshot.json").read_bytes()),
        }

    def test_one_byte_tamper_in_an_output_is_detected_with_a_diff(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        assert cli("run_manifest.py", run).returncode == 0
        xlsx = run / "Lorn_FIX_Model_20261218.xlsx"
        original = xlsx.read_bytes()
        xlsx.write_bytes(original + b"!")
        proc = cli("run_manifest.py", "--verify", run / "run.manifest.json")
        assert proc.returncode == 1
        assert proc.stdout.startswith("DRIFT: 1 changed\n")
        assert (f"  changed  Lorn_FIX_Model_20261218.xlsx  expected sha256:{sha(original)} "
                f"({len(original)} bytes)  actual sha256:{sha(original + b'!')} "
                f"({len(original) + 1} bytes)") in proc.stdout
        js = cli("run_manifest.py", "--verify", run / "run.manifest.json", "--json")
        assert js.returncode == 1
        res = json.loads(js.stdout)
        assert res["status"] == "drift" and res["snapshot_link"]["status"] == "ok"
        assert res["differences"] == [{
            "kind": "changed", "path": "Lorn_FIX_Model_20261218.xlsx",
            "expected_sha256": sha(original), "expected_size_bytes": len(original),
            "actual_sha256": sha(original + b"!"), "actual_size_bytes": len(original) + 1,
        }]

    def test_same_size_different_bytes_is_detected(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        assert cli("run_manifest.py", run).returncode == 0
        chart = run / "charts" / "01_revenue_trend.png"
        data = bytearray(chart.read_bytes())
        data[-2] = ord("X")
        chart.write_bytes(bytes(data))
        proc = cli("run_manifest.py", "--verify", run / "run.manifest.json")
        assert proc.returncode == 1 and "charts/01_revenue_trend.png" in proc.stdout
        res = json.loads(cli("run_manifest.py", "--verify", run / "run.manifest.json", "--json").stdout)
        assert res["differences"][0]["kind"] == "changed"
        assert res["differences"][0]["expected_size_bytes"] == res["differences"][0]["actual_size_bytes"]

    def test_missing_and_added_outputs_are_reported_sorted(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        assert cli("run_manifest.py", run).returncode == 0
        (run / "charts" / "01_revenue_trend.png").unlink()
        (run / "extra").mkdir()
        (run / "extra" / "note.txt").write_bytes(b"new output\n")
        proc = cli("run_manifest.py", "--verify", run / "run.manifest.json")
        assert proc.returncode == 1
        assert proc.stdout.startswith("DRIFT: 1 missing, 1 added\n")
        assert "  missing  charts/01_revenue_trend.png" in proc.stdout
        assert f"  added    extra/note.txt  actual sha256:{sha(b'new output\n')} (11 bytes)" in proc.stdout
        res = json.loads(cli("run_manifest.py", "--verify", run / "run.manifest.json", "--json").stdout)
        assert [d["kind"] for d in res["differences"]] == ["missing", "added"]
        assert [d["path"] for d in res["differences"]] == ["charts/01_revenue_trend.png", "extra/note.txt"]
        missing, added = res["differences"]
        assert missing["expected_sha256"] == sha(PNG_BYTES) and missing["expected_size_bytes"] == len(PNG_BYTES)
        assert added["actual_sha256"] == sha(b"new output\n") and added["actual_size_bytes"] == 11

    def test_tampered_snapshot_file_breaks_the_link(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        assert cli("run_manifest.py", run).returncode == 0
        snap = run / "snapshot.json"
        snap.write_bytes(snap.read_bytes().replace(b'"file_count": 4', b'"file_count": 04'))
        proc = cli("run_manifest.py", "--verify", run / "run.manifest.json")
        assert proc.returncode == 1
        assert proc.stdout.startswith("DRIFT: snapshot link hash-mismatch\n")
        assert "  snapshot snapshot.json: hash-mismatch" in proc.stdout
        res = json.loads(cli("run_manifest.py", "--verify", run / "run.manifest.json", "--json").stdout)
        assert res["differences"] == []
        assert res["snapshot_link"]["status"] == "hash-mismatch"
        assert res["snapshot_link"]["expected_sha256"] != res["snapshot_link"]["actual_sha256"]

    def test_rehashed_snapshot_with_stale_id_is_reported_as_id_mismatch(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        assert cli("run_manifest.py", run).returncode == 0
        snap_path = run / "snapshot.json"
        snap_doc = json.loads(snap_path.read_text(encoding="utf-8"))
        snap_doc["files"][1]["sha256"] = "1" * 64  # keep the old snapshot_id string
        new_snap = (json.dumps(snap_doc, indent=2) + "\n").encode("utf-8")
        snap_path.write_bytes(new_snap)
        manifest_path = run / "run.manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["snapshot_file_sha256"] = sha(new_snap)  # attacker also updates the file hash
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
        proc = cli("run_manifest.py", "--verify", manifest_path)
        assert proc.returncode == 1
        assert "snapshot link id-mismatch" in proc.stdout
        res = json.loads(cli("run_manifest.py", "--verify", manifest_path, "--json").stdout)
        assert res["status"] == "drift" and res["differences"] == []
        assert res["snapshot_link"]["status"] == "id-mismatch"
        assert res["snapshot_link"]["actual_snapshot_id"] == si.compute_snapshot_id(snap_doc["files"])
        assert res["snapshot_link"]["actual_snapshot_id"] != CLEAN_ID

    def test_missing_snapshot_file_is_reported_as_link_missing(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        assert cli("run_manifest.py", run).returncode == 0
        (run / "snapshot.json").unlink()
        proc = cli("run_manifest.py", "--verify", run / "run.manifest.json")
        assert proc.returncode == 1
        assert proc.stdout.startswith("DRIFT: snapshot link missing\n")
        res = json.loads(cli("run_manifest.py", "--verify", run / "run.manifest.json", "--json").stdout)
        assert res["snapshot_link"]["status"] == "missing"

    def test_custom_manifest_location_needs_root_flag_from_elsewhere(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        records = tmp_path / "records"
        out = records / "alt.manifest.json"
        assert cli("run_manifest.py", run, "--out", out).returncode == 0
        default_verify = cli("run_manifest.py", "--verify", out)
        assert default_verify.returncode == 1 and "DRIFT" in default_verify.stdout
        rooted = cli("run_manifest.py", "--verify", out, "--root", run)
        assert rooted.returncode == 0, rooted.stdout + rooted.stderr
        assert rooted.stdout.startswith("OK: 3 outputs verified")

    def test_manifest_with_invalid_json_or_paths_exits_two(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        assert cli("run_manifest.py", run).returncode == 0
        manifest_path = run / "run.manifest.json"
        good = manifest_path.read_text(encoding="utf-8")
        manifest_path.write_text("not json\n", encoding="utf-8")
        proc = cli("run_manifest.py", "--verify", manifest_path)
        assert proc.returncode == 2 and "manifest is not valid JSON" in proc.stderr
        doc = json.loads(good)
        doc["outputs"][0]["path"] = "../escape.txt"
        manifest_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        proc = cli("run_manifest.py", "--verify", manifest_path)
        assert proc.returncode == 2 and "traversal" in proc.stderr
        doc = json.loads(good)
        doc["outputs"].reverse()
        manifest_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        proc = cli("run_manifest.py", "--verify", manifest_path)
        assert proc.returncode == 2 and "strictly sorted" in proc.stderr
        doc = json.loads(good)
        doc["total_bytes"] += 1
        manifest_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        proc = cli("run_manifest.py", "--verify", manifest_path)
        assert proc.returncode == 2 and "total_bytes" in proc.stderr


class TestImmutabilityAndLinks:
    def test_differing_manifest_needs_refresh(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        assert cli("run_manifest.py", run).returncode == 0
        manifest_path = run / "run.manifest.json"
        before = manifest_path.read_bytes()
        (run / "extra.md").write_bytes(b"later output\n")
        refused = cli("run_manifest.py", run)
        assert refused.returncode == 3
        assert "already exists with different content" in refused.stderr
        assert "--refresh" in refused.stderr
        assert manifest_path.read_bytes() == before
        drift = cli("run_manifest.py", "--verify", manifest_path)
        assert drift.returncode == 1 and "extra.md" in drift.stdout
        refreshed = cli("run_manifest.py", run, "--refresh")
        assert refreshed.returncode == 0, refreshed.stderr
        assert "written:" in refreshed.stdout
        after = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert [e["path"] for e in after["outputs"]] == [
            "Lorn_FIX_Model_20261218.xlsx", "analysis.json", "charts/01_revenue_trend.png", "extra.md"]
        assert cli("run_manifest.py", "--verify", manifest_path).returncode == 0

    def test_refresh_with_identical_content_still_reports_unchanged(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        assert cli("run_manifest.py", run).returncode == 0
        before = (run / "run.manifest.json").read_bytes()
        proc = cli("run_manifest.py", run, "--refresh")
        assert proc.returncode == 0 and "unchanged:" in proc.stdout
        assert (run / "run.manifest.json").read_bytes() == before

    def test_directory_link_at_top_level_is_refused_when_writing(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        target = tmp_path / "outside_dir"
        target.mkdir()
        (target / "secret.txt").write_bytes(b"not part of the run\n")
        make_dir_link(target, run / "evil_dir")
        proc = cli("run_manifest.py", run)
        assert proc.returncode == 2 and "refusing symlink in run outputs" in proc.stderr
        assert not (run / "run.manifest.json").exists()

    def test_directory_link_added_after_manifest_is_reported_as_drift(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        assert cli("run_manifest.py", run).returncode == 0
        target = tmp_path / "outside_dir"
        target.mkdir()
        (target / "secret.txt").write_bytes(b"x\n")
        make_dir_link(target, run / "evil_dir")
        proc = cli("run_manifest.py", "--verify", run / "run.manifest.json")
        assert proc.returncode == 1
        assert proc.stdout.startswith("DRIFT: 1 added\n")
        assert "  added    evil_dir  actual sha256:None (None bytes)" in proc.stdout
        res = json.loads(cli("run_manifest.py", "--verify", run / "run.manifest.json", "--json").stdout)
        added = [d for d in res["differences"] if d["path"] == "evil_dir"]
        assert added and added[0]["kind"] == "added" and added[0]["actual_sha256"] is None
        # The linked target was not hashed or listed as a file under the link.
        assert all(not d["path"].startswith("evil_dir/") for d in res["differences"])

    def test_directory_link_inside_nested_output_folder_is_refused(self, tmp_path):
        run = with_snapshot(make_run(tmp_path))
        target = tmp_path / "outside_dir"
        target.mkdir()
        make_dir_link(target, run / "charts" / "linked_charts")
        proc = cli("run_manifest.py", run)
        assert proc.returncode == 2 and "charts/linked_charts" in proc.stderr
        assert not (run / "run.manifest.json").exists()

    def test_usage_errors_exit_two(self, tmp_path):
        assert cli("run_manifest.py").returncode == 2
        assert cli("run_manifest.py", "x", "--verify", "y").returncode == 2
        assert cli("run_manifest.py", "x", "--root", "y").returncode == 2
