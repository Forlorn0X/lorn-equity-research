"""Tests for scripts/factor_stats.py.

Hand-checked fixture (tests/fixtures/hand_checked.csv), 5 names on 3 dates,
factor values 1..5, horizon 1:

  2025-01-02  returns 0.01..0.05          -> IC = 1,        RankIC = 1
  2025-01-03  returns 0.05..0.01          -> IC = -1,       RankIC = -1
  2025-01-06  returns 0.01,0.02,0.03,0.04,0.50
      x centered [-2,-1,0,1,2] (sumsq 10)
      y mean 0.12, centered [-0.11,-0.10,-0.09,-0.08,0.38] (sumsq 0.1810)
      dot = 0.22 + 0.10 - 0.08 + 0.76 = 1.00
      IC = 1.00 / sqrt(10 * 0.1810) = 1 / sqrt(1.81) = 0.7432941462 -> 0.743294
      ranks are still increasing, so RankIC = 1 (the outlier exposes the gap)

  IC series  [1, -1, 0.743294] -> mean = 0.247764667 -> 0.247765
  RankIC series [1, -1, 1]     -> mean = 0.333333, sample std = 2/sqrt(3) = 1.1547005
  RankICIR = (1/3) / (2/sqrt(3)) = sqrt(3)/6 = 0.288675, t = RankICIR*sqrt(3) = 0.5
"""
from __future__ import annotations

import json
import math
import statistics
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
import factor_stats  # noqa: E402


def run_cli(*args: str) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(SCRIPTS / "factor_stats.py"), *args]
    return subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=120)


def compute_file(name: str, **kwargs) -> dict:
    rows = factor_stats.read_rows((FIXTURES / name).read_text(encoding="utf-8"))
    return factor_stats.compute(rows, **kwargs)


class HandCheckedTest(unittest.TestCase):
    def setUp(self):
        self.result = compute_file("hand_checked.csv")
        self.factor = self.result["factors"][0]
        self.h = self.factor["stats_by_horizon"]["1"]

    def test_ic_and_rank_ic_match_hand_calculation(self):
        series = [(r["date"], r["ic"], r["rank_ic"]) for r in self.h["ic_series"]]
        self.assertEqual(series, [
            ("2025-01-02", 1.0, 1.0),
            ("2025-01-03", -1.0, -1.0),
            ("2025-01-06", 0.743294, 1.0),
        ])
        self.assertEqual(self.h["ic_series"][2]["n"], 5)

    def test_mean_std_icir_match_hand_calculation(self):
        ic_values = [1.0, -1.0, 0.743294]
        expected_mean = round(sum(ic_values) / 3, 6)
        expected_std = round(statistics.stdev(ic_values), 6)
        expected_icir = round((sum(ic_values) / 3) / statistics.stdev(ic_values), 6)
        self.assertEqual(expected_mean, 0.247765)
        ic = self.h["ic"]
        self.assertEqual(ic["mean"], expected_mean)
        self.assertEqual(ic["std"], expected_std)
        self.assertEqual(ic["icir"], expected_icir)
        self.assertEqual(ic["t_stat"], round((sum(ic_values) / 3) / statistics.stdev(ic_values) * math.sqrt(3), 6))
        self.assertEqual(ic["positive_share"], 0.666667)
        self.assertEqual(ic["n_dates"], 3)

        rank = self.h["rank_ic"]
        self.assertEqual(rank["mean"], 0.333333)
        self.assertEqual(rank["std"], 1.154701)
        self.assertEqual(rank["icir"], round(math.sqrt(3) / 6, 6))
        self.assertEqual(rank["icir"], 0.288675)
        self.assertEqual(rank["t_stat"], 0.5)
        self.assertEqual(rank["positive_share"], 0.666667)

    def test_coverage_and_decay_for_single_horizon(self):
        coverage = [(c["date"], c["rows"], c["valid"], c["coverage"]) for c in self.h["coverage_by_date"]]
        self.assertEqual(coverage, [
            ("2025-01-02", 5, 5, 1.0),
            ("2025-01-03", 5, 5, 1.0),
            ("2025-01-06", 5, 5, 1.0),
        ])
        self.assertEqual(self.factor["decay_base_horizon"], 1)
        self.assertEqual(self.factor["decay"], [{
            "horizon": 1, "mean_ic": 0.247765, "mean_rank_ic": 0.333333,
            "ic_change_vs_base": 0.0, "ic_ratio_vs_base": 1.0,
            "rank_ic_change_vs_base": 0.0, "rank_ic_ratio_vs_base": 1.0,
        }])
        self.assertEqual(self.result["warnings"], [])
        self.assertEqual(self.factor["warnings"], [])
        self.assertEqual(self.result["schema"], "lorn.factor-stats/1.0")
        self.assertEqual(self.result["input_rows"], 15)


class RankTiesTest(unittest.TestCase):
    def test_average_ranks_for_ties_match_hand_calculation(self):
        # factor [1,2,2,4,5] -> ranks [1,2.5,2.5,4,5]; returns 0.01..0.05 -> ranks [1..5]
        # Pearson: dot = 0.100, sumsq x = 10.80, sumsq y = 0.0010 -> 0.962250
        # Spearman: dot = 9.5, sumsq x = 9.5, sumsq y = 10 -> 9.5/sqrt(95) = 0.974679
        text = (
            "date,ticker,factor,forward_return\n"
            "2025-02-03,AAA,1,0.01\n"
            "2025-02-03,BBB,2,0.02\n"
            "2025-02-03,CCC,2,0.03\n"
            "2025-02-03,DDD,4,0.04\n"
            "2025-02-03,EEE,5,0.05\n"
        )
        result = factor_stats.compute(factor_stats.read_rows(text))
        h = result["factors"][0]["stats_by_horizon"]["1"]
        self.assertEqual(h["ic_series"][0]["ic"], round(0.10 / math.sqrt(0.0108), 6))
        self.assertEqual(h["ic_series"][0]["ic"], 0.96225)
        self.assertEqual(h["ic_series"][0]["rank_ic"], round(9.5 / math.sqrt(95), 6))
        self.assertEqual(h["ic_series"][0]["rank_ic"], 0.974679)
        self.assertEqual(result["factors"][0]["factor_name"], "factor")


class WarningsPanelTest(unittest.TestCase):
    def test_warnings_exclusions_and_coverage(self):
        result = compute_file("warnings_panel.csv", min_names=3)
        factor = result["factors"][0]
        warnings = factor["warnings"]
        self.assertEqual(warnings, sorted(warnings))
        self.assertTrue(any("2025-01-03 [h=1]: factor is constant across 5 valid names" in w for w in warnings))
        self.assertTrue(any("2025-01-06 [h=1]: 1 row(s) missing forward_return" in w for w in warnings))
        self.assertTrue(any("2025-01-06 [h=5]: 1 row(s) have window_days shorter than horizon 5" in w for w in warnings))
        self.assertTrue(any(w.startswith("horizon 5: overlapping forward-return windows") for w in warnings))
        self.assertTrue(any("distinct ticker count falls monotonically from 6 on 2025-01-02 to 4 on 2025-01-06" in w
                            for w in warnings))
        self.assertEqual(result["warnings"], [f"edge: {w}" for w in warnings])

        h1 = factor["stats_by_horizon"]["1"]
        self.assertEqual(h1["ic"]["n_dates"], 2)             # 2025-01-02 and 2025-01-06
        self.assertEqual(h1["ic"]["mean"], 1.0)
        self.assertEqual(h1["ic"]["std"], 0.0)
        self.assertIsNone(h1["ic"]["icir"])                   # zero variance -> undefined, not huge
        self.assertIsNone(h1["ic"]["t_stat"])
        self.assertEqual(h1["ic_series"], [
            {"date": "2025-01-02", "horizon": 1, "ic": 1.0, "rank_ic": 1.0, "n": 6},
            {"date": "2025-01-06", "horizon": 1, "ic": 1.0, "rank_ic": 1.0, "n": 3},
        ])
        self.assertEqual([(c["date"], c["rows"], c["valid"], c["coverage"]) for c in h1["coverage_by_date"]], [
            ("2025-01-02", 6, 6, 1.0),
            ("2025-01-03", 5, 5, 1.0),
            ("2025-01-06", 4, 3, 0.75),
        ])
        self.assertIsNone(h1["coverage_by_date"][1]["ic"])    # constant factor date excluded

        h5 = factor["stats_by_horizon"]["5"]
        self.assertEqual(h5["ic"]["n_dates"], 3)              # IC 1, -1, 1
        self.assertEqual(h5["ic"]["mean"], 0.333333)
        self.assertEqual(h5["ic"]["icir"], 0.288675)
        self.assertEqual(h5["ic"]["t_stat"], 0.5)
        self.assertEqual(h5["rank_ic"]["mean"], 0.333333)
        self.assertEqual([(c["date"], c["rows"], c["valid"], c["coverage"]) for c in h5["coverage_by_date"]], [
            ("2025-01-02", 6, 6, 1.0),
            ("2025-01-03", 5, 5, 1.0),
            ("2025-01-06", 4, 3, 0.75),                       # DDD excluded: window_days 3 < 5
        ])
        self.assertEqual(factor["mean_ic_by_horizon"], {"1": 1.0, "5": 0.333333})
        self.assertEqual(factor["decay_base_horizon"], 1)
        decay5 = factor["decay"][1]
        self.assertEqual(decay5["horizon"], 5)
        self.assertEqual(decay5["ic_change_vs_base"], -0.666667)
        self.assertEqual(decay5["ic_ratio_vs_base"], 0.333333)
        self.assertEqual(decay5["rank_ic_change_vs_base"], -0.666667)
        self.assertEqual(decay5["rank_ic_ratio_vs_base"], 0.333333)

    def test_default_min_names_excludes_thin_cross_sections(self):
        result = compute_file("warnings_panel.csv")          # default min_names=5
        factor = result["factors"][0]
        low = [w for w in factor["warnings"] if "fewer than minimum 5" in w]
        self.assertEqual(len(low), 2)                         # both horizons on 2025-01-06
        self.assertTrue(any(w.startswith("2025-01-06 [h=1]: only 3 valid name(s)") for w in low))
        self.assertTrue(any(w.startswith("2025-01-06 [h=5]: only 3 valid name(s)") for w in low))
        h1 = factor["stats_by_horizon"]["1"]
        self.assertEqual(h1["ic"]["n_dates"], 1)
        self.assertEqual(h1["ic"]["mean"], 1.0)
        self.assertIsNone(h1["coverage_by_date"][2]["ic"])

    def test_ticker_gap_warns_without_survivorship_flag(self):
        dates = ["2025-01-02", "2025-01-03", "2025-01-06"]
        tickers = ["AAA", "BBB", "CCC", "DDD", "EEE"]
        lines = ["date,ticker,factor,forward_return"]
        for day in dates:
            for i, tkr in enumerate(tickers, start=1):
                if day == "2025-01-03" and tkr == "BBB":
                    continue
                ret = i * 0.01
                lines.append(f"{day},{tkr},{i},{ret:.2f}")
        result = factor_stats.compute(factor_stats.read_rows("\n".join(lines) + "\n"), min_names=4)
        warnings = result["factors"][0]["warnings"]
        self.assertEqual(warnings, ["ticker BBB has no row on 1 date(s) between 2025-01-02 and 2025-01-06"])
        h1 = result["factors"][0]["stats_by_horizon"]["1"]
        self.assertEqual(h1["ic"]["n_dates"], 3)
        self.assertEqual(h1["ic"]["mean"], 1.0)
        self.assertEqual([s["ic"] for s in h1["ic_series"]], [1.0, 1.0, 1.0])


class MultipleFactorsAndHorizonsTest(unittest.TestCase):
    def test_factors_sorted_and_scored_independently(self):
        result = compute_file("factors.csv")
        self.assertEqual(result["input_rows"], 96)
        self.assertEqual([f["factor_name"] for f in result["factors"]], ["earnings_revision", "price_momentum"])
        self.assertEqual(result["min_names"], 5)
        for factor in result["factors"]:
            self.assertEqual(factor["rows"], 48)
            self.assertEqual(factor["horizons"], ["1", "5"])
            self.assertEqual(factor["decay_base_horizon"], 1)
            self.assertEqual(len(factor["decay"]), 2)
            self.assertEqual(factor["decay"][0]["ic_ratio_vs_base"], 1.0)
        pm = result["factors"][1]
        self.assertEqual(pm["stats_by_horizon"]["5"]["coverage_by_date"][-1]["date"], "2025-01-07")
        self.assertEqual(pm["stats_by_horizon"]["5"]["coverage_by_date"][-1]["rows"], 6)
        self.assertEqual(pm["stats_by_horizon"]["5"]["coverage_by_date"][-1]["valid"], 5)
        self.assertEqual(pm["stats_by_horizon"]["5"]["coverage_by_date"][-1]["coverage"], 0.833333)
        self.assertTrue(any("price_momentum: 2025-01-07 [h=5]: 1 row(s) missing forward_return" in w
                            for w in result["warnings"]))

    def test_horizon_filter_restricts_factors_and_output(self):
        result = compute_file("factors.csv", horizons=[1])
        self.assertEqual([f["horizons"] for f in result["factors"]], [["1"], ["1"]])
        self.assertEqual(result["horizons_filter"], [1])
        self.assertEqual(result["factors"][0]["mean_ic_by_horizon"], {"1": result["factors"][0]["mean_ic_by_horizon"]["1"]})
        text = factor_stats.to_markdown(result)
        self.assertIn("| 1 |", text)
        self.assertNotIn("horizon 5", text)

    def test_factor_name_defaults_when_column_absent(self):
        text = "date,ticker,factor,forward_return\n2025-01-02,AAA,1,0.01\n2025-01-02,BBB,2,0.02\n"
        result = factor_stats.compute(factor_stats.read_rows(text, default_factor_name="custom_label"))
        self.assertEqual(result["factors"][0]["factor_name"], "custom_label")
        rows = factor_stats.read_rows(text)
        self.assertEqual(factor_stats.compute(rows)["factors"][0]["factor_name"], "factor")


class RefusalTest(unittest.TestCase):
    def assertRefused(self, text: str, needle: str):
        with self.assertRaises(factor_stats.InputRefused) as ctx:
            factor_stats.read_rows(text)
        self.assertIn(needle, str(ctx.exception))

    def test_duplicate_key_is_refused(self):
        text = (FIXTURES / "hand_checked.csv").read_text(encoding="utf-8")
        with self.assertRaises(factor_stats.InputRefused) as ctx:
            factor_stats.read_rows(text + "2025-01-02,AAA,1,hand_factor,1,0.01,1\n")
        self.assertIn("duplicate row", str(ctx.exception))
        self.assertIn("ticker=AAA", str(ctx.exception))

    def test_missing_required_column_is_refused(self):
        self.assertRefused("date,ticker,factor\n2025-01-02,AAA,1\n", "missing column(s): forward_return")

    def test_bad_date_number_horizon_and_window_are_refused(self):
        base = "date,ticker,factor,factor_name,horizon,forward_return,window_days\n"
        self.assertRefused(base + "2025-13-40,AAA,1,f,1,0.01,1\n", "unreadable date")
        self.assertRefused(base + "2025-01-02,AAA,abc,f,1,0.01,1\n", "factor is not numeric")
        self.assertRefused(base + "2025-01-02,AAA,1,f,1,inf,1\n", "must be finite")
        self.assertRefused(base + "2025-01-02,AAA,1,f,0,0.01,1\n", "horizon must be a positive integer")
        self.assertRefused(base + "2025-01-02,AAA,1,f,1,0.01,0\n", "window_days must be a positive integer")
        self.assertRefused(base + "2025-01-02,AAA,1,,1,0.01,1\n", "blank factor_name")
        self.assertRefused(base + ",AAA,1,f,1,0.01,1\n", "unreadable date")
        self.assertRefused(base + "2025-01-02,,1,f,1,0.01,1\n", "row without a ticker")

    def test_header_only_and_no_header_are_refused(self):
        self.assertRefused("date,ticker,factor,forward_return\n", "no data rows")
        self.assertRefused("", "no header row")

    def test_blank_na_and_nan_are_missing_not_refused(self):
        text = (
            "date,ticker,factor,forward_return\n"
            "2025-01-02,AAA,1,0.01\n"
            "2025-01-02,BBB,2,NA\n"
            "2025-01-02,CCC,,0.03\n"
            "2025-01-02,DDD,4,nan\n"
            "2025-01-02,EEE,5,0.05\n"
        )
        rows = factor_stats.read_rows(text)
        self.assertEqual(len(rows), 5)
        self.assertIsNone(rows[1]["forward_return"])
        self.assertIsNone(rows[2]["factor"])
        self.assertIsNone(rows[3]["forward_return"])


class CliTest(unittest.TestCase):
    def test_cli_json_and_markdown_are_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            for out in (a, b):
                proc = run_cli(str(FIXTURES / "hand_checked.csv"),
                               "--out-json", str(out / "stats.json"), "--out-md", str(out / "stats.md"))
                self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual((a / "stats.json").read_bytes(), (b / "stats.json").read_bytes())
            self.assertEqual((a / "stats.md").read_bytes(), (b / "stats.md").read_bytes())
            data = json.loads((a / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(data["factors"][0]["stats_by_horizon"]["1"]["ic"]["mean"], 0.247765)
            md = (a / "stats.md").read_text(encoding="utf-8")
            self.assertIn("# Factor statistics (lorn.factor-stats/1.0)", md)
            self.assertIn("| 1 | 3 | 0.2478 |", md)
            self.assertIn("Coverage per date:", md)
            self.assertIn("Warnings:\n- none", md)

    def test_cli_stdout_modes_and_horizon_filter(self):
        proc = run_cli(str(FIXTURES / "hand_checked.csv"), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["schema"], "lorn.factor-stats/1.0")
        proc_md = run_cli(str(FIXTURES / "hand_checked.csv"))
        self.assertEqual(proc_md.returncode, 0, proc_md.stderr)
        self.assertTrue(proc_md.stdout.startswith("# Factor statistics"))
        proc_h = run_cli(str(FIXTURES / "factors.csv"), "--horizons", "5", "--json")
        self.assertEqual(proc_h.returncode, 0, proc_h.stderr)
        data = json.loads(proc_h.stdout)
        self.assertEqual([f["horizons"] for f in data["factors"]], [["5"], ["5"]])
        self.assertTrue(all(f["mean_ic_by_horizon"].get("1") is None for f in data["factors"]))
        self.assertTrue(all("1" not in f["mean_ic_by_horizon"] for f in data["factors"]))

    def test_cli_exit_codes(self):
        proc = run_cli(str(FIXTURES / "does_not_exist.csv"))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("error:", proc.stderr)
        proc = run_cli(str(FIXTURES / "factors.csv"), "--horizons", "99")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("refused:", proc.stderr)
        proc = run_cli(str(FIXTURES / "factors.csv"), "--min-names", "1")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("--min-names", proc.stderr)
        proc = run_cli(str(FIXTURES / "factors.csv"), "--horizons", "x")
        self.assertEqual(proc.returncode, 2)
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.csv"
            bad.write_text("date,ticker,factor,forward_return\n2025-01-02,AAA,1,0.01\n2025-01-02,AAA,2,0.02\n",
                           encoding="utf-8")
            proc = run_cli(str(bad))
            self.assertEqual(proc.returncode, 3)
            self.assertIn("refused: duplicate row", proc.stderr)

    def test_markdown_lists_every_factor_and_warning(self):
        md = factor_stats.to_markdown(compute_file("factors.csv"))
        self.assertIn("## earnings_revision", md)
        self.assertIn("## price_momentum", md)
        self.assertIn("Decay curve (base horizon: 1):", md)
        self.assertIn("Warnings:", md)
        self.assertIn("overlapping forward-return windows", md)
        self.assertIn("## All warnings", md)

    def test_rounding_of_reported_ic_is_consistent_with_summary(self):
        result = compute_file("hand_checked.csv")
        ics = [r["ic"] for r in result["factors"][0]["stats_by_horizon"]["1"]["ic_series"]]
        self.assertEqual(result["factors"][0]["stats_by_horizon"]["1"]["ic"]["mean"], round(sum(ics) / len(ics), 6))


if __name__ == "__main__":
    unittest.main()
