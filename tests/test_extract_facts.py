"""Tests for scripts/extract_facts.py (offline, synthetic run folder)."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

import _step
import extract_facts as ef
from conftest import EXAMPLE, run_script


def _fact(val, start=None, end="2024-12-31", form="10-K", filed="2025-02-14", fy=2024, fp="FY"):
    """One company-facts entry.  ``val`` is given in millions; SEC reports USD in whole dollars."""
    f = {"val": val * 1_000_000, "end": end, "form": form, "filed": filed, "fy": fy, "fp": fp, "accn": "0000000000-25-000001"}
    if start:
        f["start"] = start
    return f


def _companyfacts() -> dict:
    """Two fiscal years (FY2023 ended 2023-12-31, FY2024 ended 2024-12-31) with a handful of tags."""
    g = {}
    rev = [(_fact(900.0, "2022-01-01", "2022-12-31", fy=2022, filed="2023-02-14"), 2022),
           (_fact(1000.0, "2023-01-01", "2023-12-31", fy=2023, filed="2024-02-14"), 2023),
           (_fact(1200.0, "2024-01-01", "2024-12-31", fy=2024), 2024)]
    g["RevenueFromContractWithCustomerExcludingAssessedTax"] = {"units": {"USD": [f for f, _ in rev]}}
    # FY2022 income facts exist so the facts file knows the 2022-12-31 year-end (needed for opening balances)
    g["CostOfRevenue"] = {"units": {"USD": [_fact(540.0, "2022-01-01", "2022-12-31", fy=2022, filed="2023-02-14"), _fact(600.0, "2023-01-01", "2023-12-31", fy=2023, filed="2024-02-14"),
                                              _fact(720.0, "2024-01-01", "2024-12-31")]}}
    g["SellingGeneralAndAdministrativeExpense"] = {"units": {"USD": [_fact(150.0, "2023-01-01", "2023-12-31", fy=2023, filed="2024-02-14"),
                                                                   _fact(180.0, "2024-01-01", "2024-12-31")]}}
    g["ResearchAndDevelopmentExpense"] = {"units": {"USD": [_fact(100.0, "2023-01-01", "2023-12-31", fy=2023, filed="2024-02-14"),
                                                            _fact(120.0, "2024-01-01", "2024-12-31")]}}
    g["OperatingExpenses"] = {"units": {"USD": [_fact(270.0, "2023-01-01", "2023-12-31", fy=2023, filed="2024-02-14"),
                                                 _fact(320.0, "2024-01-01", "2024-12-31")]}}
    # a wrong interest expense tag in FY2024 -> xbrl-mismatch warning (declared 18.0, XBRL says 30.0)
    g["InterestExpenseNonoperating"] = {"units": {"USD": [_fact(20.0, "2023-01-01", "2023-12-31", fy=2023, filed="2024-02-14"),
                                                          _fact(30.0, "2024-01-01", "2024-12-31")]}}
    # balance sheet instants (no start)
    g["CashAndCashEquivalentsAtCarryingValue"] = {"units": {"USD": [_fact(300.0, None, "2022-12-31", fy=2022, filed="2024-02-14"),
                                                                   _fact(400.0, None, "2023-12-31", fy=2023, filed="2024-02-14"),
                                                                   _fact(500.0, None, "2024-12-31")]}}
    g["AccountsReceivableNetCurrent"] = {"units": {"USD": [_fact(90.0, None, "2022-12-31", fy=2022, filed="2024-02-14"),
                                                            _fact(100.0, None, "2023-12-31", fy=2023, filed="2024-02-14"),
                                                            _fact(110.0, None, "2024-12-31")]}}
    g["InventoryNet"] = {"units": {"USD": [_fact(70.0, None, "2022-12-31", fy=2022, filed="2024-02-14"),
                                           _fact(75.0, None, "2023-12-31", fy=2023, filed="2024-02-14"),
                                           _fact(80.0, None, "2024-12-31")]}}
    g["AccountsPayableCurrent"] = {"units": {"USD": [_fact(50.0, None, "2022-12-31", fy=2022, filed="2024-02-14"),
                                                     _fact(60.0, None, "2023-12-31", fy=2023, filed="2024-02-14"),
                                                     _fact(65.0, None, "2024-12-31")]}}
    g["PaymentsToAcquirePropertyPlantAndEquipment"] = {"units": {"USD": [_fact(40.0, "2023-01-01", "2023-12-31", fy=2023, filed="2024-02-14"),
                                                                         _fact(50.0, "2024-01-01", "2024-12-31")]}}
    # two components of the commonStockApic sum: 25 + 280 = 305 (the model aggregate, not printed as one figure)
    g["CommonStockValue"] = {"units": {"USD": [_fact(25.0, None, "2023-12-31", fy=2023, filed="2024-02-14"),
                                               _fact(25.0, None, "2024-12-31")]}}
    g["AdditionalPaidInCapital"] = {"units": {"USD": [_fact(280.0, None, "2023-12-31", fy=2023, filed="2024-02-14"),
                                                      _fact(280.0, None, "2024-12-31")]}}
    return {"facts": {"us-gaap": g}}


def _analysis() -> dict:
    """A minimal analysis.json exercising every line item of LINE_MAP for two historical years."""
    cit = {}
    hist = {"periods": ["FY2023A", "FY2024A"], "forecastYears": [], "currency": "USD", "units": "millions",
            "citations": {}, "incomeStatement": {}, "balanceSheet": {"opening": {}}, "cashFlow": {}, "segments": {}}
    vals = {
        "incomeStatement": {"revenue": [1000.0, 1200.0], "costOfRevenue": [600.0, 720.0], "sga": [150.0, 180.0], "rnd": [100.0, 120.0],
                            "otherOpex": [20.0, 20.0], "interestExpense": [20.0, 18.0], "interestIncome": [2.0, 3.0], "otherIncome": [1.0, 1.0],
                            "tax": [60.0, 70.0], "shares": [100.0, 100.0]},
        "balanceSheet": {"cash": [400.0, 500.0], "accountsReceivable": [100.0, 110.0], "inventory": [75.0, 80.0], "otherCurrentAssets": [10.0, 12.0],
                         "ppeNet": [200.0, 210.0], "goodwillIntangibles": [80.0, 80.0], "otherNonCurrentAssets": [15.0, 15.0],
                         "accountsPayable": [60.0, 65.0], "otherCurrentLiabilities": [30.0, 32.0], "longTermDebt": [150.0, 140.0],
                         "otherNonCurrentLiabilities": [20.0, 20.0], "commonStockApic": [305.0, 305.0], "retainedEarnings": [320.0, 340.0], "otherEquity": [0.0, 0.0]},
        "cashFlow": {"dna": [30.0, 35.0], "capex": [-40.0, -50.0], "otherInvesting": [-5.0, -5.0], "dividends": [-10.0, -12.0],
                     "netDebtIssuance": [0.0, 0.0], "otherFinancing": [-1.0, -1.0], "beginningCash": [300.0, 400.0]},
    }
    opening = {"accountsReceivable": 90.0, "inventory": 70.0, "accountsPayable": 50.0}
    for line, section, resolver in ef.LINE_MAP:
        base = line.split(".")[-1]
        if line.startswith("balanceSheet.opening."):
            hist["balanceSheet"]["opening"][base] = opening[base]
            cit[line] = {"source": "S1", "page": "74"}
            continue
        hist[section][base] = list(vals[section][base])
        cit[line] = {"source": "S1", "page": {"incomeStatement": "70", "cashFlow": "74", "balanceSheet": "74"}[section]}
    hist["segments"] = {"names": ["Alpha", "Beta"], "values": {"Alpha": [600.0, 700.0], "Beta": [400.0, 500.0]}}
    cit["history.segments.Alpha"] = {"source": "S1", "page": "84"}
    cit["history.segments.Beta"] = {"source": "S1", "page": "84"}
    hist["citations"] = cit
    return {
        "schemaVersion": "1.0", "company": {"ticker": "TST", "name": "Test Co"}, "run": {"date": "2025-03-01"},
        "sources": [{"id": "S1", "kind": "annual_report", "fiscalYear": 2024, "locator": "TST_10-K.htm"},
                    {"id": "S2", "kind": "market_data"}],
        "history": hist, "analysis": {}, "assumptions": {}, "peers": [], "valuation": {}, "gaps": [], "checks": {},
    }


def _page_texts() -> dict[str, str]:
    """Printed page -> text containing every figure the gate may spot-check (incl. negatives on p.74)."""
    a = _analysis()["history"]
    # 270/320 = OperatingExpenses in XBRL, which is not a declared line item; 280 = AdditionalPaidInCapital
    numbers: set[float] = {30.0, 90.0, 70.0, 50.0, 270.0, 320.0, 280.0, 25.0}  # XBRL interest mismatch + opening balances + aggregate parts
    a = json.loads(json.dumps(a))
    a["balanceSheet"]["commonStockApic"] = [0.0, 0.0]  # the aggregate itself is not printed; its parts are
    for section in ("incomeStatement", "balanceSheet", "cashFlow"):
        for k, v in a[section].items():
            if isinstance(v, list):
                numbers.update(float(x) for x in v)
    numbers.discard(305.0)  # 305 (common stock 25 + APIC 280) is the model aggregate, never printed as one figure
    numbers.update(float(x) for x in a["segments"]["values"]["Alpha"] + a["segments"]["values"]["Beta"])
    body = "FY2023 and FY2024 figures (amounts in millions): " + "; ".join(
        f"line {i} = {('-' if n < 0 else '')}{abs(int(n)):,}" for i, n in enumerate(sorted(numbers))) + ". See notes."
    return {"70": body + " Income statement.", "74": body + " Balance sheet and cash flow.", "84": body + " Segment revenue."}


def _make_run(tmp_path: Path, *, with_citations: bool = True, with_xbrl: bool = True, with_pages: bool = True) -> Path:
    run = tmp_path / "run"
    (run / "sources").mkdir(parents=True)
    a = _analysis()
    if not with_citations:
        for k in list(a["history"]["citations"]):
            if k.endswith(("incomeStatement.revenue", "cashFlow.capex")):
                del a["history"]["citations"][k]
    (run / "analysis.json").write_text(json.dumps(a), encoding="utf-8")
    if with_xbrl:
        (run / "sources" / "sec_companyfacts_TST.json").write_text(json.dumps(_companyfacts()), encoding="utf-8")
    if with_pages:
        ex = run / "sources" / "extract" / "S1"
        ex.mkdir(parents=True, exist_ok=True)
        pages = _page_texts()
        (ex / "TST_10-K.pages.text.json").write_text(json.dumps({
            "source_id": "S1", "locator": "TST_10-K.htm",
            "pages": [{"page": int(k), "printed": k, "verified": True, "text": v} for k, v in pages.items()]}), encoding="utf-8")
    return run


def _cli(*args: str):
    return run_script("extract_facts.py", *args)


def test_help_exits_zero():
    p = _cli("--help")
    assert p.returncode == 0 and "--run" in p.stdout


def test_clean_run_passes_with_xbrl_and_page_spots(tmp_path):
    run = _make_run(tmp_path)
    p = _cli("--run", str(run))
    assert p.returncode == 0, p.stdout + "\n" + p.stderr
    m = _step.parse_marker(p.stdout)
    assert m["script"] == "extract_facts" and m["status"] == "ok"
    c = m["counts"]
    # every non-opening LINE_MAP row x 2 periods + 3 opening rows (one each) + 2 segments x 2 periods
    n_map = len(ef.LINE_MAP)
    n_open = sum(1 for _, section, _ in ef.LINE_MAP if section == "opening")
    assert c["rows"] == (n_map - n_open) * 2 + n_open + 4, c
    assert c["xbrl"] > 20 and c["unverified"] == 0
    assert c["xbrl_mismatch"] == 1  # FY2024 interest expense: declared 18.0, XBRL 30.0
    assert c["spot_checked"] == 10 and c["spot_matched"] == 10
    # mismatch is a Warning, not a failure
    assert any("incomeStatement.interestExpense FY2024A" in w and "XBRL 30.0 differs from declared 18.0" in w for w in m["warnings"]), m["warnings"]
    assert m["counts"]["spot_checked"] == 10
    # outputs written atomically and complete
    facts = run / "facts.csv"
    assert facts.is_file()
    rows = list(csv.DictReader(facts.open(encoding="utf-8", newline="")))
    assert len(rows) == c["rows"]
    assert list(rows[0].keys()) == ef.FIELDS
    by = {(r["line_item"], r["period"]): r for r in rows}
    assert by[("incomeStatement.revenue", "FY2024A")]["method"] == "xbrl"
    assert float(by[("incomeStatement.revenue", "FY2024A")]["value"]) == pytest.approx(1200.0)
    assert by[("incomeStatement.revenue", "FY2024A")]["page"] == "70" and by[("incomeStatement.revenue", "FY2024A")]["source_id"] == "S1"
    # a composite line falls back to analysis.json with the composite note and is still gate-verified
    oi = by[("cashFlow.otherInvesting", "FY2023A")]
    assert oi["method"] == "analysis" and "composite" in oi["gap"] and float(oi["value"]) == -5.0
    # XBRL value wins on mismatch, gap explains the difference
    ie = by[("incomeStatement.interestExpense", "FY2024A")]
    assert ie["method"] == "xbrl-mismatch" and float(ie["value"]) == 30.0 and "differs from declared 18.0" in ie["gap"]
    # opening balances use the FY2022 year-end instant
    op = by[("balanceSheet.opening.accountsReceivable", "opening")]
    assert op["method"] == "xbrl" and float(op["value"]) == 90.0 and op["page"] == "74"
    # capex sign: XBRL payments are positive, declared capex is negative cash flow; sign flips to -50
    assert float(by[("cashFlow.capex", "FY2024A")]["value"]) == pytest.approx(-50.0)
    assert float(by[("cashFlow.dividends", "FY2024A")]["value"]) == pytest.approx(-12.0)
    # opening cash in year 2 is carried forward from year-1 ending cash (declared, not an independent XBRL tag)
    bc = by[("cashFlow.beginningCash", "FY2024A")]
    assert bc["method"] == "analysis" and float(bc["value"]) == pytest.approx(400.0) and "carried forward" in bc["gap"]
    assert by[("cashFlow.beginningCash", "FY2023A")]["method"] == "xbrl" and float(by[("cashFlow.beginningCash", "FY2023A")]["value"]) == pytest.approx(300.0)
    # unverified never appears on a passing run
    assert all(r["method"] != "unverified" for r in rows)
    # quotes are verbatim substrings of the cited page text
    quotes = json.loads((run / "quotes.json").read_text(encoding="utf-8"))
    pages = _page_texts()
    n_quotes = 0
    for line_item, qs in quotes.items():
        for q in qs:
            n_quotes += 1
            assert q["text"] in pages[q["page"]], (line_item, q)
            assert q["source_id"] == "S1"
    assert n_quotes >= 10
    assert not list(run.glob("*.tmp"))


def test_missing_citation_fails_gate_exit_3_and_writes_no_facts(tmp_path):
    run = _make_run(tmp_path)
    p = _cli("--run", str(run), "--no-quotes")
    assert p.returncode == 0  # sanity: clean first
    (run / "facts.csv").write_text("stale\n", encoding="utf-8")
    run2 = _make_run(tmp_path / "b", with_citations=False)
    p = _cli("--run", str(run2))
    assert p.returncode == 3, p.stdout + p.stderr
    m = _step.parse_marker(p.stdout)
    assert m["status"] == "failed" and m["counts"]["unverified"] >= 2
    assert any("missing citation" in w for w in m["warnings"])
    assert not (run2 / "facts.csv").exists() and not (run2 / "quotes.json").exists()
    assert m["artifacts"] == []
    # a failed gate removes a stale outputs from an earlier passing run
    (run2 / "facts.csv").write_text("stale\n", encoding="utf-8")
    (run2 / "quotes.json").write_text("{}", encoding="utf-8")
    p2 = _cli("--run", str(run2))
    assert p2.returncode == 3 and not (run2 / "facts.csv").exists() and not (run2 / "quotes.json").exists()


def test_no_page_text_means_spot_check_fails_exit_3(tmp_path):
    run = _make_run(tmp_path, with_pages=False)
    p = _cli("--run", str(run))
    assert p.returncode == 3, p.stdout + p.stderr
    m = _step.parse_marker(p.stdout)
    assert m["status"] == "failed" and any("no cited page text available" in w for w in m["warnings"])
    assert not (run / "facts.csv").exists()


def test_missing_page_number_fails_the_spot_check_exit_3(tmp_path):
    # page 70 exists but lacks the revenue figure -> the spot-check cannot confirm it
    run = _make_run(tmp_path)
    pt = run / "sources" / "extract" / "S1" / "TST_10-K.pages.text.json"
    data = json.loads(pt.read_text(encoding="utf-8"))
    for pg in data["pages"]:
        if pg["printed"] == "70":
            pg["text"] = "This page intentionally carries no figures."
    pt.write_text(json.dumps(data), encoding="utf-8")
    p = _cli("--run", str(run))
    assert p.returncode == 3, p.stdout + p.stderr
    m = _step.parse_marker(p.stdout)
    c = m["counts"]
    assert c["spot_checked"] == 10 and c["spot_matched"] < 10
    assert any("not found on S1" in w for w in m["warnings"])
    assert not (run / "facts.csv").exists()


def test_number_must_match_whole_figure_not_a_substring(tmp_path):
    # "5" must not be confirmed by "50" or "1,500" on the page
    pages = {"70": "Revenue was 1,050 and other income was 15.", "74": "Cash was 500.", "84": "Segments 1,050."}
    assert ef._quote_for(pages["70"], "5") is None
    assert ef._quote_for(pages["70"], "1,050") is not None
    assert ef._quote_for(pages["70"], "15") == "Revenue was 1,050 and other income was 15."
    assert ef._quote_for("other income was 5.", "5") == "other income was 5."
    assert ef._quote_for("cash was 5.2 million", "5") is None  # 5 inside 5.2
    assert ef._quote_for("units 1,500 total", "500") is None  # 500 inside 1,500


def test_spot_check_zero_disables_page_verification_but_keeps_citation_gate(tmp_path):
    run = _make_run(tmp_path, with_pages=False)
    p = _cli("--run", str(run), "--spot-check", "0")
    assert p.returncode == 0, p.stdout + p.stderr
    assert _step.parse_marker(p.stdout)["counts"]["spot_checked"] == 0
    run2 = _make_run(tmp_path / "b", with_pages=False, with_citations=False)
    p2 = _cli("--run", str(run2), "--spot-check", "0")
    assert p2.returncode == 3  # citations are still mandatory


def test_without_xbrl_everything_is_analysis_method_not_a_failure(tmp_path):
    run = _make_run(tmp_path, with_xbrl=False)
    p = _cli("--run", str(run))
    assert p.returncode == 0, p.stdout + p.stderr
    m = _step.parse_marker(p.stdout)
    assert m["counts"]["xbrl"] == 0 and m["counts"]["analysis"] > 20 and m["counts"]["xbrl_mismatch"] == 0
    rows = list(csv.DictReader((run / "facts.csv").open(encoding="utf-8", newline="")))
    by = {(r["line_item"], r["period"]): r for r in rows}
    assert by[("incomeStatement.revenue", "FY2024A")]["method"] == "analysis"
    assert float(by[("incomeStatement.revenue", "FY2024A")]["value"]) == 1200.0
    assert by[("incomeStatement.revenue", "FY2024A")]["gap"] == ef.NO_XBRL_NOTE
    # declared composites keep the composite note
    assert by[("cashFlow.otherInvesting", "FY2023A")]["gap"] == ef.FALLBACK_NOTE
    # with no XBRL company facts, printed figures are still spot-checked against the cited pages
    assert _step.parse_marker(p.stdout)["counts"]["spot_matched"] == 10


def test_no_quotes_flag_skips_quotes_file(tmp_path):
    run = _make_run(tmp_path)
    p = _cli("--run", str(run), "--no-quotes")
    assert p.returncode == 0, p.stdout + p.stderr
    assert (run / "facts.csv").is_file() and not (run / "quotes.json").exists()


def test_bad_input_exits_2(tmp_path):
    p = _cli("--run", str(tmp_path / "does-not-exist"))
    assert p.returncode == 2
    m = _step.parse_marker(p.stdout)
    assert m["status"] == "failed" and m["script"] == "extract_facts" and any("not found" in w for w in m["warnings"])
    empty = tmp_path / "empty"
    empty.mkdir()
    p2 = _cli("--run", str(empty))
    assert p2.returncode == 2 and _step.parse_marker(p2.stdout)["status"] == "failed"
    p3 = _cli("--bogus")
    assert p3.returncode == 2
    p4 = _cli()  # --run missing
    assert p4.returncode == 2


def test_xbrl_mismatch_never_fails_the_gate_alone(tmp_path):
    run = _make_run(tmp_path)
    a = json.loads((run / "analysis.json").read_text(encoding="utf-8"))
    a["history"]["incomeStatement"]["revenue"] = [900.0, 950.0]  # both differ from XBRL (1000 / 1200)
    (run / "analysis.json").write_text(json.dumps(a), encoding="utf-8")
    p = _cli("--run", str(run))
    assert p.returncode == 0, p.stdout + p.stderr
    m = _step.parse_marker(p.stdout)
    assert m["counts"]["xbrl_mismatch"] == 3 and m["status"] == "ok"
    rows = list(csv.DictReader((run / "facts.csv").open(encoding="utf-8", newline="")))
    by = {(r["line_item"], r["period"]): r for r in rows}
    assert float(by[("incomeStatement.revenue", "FY2024A")]["value"]) == 1200.0
    assert by[("incomeStatement.revenue", "FY2024A")]["method"] == "xbrl-mismatch"


def test_legacy_pages_txt_and_pages_json_still_load(tmp_path):
    run = _make_run(tmp_path, with_pages=False)
    pages = _page_texts()
    txt = "\n".join(f"===== PAGE {k} =====\n{v}" for k, v in pages.items())
    (run / "sources" / "PAGES_fy24.txt").write_text(txt, encoding="utf-8")
    a = json.loads((run / "analysis.json").read_text(encoding="utf-8"))
    a["sources"][0]["fiscalYear"] = 2024
    (run / "analysis.json").write_text(json.dumps(a), encoding="utf-8")
    ef._PAGE_CACHE.clear()
    p = _cli("--run", str(run))
    assert p.returncode == 0, p.stdout + p.stderr
    assert _step.parse_marker(p.stdout)["counts"]["spot_matched"] == 10


def test_aggregate_rows_are_checked_component_by_component_without_failing_the_gate(tmp_path):
    run = _make_run(tmp_path)
    p = _cli("--run", str(run))
    assert p.returncode == 0, p.stdout + p.stderr
    m = _step.parse_marker(p.stdout)
    c = m["counts"]
    # operating expenses (total - R&D - SG&A) and common stock + APIC are sums of reported XBRL lines
    assert c["xbrl_aggregate"] == 4 and c["aggregates_checked"] == 4 and c["aggregates_matched"] == 4, c
    rows = list(csv.DictReader((run / "facts.csv").open(encoding="utf-8", newline="")))
    by = {(r["line_item"], r["period"]): r for r in rows}
    apic = by[("balanceSheet.commonStockApic", "FY2024A")]
    assert apic["method"] == "xbrl-aggregate" and float(apic["value"]) == 305.0 and apic["gap"] == ef.AGGREGATE_NOTE
    assert "305" not in _page_texts()["74"]  # the sum is never printed on the page; only its parts 25 and 280 are
    # a component missing from the cited page is a Warning (advisory to cite the right page), not a gate failure
    pt = run / "sources" / "extract" / "S1" / "TST_10-K.pages.text.json"
    data = json.loads(pt.read_text(encoding="utf-8"))
    for pg in data["pages"]:
        pg["text"] = pg["text"].replace(" = 280", " = n/a")
    pt.write_text(json.dumps(data), encoding="utf-8")
    p2 = _cli("--run", str(run))
    assert p2.returncode == 0, p2.stdout + p2.stderr
    m2 = _step.parse_marker(p2.stdout)
    assert m2["counts"]["aggregates_matched"] == 2  # FY2023 and FY2024 APIC each lose a component
    assert any("commonStockApic" in w and "component(s) not printed" in w and "AdditionalPaidInCapital 280" in w for w in m2["warnings"]), m2["warnings"]
    assert m2["counts"]["spot_matched"] == 10
    # a composite fallback (no XBRL components at all) is never in the aggregate check
    assert not any("otherInvesting" in w for w in m2["warnings"])


def test_spot_check_samples_the_latest_period_per_line_item(tmp_path):
    run = _make_run(tmp_path)
    p = _cli("--run", str(run), "--spot-check", "100")
    assert p.returncode == 0, p.stdout + p.stderr
    m = _step.parse_marker(p.stdout)
    # the frame is one row per directly-reported line item (latest historical period), never a page-filtered subset
    assert m["counts"]["spot_checked"] == m["counts"]["spot_matched"]
    assert 20 <= m["counts"]["spot_checked"] < m["counts"]["rows"]


def test_example_acme_fails_on_missing_citation_source_with_no_pages(tmp_path):
    # the synthetic example cites S1 pages but ships no page-split text: facts gate must fail (exit 3), not pass
    import shutil

    run = tmp_path / "acme"
    shutil.copytree(EXAMPLE, run)
    p = _cli("--run", str(run))
    assert p.returncode == 3, p.stdout + p.stderr
    m = _step.parse_marker(p.stdout)
    assert m["status"] == "failed" and m["counts"]["unverified"] > 0
    assert not (run / "facts.csv").exists()
