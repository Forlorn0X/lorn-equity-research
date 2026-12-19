"""Tests for scripts/backtest_hygiene.py: PASS/FAIL per rule on a config."""
from __future__ import annotations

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
FIXTURES = HERE / "fixtures"
sys.path.insert(0, str(SCRIPTS))
import backtest_hygiene as bh  # noqa: E402


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def run_cli(*args: str) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(SCRIPTS / "backtest_hygiene.py"), *args]
    return subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=120)


def status_map(result: dict) -> dict[str, str]:
    return {r["rule"]: r["status"] for r in result["rules"]}


def detail_for(result: dict, rule: str) -> str:
    return next(r["detail"] for r in result["rules"] if r["rule"] == rule)


class CleanConfigTest(unittest.TestCase):
    def test_clean_fixture_passes_all_seven_rules_in_order(self):
        result = bh.check_config(load("backtest_clean.json"))
        self.assertEqual(result["schema"], "lorn.backtest-hygiene/1.0")
        self.assertEqual(result["name"], "synthetic_revision_top_half")
        self.assertEqual(result["status"], "PASS")
        self.assertEqual((result["passed"], result["failed"]), (7, 0))
        self.assertEqual([r["rule"] for r in result["rules"]], bh.RULE_NAMES)
        self.assertEqual(set(status_map(result).values()), {"PASS"})
        self.assertEqual(detail_for(result, "period_defined"), "period 2025-01-02 to 2025-06-30")
        self.assertIn("366 calendar day(s) before start for 20 lookback bar(s)",
                      detail_for(result, "data_history_covers_lookback"))
        self.assertEqual(detail_for(result, "rebalance_within_data_frequency"),
                         "weekly rebalance every 5 bar(s) on daily data")
        self.assertIn("= 15 bps", detail_for(result, "costs_declared"))
        self.assertEqual(detail_for(result, "no_same_bar_trade"), "execution lag 1 bar(s) after the signal")
        self.assertIn("universe defined as of 2024-12-31", detail_for(result, "universe_point_in_time"))
        self.assertEqual(detail_for(result, "delisted_names_retained"), "delisting.retain_delisted is true")

    def test_name_defaults_and_borrow_is_optional(self):
        cfg = load("backtest_clean.json")
        cfg.pop("name")
        cfg["costs"].pop("borrow_bps")
        result = bh.check_config(cfg)
        self.assertEqual(result["name"], "(unnamed)")
        self.assertEqual(result["status"], "PASS")
        self.assertIn("borrow 0 bps = 15 bps", detail_for(result, "costs_declared"))

    def test_universe_as_of_on_period_start_is_allowed(self):
        cfg = load("backtest_clean.json")
        cfg["universe"]["as_of"] = "2025-01-02"
        self.assertEqual(status_map(bh.check_config(cfg))["universe_point_in_time"], "PASS")

    def test_lag_of_two_bars_and_monthly_rebalance_are_allowed(self):
        cfg = load("backtest_clean.json")
        cfg["signal"]["execution_lag_bars"] = 2
        cfg["rebalance"] = {"frequency": "monthly", "every_bars": 21}
        self.assertEqual(bh.check_config(cfg)["status"], "PASS")


class FlaggedConfigTest(unittest.TestCase):
    def test_flagged_fixture_fails_six_rules_with_reasons(self):
        result = bh.check_config(load("backtest_flagged.json"))
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual((result["passed"], result["failed"]), (1, 6))
        self.assertEqual(status_map(result), {
            "period_defined": "PASS",
            "data_history_covers_lookback": "FAIL",
            "rebalance_within_data_frequency": "FAIL",
            "costs_declared": "FAIL",
            "no_same_bar_trade": "FAIL",
            "universe_point_in_time": "FAIL",
            "delisted_names_retained": "FAIL",
        })
        self.assertIn("data ends 2025-05-30, before period end 2025-06-30",
                      detail_for(result, "data_history_covers_lookback"))
        self.assertIn("needs at least 600 at monthly frequency",
                      detail_for(result, "data_history_covers_lookback"))
        self.assertIn("daily is finer than data frequency monthly",
                      detail_for(result, "rebalance_within_data_frequency"))
        self.assertIn("total cost is 0 bps", detail_for(result, "costs_declared"))
        self.assertIn("trades on the bar that produced it", detail_for(result, "no_same_bar_trade"))
        self.assertIn("point_in_time must be true", detail_for(result, "universe_point_in_time"))
        self.assertIn("after period start", detail_for(result, "universe_point_in_time"))
        self.assertIn("definition is missing or empty", detail_for(result, "universe_point_in_time"))
        self.assertIn("dropping delisted names flatters returns",
                      detail_for(result, "delisted_names_retained"))


class RuleByRuleTest(unittest.TestCase):
    def setUp(self):
        self.clean = load("backtest_clean.json")

    def mutate(self, fn) -> dict:
        cfg = copy.deepcopy(self.clean)
        fn(cfg)
        return bh.check_config(cfg)

    def assertFails(self, rule: str, fn, needle: str):
        result = self.mutate(fn)
        self.assertEqual(status_map(result)[rule], "FAIL", result)
        self.assertIn(needle, detail_for(result, rule))
        return result

    def test_period_rule(self):
        self.assertFails("period_defined", lambda c: c["period"].update(start="2025-07-01"), "is not before period.end")
        self.assertFails("period_defined", lambda c: c["period"].update(start="2025-01-02", end="2025-01-02"),
                         "is not before period.end")
        self.assertFails("period_defined", lambda c: c["period"].pop("start"), "period.start is missing")
        self.assertFails("period_defined", lambda c: c["period"].update(end="not-a-date"), "period.end is missing")

    def test_data_history_rule(self):
        self.assertFails("data_history_covers_lookback", lambda c: c["data"].update(start="2025-01-02"),
                         "only 0 calendar day(s) of history")
        self.assertFails("data_history_covers_lookback", lambda c: c["data"].update(start="2024-12-20"),
                         "only 13 calendar day(s) of history")
        self.assertFails("data_history_covers_lookback", lambda c: c["data"].update(end="2025-06-27"),
                         "before period end")
        self.assertFails("data_history_covers_lookback", lambda c: c["data"].update(start="2025-01-03"),
                         "after period start")
        self.assertFails("data_history_covers_lookback", lambda c: c["lookback"].update(bars=0),
                         "lookback.bars must be a positive integer")
        self.assertFails("data_history_covers_lookback", lambda c: c.pop("lookback"),
                         "lookback.bars must be a positive integer")

    def test_weekly_lookback_with_short_history_fails(self):
        def fn(c):
            c["data"]["frequency"] = "weekly"
            c["data"]["start"] = "2024-12-01"
            c["rebalance"] = {"frequency": "weekly", "every_bars": 1}
        result = self.mutate(fn)
        self.assertEqual(status_map(result)["data_history_covers_lookback"], "FAIL")
        self.assertIn("needs at least 140 at weekly frequency", detail_for(result, "data_history_covers_lookback"))

    def test_rebalance_rule(self):
        def daily_rebalance_on_weekly_data(c):
            c["data"]["frequency"] = "weekly"
            c["rebalance"]["frequency"] = "daily"

        self.assertFails("rebalance_within_data_frequency", daily_rebalance_on_weekly_data,
                         "finer than data frequency weekly")
        self.assertFails("rebalance_within_data_frequency", lambda c: c["data"].update(frequency="monthly"),
                         "finer than data frequency monthly")
        self.assertFails("rebalance_within_data_frequency", lambda c: c["rebalance"].update(every_bars=0),
                         "every_bars must be a positive integer")
        self.assertFails("rebalance_within_data_frequency", lambda c: c["rebalance"].update(every_bars="5"),
                         "every_bars must be a positive integer")
        self.assertFails("rebalance_within_data_frequency", lambda c: c["rebalance"].update(frequency="hourly"),
                         "rebalance.frequency must be daily, weekly or monthly")
        self.assertFails("rebalance_within_data_frequency", lambda c: c["data"].update(frequency="quarterly"),
                         "data.frequency must be daily, weekly or monthly")

    def test_coarser_rebalance_on_slower_data_passes(self):
        cfg = copy.deepcopy(self.clean)
        cfg["rebalance"] = {"frequency": "monthly", "every_bars": 21}
        self.assertEqual(status_map(bh.check_config(cfg))["rebalance_within_data_frequency"], "PASS")
        cfg["data"]["frequency"] = "weekly"
        cfg["rebalance"] = {"frequency": "monthly", "every_bars": 4}
        self.assertEqual(status_map(bh.check_config(cfg))["rebalance_within_data_frequency"], "PASS")

    def test_both_rebalance_directions(self):
        cfg = copy.deepcopy(self.clean)
        cfg["rebalance"]["frequency"] = "daily"
        cfg["data"]["frequency"] = "daily"
        self.assertEqual(status_map(bh.check_config(cfg))["rebalance_within_data_frequency"], "PASS")
        cfg["rebalance"]["frequency"] = "weekly"
        cfg["data"]["frequency"] = "weekly"
        cfg["rebalance"]["every_bars"] = 2
        self.assertEqual(status_map(bh.check_config(cfg))["rebalance_within_data_frequency"], "PASS")

    def test_costs_rule(self):
        self.assertFails("costs_declared", lambda c: c["costs"].pop("commission_bps"), "costs.commission_bps is missing")
        self.assertFails("costs_declared", lambda c: c["costs"].update(slippage_bps=-1), "must not be negative")
        self.assertFails("costs_declared", lambda c: c["costs"].update(commission_bps=0, slippage_bps=0),
                         "total cost is 0 bps")
        self.assertFails("costs_declared", lambda c: c["costs"].update(borrow_bps=-0.5), "must not be negative")
        self.assertFails("costs_declared", lambda c: c.pop("costs"), "costs.commission_bps is missing")
        self.assertFails("costs_declared", lambda c: c["costs"].update(commission_bps="5"), "must be a finite number")
        self.assertFails("costs_declared", lambda c: c["costs"].update(commission_bps=True), "must be a finite number")
        self.assertFails("costs_declared", lambda c: c["costs"].update(slippage_bps=float("nan")),
                         "must be a finite number")
        self.assertFails("costs_declared", lambda c: c["costs"].update(commission_bps=10 ** 400),
                         "must be a finite number")
        cfg = copy.deepcopy(self.clean)
        cfg["costs"] = {"commission_bps": 5, "slippage_bps": 0}
        self.assertEqual(status_map(bh.check_config(cfg))["costs_declared"], "PASS")

    def test_same_bar_rule(self):
        self.assertFails("no_same_bar_trade", lambda c: c["signal"].update(execution_lag_bars=0),
                         "trades on the bar that produced it")
        self.assertFails("no_same_bar_trade", lambda c: c["signal"].update(execution_lag_bars=-1), "trades on the bar")
        self.assertFails("no_same_bar_trade", lambda c: c["signal"].update(execution_lag_bars=1.0),
                         "must be an integer")
        self.assertFails("no_same_bar_trade", lambda c: c["signal"].update(execution_lag_bars="1"),
                         "must be an integer")
        self.assertFails("no_same_bar_trade", lambda c: c["signal"].pop("execution_lag_bars"),
                         "must be an integer")
        self.assertFails("no_same_bar_trade", lambda c: c.update(signal=None), "must be an integer")

    def test_universe_rule(self):
        self.assertFails("universe_point_in_time", lambda c: c["universe"].update(point_in_time=False),
                         "point_in_time must be true")
        self.assertFails("universe_point_in_time", lambda c: c["universe"].update(point_in_time="true"),
                         "point_in_time must be true")
        self.assertFails("universe_point_in_time", lambda c: c["universe"].update(as_of="2025-01-03"),
                         "after period start")
        self.assertFails("universe_point_in_time", lambda c: c["universe"].pop("as_of"), "as_of is missing")
        self.assertFails("universe_point_in_time", lambda c: c["universe"].update(as_of="2024-02-30"), "as_of is missing")
        self.assertFails("universe_point_in_time", lambda c: c["universe"].update(definition=""),
                         "definition is missing or empty")
        self.assertFails("universe_point_in_time", lambda c: c["universe"].update(definition="   "),
                         "definition is missing or empty")
        self.assertFails("universe_point_in_time", lambda c: c["universe"].pop("definition"),
                         "definition is missing or empty")

    def test_delisting_rule(self):
        self.assertFails("delisted_names_retained", lambda c: c["delisting"].update(retain_delisted=False),
                         "dropping delisted names flatters returns")
        self.assertFails("delisted_names_retained", lambda c: c["delisting"].update(retain_delisted="yes"),
                         "must be true")
        self.assertFails("delisted_names_retained", lambda c: c.pop("delisting"), "must be true")


class OutputAndCliTest(unittest.TestCase):
    def test_markdown_table_has_one_row_per_rule_and_no_hidden_score(self):
        result = bh.check_config(load("backtest_flagged.json"))
        md = bh.to_markdown(result)
        self.assertTrue(md.startswith("# Backtest hygiene: flagged_rebalancing_august_hindsight"))
        self.assertIn("Overall: **FAIL** (1 PASS, 6 FAIL)", md)
        table_rows = [line for line in md.splitlines() if line.startswith("| `")]
        self.assertEqual(len(table_rows), 7)
        for rule in bh.RULE_NAMES:
            self.assertIn(f"| `{rule}` |", md)
        for row in result["rules"]:
            self.assertIn(row["status"], {"PASS", "FAIL"})
        self.assertNotIn("score", json.dumps(result).lower())

    def test_cli_clean_passes_exit_zero_and_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            for out in (a, b):
                proc = run_cli(str(FIXTURES / "backtest_clean.json"),
                               "--out-json", str(out / "hygiene.json"), "--out-md", str(out / "hygiene.md"))
                self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual((a / "hygiene.json").read_bytes(), (b / "hygiene.json").read_bytes())
            self.assertEqual((a / "hygiene.md").read_bytes(), (b / "hygiene.md").read_bytes())
            data = json.loads((a / "hygiene.json").read_text(encoding="utf-8"))
            self.assertEqual(data["status"], "PASS")
            self.assertEqual(data["passed"], 7)
            self.assertEqual(len(data["rules"]), 7)

    def test_cli_flagged_exits_one_but_still_prints_every_rule(self):
        proc = run_cli(str(FIXTURES / "backtest_flagged.json"))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Overall: **FAIL** (1 PASS, 6 FAIL)", proc.stdout)
        self.assertEqual(proc.stdout.count("| FAIL |"), 6)
        self.assertEqual(proc.stdout.count("| PASS |"), 1)
        proc_json = run_cli(str(FIXTURES / "backtest_flagged.json"), "--json")
        self.assertEqual(proc_json.returncode, 1)
        data = json.loads(proc_json.stdout)
        self.assertEqual(data["failed"], 6)

    def test_cli_bad_input_returns_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            broken = tmp_path / "broken.json"
            broken.write_text("{not json", encoding="utf-8")
            proc = run_cli(str(broken))
            self.assertEqual(proc.returncode, 2)
            self.assertIn("not valid JSON", proc.stderr)
            array = tmp_path / "array.json"
            array.write_text("[1, 2, 3]", encoding="utf-8")
            proc = run_cli(str(array))
            self.assertEqual(proc.returncode, 2)
            self.assertIn("must be a JSON object", proc.stderr)
            proc = run_cli(str(tmp_path / "missing.json"))
            self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
