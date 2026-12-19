"""Tests for scripts/experiment_log.py and assets/experiment-log.schema.json."""
from __future__ import annotations

import ast
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
EXPERIMENTS = HERE / "fixtures" / "experiments"
SCHEMA_PATH = ROOT / "assets" / "experiment-log.schema.json"
sys.path.insert(0, str(SCRIPTS))
import experiment_log as el  # noqa: E402


def fixture(name: str) -> dict:
    return json.loads((EXPERIMENTS / name).read_text(encoding="utf-8"))


def run_cli(*args: str, stdin_text: str | None = None) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(SCRIPTS / "experiment_log.py"), *args]
    return subprocess.run(cmd, cwd=str(ROOT), input=stdin_text, capture_output=True, text=True, timeout=120)


class SchemaFileTest(unittest.TestCase):
    def setUp(self):
        self.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    def test_schema_is_2020_12_and_closed(self):
        self.assertIn("2020-12", self.schema["$schema"])
        self.assertEqual(self.schema["type"], "object")
        self.assertFalse(self.schema["additionalProperties"])
        self.assertEqual(self.schema["required"], el.FIELD_ORDER)
        self.assertEqual(list(self.schema["properties"]), el.FIELD_ORDER)

    def test_schema_enums_and_field_rules_match_script(self):
        props = self.schema["properties"]
        self.assertEqual(props["verdict"]["enum"], el.VERDICTS)
        self.assertEqual(props["id"]["pattern"], el.ID_PATTERN.pattern)
        self.assertEqual(props["metrics"]["minProperties"], 1)
        self.assertFalse(props["metrics"]["additionalProperties"] is True)
        self.assertEqual(props["metrics"]["additionalProperties"]["type"], "number")
        self.assertTrue(self.schema["x-jsonl"]["append_only"])
        self.assertTrue(self.schema["x-jsonl"]["one_entry_per_line"])

    def test_fixture_entries_match_required_and_enum(self):
        for name in ("exp-0001.json", "exp-0002.json", "exp-0003.json"):
            entry = fixture(name)
            self.assertEqual(el.validate_entry(entry), [], name)
            self.assertEqual(set(entry), set(self.schema["required"]))
            self.assertIn(entry["verdict"], self.schema["properties"]["verdict"]["enum"])
            self.assertGreaterEqual(len(entry["metrics"]), 1)


class ValidationTest(unittest.TestCase):
    def setUp(self):
        self.good = fixture("exp-0001.json")

    def bad(self, mutate, needle: str):
        entry = copy.deepcopy(self.good)
        mutate(entry)
        errors = el.validate_entry(entry)
        self.assertTrue(any(needle in e for e in errors), f"{needle!r} not in {errors!r}")
        with self.assertRaises(el.LogRefused):
            el.append_entry(Path("unused.jsonl"), entry)

    def test_good_fixtures_are_valid(self):
        for name in ("exp-0001.json", "exp-0002.json", "exp-0003.json"):
            self.assertEqual(el.validate_entry(fixture(name)), [])

    def test_each_field_is_required(self):
        for field in el.FIELD_ORDER:
            self.bad(lambda e, f=field: e.pop(f), f"missing field(s): {field}")

    def test_unknown_field_is_refused(self):
        self.bad(lambda e: e.update(owner="someone"), "unknown field(s): owner")

    def test_id_rules(self):
        for value in ("", " bad", "bad id", "x" * 65, "-lead", 7, None):
            self.bad(lambda e, v=value: e.update(id=v), "id must match")

    def test_date_rules(self):
        for value in ("2025-02-30", "2025-1-2", "20250102", "not-a-date", 20250102):
            self.bad(lambda e, v=value: e.update(date=v), "date")

    def test_text_fields_must_be_non_empty(self):
        for field in ("hypothesis", "change", "data_snapshot", "notes"):
            self.bad(lambda e, f=field: e.update({f: "   "}), f"{field} must be a non-empty string")
            self.bad(lambda e, f=field: e.update({f: ""}), f"{field} must be a non-empty string")
            self.bad(lambda e, f=field: e.update({f: 5}), f"{field} must be a non-empty string")

    def test_metrics_rules(self):
        self.bad(lambda e: e.update(metrics={}), "metrics must be a non-empty object")
        self.bad(lambda e: e.update(metrics=[]), "metrics must be a non-empty object")
        self.bad(lambda e: e.update(metrics={"mean_ic": float("nan")}), "metrics.mean_ic must be a finite number")
        self.bad(lambda e: e.update(metrics={"mean_ic": float("inf")}), "metrics.mean_ic must be a finite number")
        self.bad(lambda e: e.update(metrics={"mean_ic": 10 ** 400}), "metrics.mean_ic must be a finite number")
        self.bad(lambda e: e.update(metrics={"mean_ic": True}), "metrics.mean_ic must be a finite number")
        self.bad(lambda e: e.update(metrics={"mean_ic": "0.4"}), "metrics.mean_ic must be a finite number")
        self.bad(lambda e: e.update(metrics={" mean_ic": 0.4}), "metrics key")

    def test_verdict_enum(self):
        for value in ("maybe", "Rejected", "", None):
            self.bad(lambda e, v=value: e.update(verdict=v), "verdict must be one of")

    def test_non_object_entry(self):
        self.assertTrue(el.validate_entry([1, 2]))

    def test_missing_fixture_file_entry_or_schema_not_needed_for_validation(self):
        # append_entry with invalid entry must not create the log file
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "log.jsonl"
            bad = copy.deepcopy(self.good)
            bad["verdict"] = "great"
            with self.assertRaises(el.LogRefused):
                el.append_entry(log, bad)
            self.assertFalse(log.exists())


class AppendOnlyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = Path(self.tmp.name) / "nested" / "experiment_log.jsonl"

    def test_append_in_order_never_changes_prior_bytes(self):
        first = el.append_entry(self.log, fixture("exp-0001.json"))
        self.assertEqual(first["id"], "exp-0001")
        bytes1 = self.log.read_bytes()
        self.assertTrue(bytes1.endswith(b"\n"))
        second = el.append_entry(self.log, fixture("exp-0002.json"))
        self.assertEqual(second["verdict"], "rejected")
        bytes2 = self.log.read_bytes()
        self.assertTrue(bytes2.startswith(bytes1))
        self.assertGreater(len(bytes2), len(bytes1))
        el.append_entry(self.log, fixture("exp-0003.json"))
        entries = el.load_entries(self.log)
        self.assertEqual([e["id"] for e in entries], ["exp-0001", "exp-0002", "exp-0003"])
        self.assertEqual([e["verdict"] for e in entries], ["promising", "rejected", "inconclusive"])

    def test_rejected_entry_stays_after_later_appends(self):
        el.append_entry(self.log, fixture("exp-0002.json"))
        el.append_entry(self.log, fixture("exp-0001.json"))
        el.append_entry(self.log, fixture("exp-0003.json"))
        text = self.log.read_text(encoding="utf-8")
        self.assertIn('"id":"exp-0002","date":"2025-01-10"', text)
        self.assertIn('"verdict":"rejected"', text)
        verified = el.verify_log(self.log)
        self.assertTrue(verified["ok"])
        self.assertEqual(verified["counts"], {"promising": 1, "rejected": 1, "inconclusive": 1})

    def test_duplicate_id_is_refused_even_with_different_content(self):
        el.append_entry(self.log, fixture("exp-0001.json"))
        before = self.log.read_bytes()
        changed = copy.deepcopy(fixture("exp-0001.json"))
        changed["hypothesis"] = "A different claim under the same id"
        with self.assertRaises(el.LogRefused) as ctx:
            el.append_entry(self.log, changed)
        self.assertIn("duplicate id 'exp-0001'", str(ctx.exception))
        self.assertEqual(self.log.read_bytes(), before)

    def test_append_refuses_a_corrupt_or_unterminated_existing_log(self):
        self.log.parent.mkdir(parents=True, exist_ok=True)
        self.log.write_text("{not json}\n", encoding="utf-8")
        before = self.log.read_bytes()
        with self.assertRaises(el.LogRefused) as ctx:
            el.append_entry(self.log, fixture("exp-0001.json"))
        self.assertIn("existing log is invalid", str(ctx.exception))
        self.assertEqual(self.log.read_bytes(), before)

        self.log.write_text(el.canonical_line(fixture("exp-0001.json")), encoding="utf-8")  # no trailing newline
        before = self.log.read_bytes()
        with self.assertRaises(el.LogRefused) as ctx:
            el.append_entry(self.log, fixture("exp-0002.json"))
        self.assertIn("does not end with a newline", str(ctx.exception))
        self.assertEqual(self.log.read_bytes(), before)

    def test_append_to_an_existing_empty_file_is_allowed(self):
        self.log.parent.mkdir(parents=True, exist_ok=True)
        self.log.write_text("", encoding="utf-8")
        el.append_entry(self.log, fixture("exp-0001.json"))
        self.assertEqual(el.verify_log(self.log)["entries"], 1)

    def test_append_canonicalises_field_and_metric_order(self):
        messy = {
            "notes": "n", "verdict": "inconclusive", "metrics": {"z": 1, "a": 2.5, "m": 3},
            "data_snapshot": "s", "change": "c", "hypothesis": "h", "date": "2025-01-02", "id": "exp-9999",
        }
        el.append_entry(self.log, messy)
        line = self.log.read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(line, el.canonical_line(messy))
        self.assertTrue(line.startswith('{"id":"exp-9999","date":"2025-01-02","hypothesis":"h","change":"c",'
                                         '"data_snapshot":"s","metrics":{"a":2.5,"m":3,"z":1},"verdict":'))
        self.assertNotIn(": ", line)  # compact single-line JSON

    def test_module_offers_no_rewrite_or_delete_helper(self):
        for name in ("delete_entry", "rewrite_log", "truncate_log", "remove_entry"):
            self.assertFalse(hasattr(el, name), name)

    def test_source_only_opens_logs_in_append_mode(self):
        source = (SCRIPTS / "experiment_log.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        modes = []
        forbidden_calls = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id == "open":
                    self.assertGreaterEqual(len(node.args), 2)
                    modes.append(ast.literal_eval(node.args[1]))
                if isinstance(node.func, ast.Attribute) and node.func.attr in {
                    "unlink", "write_text", "write_bytes", "remove", "rename", "rmdir"
                }:
                    forbidden_calls.append(node.func.attr)
        self.assertEqual(modes, ["a"])
        self.assertEqual(forbidden_calls, [])


class VerifyAndListTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = Path(self.tmp.name) / "experiment_log.jsonl"
        for name in ("exp-0001.json", "exp-0002.json", "exp-0003.json"):
            el.append_entry(self.log, fixture(name))
        self.good_text = self.log.read_text(encoding="utf-8")

    def test_verify_ok(self):
        result = el.verify_log(self.log)
        self.assertTrue(result["ok"])
        self.assertEqual(result["entries"], 3)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["schema"], "lorn.experiment-log-verify/1.0")

    def test_verify_catches_tampering(self):
        cases = {
            "duplicate id": (self.good_text.replace('"id":"exp-0003"', '"id":"exp-0001"', 1), "duplicate id"),
            "not valid JSON": (self.good_text + "{oops\n", "not valid JSON"),
            "missing field": (self.good_text + '{"id":"exp-0004","date":"2025-01-14"}\n', "missing field"),
            "blank line": (self.good_text.replace("\n", "\n\n", 1), "blank line"),
            "bad verdict": (self.good_text.replace('"verdict":"rejected"', '"verdict":"maybe"', 1),
                            "verdict must be one of"),
        }
        for label, (text, needle) in cases.items():
            self.log.write_text(text, encoding="utf-8")
            result = el.verify_log(self.log)
            self.assertFalse(result["ok"], label)
            self.assertTrue(any(needle in error for error in result["errors"]), (label, result["errors"]))
            with self.assertRaises(el.LogRefused):
                el.load_entries(self.log)

    def test_verify_catches_missing_final_newline(self):
        self.log.write_text(self.good_text.rstrip("\n"), encoding="utf-8")
        result = el.verify_log(self.log)
        self.assertFalse(result["ok"])
        self.assertIn("does not end with a newline", result["errors"][0])

    def test_markdown_lists_entries_in_append_order_with_counts(self):
        md = el.to_markdown(el.load_entries(self.log))
        self.assertIn("Entries listed: 3 (promising 1, rejected 1, inconclusive 1)", md)
        positions = [md.index(f"| {i} |") for i in ("exp-0001", "exp-0002", "exp-0003")]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("mean_ic=0.968692", md)
        self.assertIn("n_dates=4", md)
        self.assertIn("| exp-0002 | 2025-01-10 | rejected |", md)
        self.assertIn("do not retry unchanged", md)

    def test_list_filters_by_verdict(self):
        entries = el.load_entries(self.log)
        rejected = [e for e in entries if e["verdict"] == "rejected"]
        self.assertEqual([e["id"] for e in rejected], ["exp-0002"])
        md = el.to_markdown(rejected)
        self.assertIn("Entries listed: 1 (promising 0, rejected 1, inconclusive 0)", md)
        self.assertNotIn("exp-0001", md)

    def test_markdown_escapes_pipes_and_newlines(self):
        entry = copy.deepcopy(fixture("exp-0001.json"))
        entry["notes"] = "line one\nline two | pipe"
        text = el.to_markdown([entry])
        self.assertIn("line one line two \\| pipe", text)


class CliTest(unittest.TestCase):
    def test_cli_append_verify_list_roundtrip_and_determinism(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = [Path(tmp) / "a.jsonl", Path(tmp) / "b.jsonl"]
            for log in logs:
                for name in ("exp-0001.json", "exp-0002.json", "exp-0003.json"):
                    proc = run_cli("append", str(log), str(EXPERIMENTS / name))
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stdout.strip(), "appended exp-0003 (inconclusive)")
            self.assertEqual(logs[0].read_bytes(), logs[1].read_bytes())

            proc = run_cli("verify", str(logs[0]))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(proc.stdout.startswith("OK: 3 entries (promising 1, rejected 1, inconclusive 1) in "))

            proc = run_cli("verify", str(logs[0]), "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(json.loads(proc.stdout)["ok"])

            proc = run_cli("list", str(logs[0]))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("| exp-0001 |", proc.stdout)
            self.assertIn("| exp-0003 |", proc.stdout)

            proc = run_cli("list", str(logs[0]), "--verdict", "rejected", "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual([e["id"] for e in data], ["exp-0002"])

    def test_cli_append_from_stdin(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "log.jsonl"
            raw = (EXPERIMENTS / "exp-0001.json").read_text(encoding="utf-8")
            proc = run_cli("append", str(log), "-", stdin_text=raw)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(el.load_entries(log)[0]["id"], "exp-0001")

    def test_cli_refuses_invalid_and_duplicate_entries_without_touching_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            log = tmp_path / "log.jsonl"
            bad = tmp_path / "bad.json"
            entry = fixture("exp-0001.json")
            entry["verdict"] = "great"
            bad.write_text(json.dumps(entry), encoding="utf-8")
            proc = run_cli("append", str(log), str(bad))
            self.assertEqual(proc.returncode, 3)
            self.assertIn("refused: invalid entry:", proc.stderr)
            self.assertFalse(log.exists())

            syntax = tmp_path / "syntax.json"
            syntax.write_text("{oops", encoding="utf-8")
            proc = run_cli("append", str(log), str(syntax))
            self.assertEqual(proc.returncode, 3)
            self.assertIn("not valid JSON", proc.stderr)

            proc = run_cli("append", str(log), str(EXPERIMENTS / "exp-0001.json"))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            before = log.read_bytes()
            proc = run_cli("append", str(log), str(EXPERIMENTS / "exp-0001.json"))
            self.assertEqual(proc.returncode, 3)
            self.assertIn("duplicate id 'exp-0001'", proc.stderr)
            self.assertEqual(log.read_bytes(), before)

    def test_cli_verify_failures_and_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            proc = run_cli("verify", str(tmp_path / "missing.jsonl"))
            self.assertEqual(proc.returncode, 3)
            self.assertIn("log not found", proc.stderr)
            proc = run_cli("list", str(tmp_path / "missing.jsonl"))
            self.assertEqual(proc.returncode, 3)

            log = tmp_path / "log.jsonl"
            log.write_text("{broken\n", encoding="utf-8")
            proc = run_cli("verify", str(log))
            self.assertEqual(proc.returncode, 3)
            self.assertIn("FAIL: 1 problem(s)", proc.stderr)
            proc = run_cli("verify", str(log), "--json")
            self.assertEqual(proc.returncode, 3)
            self.assertFalse(json.loads(proc.stdout)["ok"])

            proc = run_cli("append", str(log), str(EXPERIMENTS / "exp-0001.json"))
            self.assertEqual(proc.returncode, 3)
            self.assertIn("existing log is invalid", proc.stderr)

            proc = run_cli("append", str(tmp_path / "new.jsonl"), str(tmp_path / "missing_entry.json"))
            self.assertEqual(proc.returncode, 2)

            proc = run_cli("delete", str(log))
            self.assertEqual(proc.returncode, 2)  # no delete command exists


if __name__ == "__main__":
    unittest.main()
