"""Tests for scripts/peer_screen.py (tidy peer table -> tiered ranked screen).

Fixtures are small hand-written CSVs in tests/fixtures/peer_screen/. The expected
rankings and composites in the clean-set test were computed by hand from the
ranks (1 = best, lower metric value first) before running the script:

    MIDI  ranks 1,1,5 -> total 7  -> 33.3   RALS  ranks 2,2,3 -> total 7  -> 33.3
    AMRT  ranks 3,3,4 -> total 10 -> 58.3   ACES  ranks 4,4,2 -> total 10 -> 58.3
    MAPI  ranks 5,5,1 -> total 11 -> 66.7
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
import peer_screen  # noqa: E402

FIXTURES = HERE / "fixtures" / "peer_screen"


def load(name: str) -> list[dict]:
    text = (FIXTURES / name).read_text(encoding="utf-8")
    return peer_screen.read_rows(text, peer_screen.INPUT_COLUMNS)


def run_cli(*args: str) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(ROOT / "scripts" / "peer_screen.py"), *args]
    return subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=120)


class CleanSetTest(unittest.TestCase):
    def test_tiers_and_composites_match_the_hand_computed_table(self):
        result = peer_screen.screen(load("clean_set.csv"), pass_pct=35, near_pct=25)
        table = [(r["rank"], r["ticker"], r["tier"], r["composite_pct"]) for r in result["rows"]]
        self.assertEqual(table, [
            (1, "MIDI", "pass", 33.3),
            (2, "RALS", "pass", 33.3),
            (3, "ACES", "near-miss", 58.3),
            (4, "AMRT", "near-miss", 58.3),
            (5, "MAPI", "fail", 66.7),
        ])
        self.assertEqual(result["counts"], {"pass": 2, "near-miss": 2, "fail": 1, "insufficient-data": 0})
        self.assertEqual(result["as_of"], "2025-12-31")
        self.assertFalse(result["fx_used"])

    def test_every_row_has_a_reason_and_ranks(self):
        result = peer_screen.screen(load("clean_set.csv"), pass_pct=35, near_pct=25)
        for row in result["rows"]:
            self.assertTrue(row["reason"], row)
            self.assertEqual(set(row["ranks"]), {"ev_ebitda", "pe", "roe"})
            self.assertIsNotNone(row["ranks"]["ev_ebitda"], row)

    def test_higher_is_better_flips_the_rank(self):
        rows = load("clean_set.csv")
        lower = peer_screen.screen(rows, metrics=["roe"], pass_pct=100, near_pct=0)
        higher = peer_screen.screen(rows, metrics=["roe"], higher_is_better=["roe"], pass_pct=100, near_pct=0)
        self.assertEqual(lower["rows"][0]["ticker"], "MAPI")   # lowest ROE ranks first
        self.assertEqual(higher["rows"][0]["ticker"], "MIDI")  # highest ROE ranks first

    def test_output_is_deterministic_across_runs(self):
        a = peer_screen.screen(load("clean_set.csv"))
        b = peer_screen.screen(load("clean_set.csv"))
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_markdown_table_lists_every_peer(self):
        md = peer_screen.to_markdown(peer_screen.screen(load("clean_set.csv")))
        for ticker in ("AMRT", "MIDI", "ACES", "RALS", "MAPI"):
            self.assertIn(f"| {ticker} |", md)
        self.assertIn("Counts:", md)


class MixedCurrencyTest(unittest.TestCase):
    def test_refuses_without_an_fx_table(self):
        with self.assertRaises(peer_screen.InputRefused) as ctx:
            peer_screen.screen(load("mixed_currency.csv"))
        self.assertIn("mixed currencies", str(ctx.exception))
        self.assertIn("THB", str(ctx.exception))

    def test_with_a_dated_fx_table_the_screen_runs(self):
        fx = peer_screen.read_rows((FIXTURES / "fx_table.csv").read_text(encoding="utf-8"),
                                   peer_screen.FX_COLUMNS)
        result = peer_screen.screen(load("mixed_currency.csv"), metrics=["ev_ebitda"], fx_rows=fx, pass_pct=100, near_pct=0)
        self.assertTrue(result["fx_used"])
        self.assertEqual(result["fx_rates"]["THB"], 470.5)
        cpall = next(r for r in result["rows"] if r["ticker"] == "CPALL")
        self.assertEqual(cpall["tier"], "pass")
        self.assertEqual(cpall["values"]["ev_ebitda"], 9.1)  # shown in its own currency, unconverted

    def test_a_stale_fx_rate_is_refused(self):
        fx = peer_screen.read_rows((FIXTURES / "fx_table_stale.csv").read_text(encoding="utf-8"),
                                   peer_screen.FX_COLUMNS)
        with self.assertRaises(peer_screen.InputRefused) as ctx:
            peer_screen.screen(load("mixed_currency.csv"), fx_rows=fx)
        self.assertIn("more than 45 days", str(ctx.exception))

    def test_one_peer_with_two_currencies_is_refused(self):
        rows = load("clean_set.csv") + [{
            "ticker": "AMRT", "exchange": "JK", "currency": "USD", "period_end": "2025-12-31",
            "metric": "ev_ebitda", "value": "0.35", "source": "vendor",
        }]
        with self.assertRaises(peer_screen.InputRefused) as ctx:
            peer_screen.screen(rows)
        self.assertIn("two currencies", str(ctx.exception))


class MixedPeriodTest(unittest.TestCase):
    def test_a_period_beyond_45_days_is_insufficient_not_screened(self):
        result = peer_screen.screen(load("mixed_period.csv"), metrics=["ev_ebitda"], pass_pct=100, near_pct=0)
        self.assertEqual(result["as_of"], "2026-06-30")
        tiers = {r["ticker"]: r["tier"] for r in result["rows"]}
        self.assertEqual(tiers, {"ACES": "pass", "AMRT": "insufficient-data", "MIDI": "insufficient-data"})
        amrt = next(r for r in result["rows"] if r["ticker"] == "AMRT")
        self.assertIn("181 days", amrt["reason"])
        self.assertIsNone(amrt["composite_pct"])

    def test_a_wider_tolerance_lets_them_screen(self):
        result = peer_screen.screen(load("mixed_period.csv"), metrics=["ev_ebitda"],
                                    period_tolerance_days=200, pass_pct=100, near_pct=0)
        self.assertEqual(result["counts"]["insufficient-data"], 0)


class MissingMetricTest(unittest.TestCase):
    def test_blank_value_is_never_imputed(self):
        result = peer_screen.screen(load("missing_metric.csv"), metrics=["ev_ebitda", "pe"], pass_pct=100, near_pct=0)
        midi = next(r for r in result["rows"] if r["ticker"] == "MIDI")
        self.assertEqual(midi["tier"], "insufficient-data")
        self.assertEqual(midi["reason"], "missing metric(s): pe")
        self.assertIsNone(midi["values"]["pe"])
        self.assertIsNone(midi["composite_pct"])

    def test_peer_with_all_metrics_still_screens(self):
        result = peer_screen.screen(load("missing_metric.csv"), metrics=["ev_ebitda", "pe"], pass_pct=100, near_pct=0)
        self.assertEqual({r["ticker"]: r["tier"] for r in result["rows"]},
                         {"AMRT": "pass", "ACES": "pass", "MIDI": "insufficient-data"})


class DuplicateTickerTest(unittest.TestCase):
    def test_same_ticker_and_metric_twice_is_refused(self):
        with self.assertRaises(peer_screen.InputRefused) as ctx:
            peer_screen.screen(load("duplicate_ticker.csv"), metrics=["ev_ebitda"])
        self.assertIn("duplicate metric ev_ebitda for AMRT", str(ctx.exception))


class InputValidationTest(unittest.TestCase):
    def test_missing_required_column_is_refused(self):
        with self.assertRaises(peer_screen.InputRefused) as ctx:
            peer_screen.read_rows("ticker,metric,value\nAMRT,pe,10\n", peer_screen.INPUT_COLUMNS)
        self.assertIn("currency", str(ctx.exception))

    def test_pass_plus_near_must_not_exceed_100(self):
        with self.assertRaises(peer_screen.InputRefused):
            peer_screen.screen(load("clean_set.csv"), pass_pct=60, near_pct=50)


class CliTest(unittest.TestCase):
    def test_cli_prints_the_markdown_table(self):
        proc = run_cli(str(FIXTURES / "clean_set.csv"), "--pass-pct", "35", "--near-pct", "25")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("| 1 | MIDI | JK | pass | 33.3 |", proc.stdout)

    def test_cli_json_matches_the_api(self):
        proc = run_cli(str(FIXTURES / "clean_set.csv"), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        cli = json.loads(proc.stdout)
        api = peer_screen.screen(load("clean_set.csv"))
        self.assertEqual(cli, api)

    def test_cli_exit_code_3_on_mixed_currency(self):
        proc = run_cli(str(FIXTURES / "mixed_currency.csv"))
        self.assertEqual(proc.returncode, 3)
        self.assertIn("refused: mixed currencies", proc.stderr)


if __name__ == "__main__":
    unittest.main()

