#!/usr/bin/env python3
"""Extract cited historical facts and verbatim quotes for a Lorn run.

Reads the SEC XBRL company-facts JSON and the page-split filing text already in
``<run>/sources/``, together with ``<run>/analysis.json`` (periods, declared
values and their citations), and writes:

  * ``facts.csv``  — one row per historical model input per year:
    ``line_item, period, value, unit, source_id, page, method, gap``.
    Values are taken from XBRL where the tag mapping resolves; composite or
    balancing lines fall back to the declared analysis value. A row that
    cannot be tied to a source and page is kept with ``method=unverified``
    (never dropped) and fails the gate.
  * ``quotes.json`` — exact passages from the cited page for each topic, cut
    verbatim from the page text.

Usage:
    python scripts/extract_facts.py --run <run folder> [--facts facts.csv]
        [--quotes quotes.json] [--spot-check 10] [--no-quotes]

Exit codes (docs/pipeline-contract.md): 0 ok, 2 bad input, 3 gate failed.
Prints one ``@@lorn-step`` marker line on stdout and human output on stderr.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import _step  # noqa: E402

SCRIPT = "extract_facts"
FIELDS = ["line_item", "period", "value", "unit", "source_id", "page", "method", "gap"]
TOL = 0.051  # declared analysis values are rounded to 1 decimal (millions)


# ------------------------------------------------------------------ marker
def emit(status: str, counts: dict, warnings: list, artifacts: list, duration_s: float, exit_code: int | None = None) -> int:
    """Print the single machine-readable marker line and return the exit code (shared ``_step`` contract)."""
    return _step.emit(SCRIPT, status, counts, warnings, artifacts, duration_s, exit_code=exit_code)


def log(msg: str) -> None:
    prefix = f"[{SCRIPT}] "
    _step.log(SCRIPT, msg[len(prefix):] if msg.startswith(prefix) else msg)


# ------------------------------------------------------------------ xbrl helpers
def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _period_fy(period: str) -> int | None:
    m = re.fullmatch(r"FY(\d{4})[AE]", str(period).strip())
    return int(m.group(1)) if m else None


def _fiscal_year_ends(facts: dict) -> dict[int, str]:
    """Map fiscal year number -> period end date from the company's own annual facts.

    A fiscal year is labelled by the calendar year in which it ends (FY2026 for
    NVIDIA ends 25 January 2026; a 30 June 2025 year-end is FY2025). The most
    frequently reported annual period-end date for that year wins.
    """
    votes: dict[tuple[int, str], int] = {}
    for blob in facts.values():
        for tag_blob in blob.values():
            if not isinstance(tag_blob, dict):
                continue
            for arr in tag_blob.get("units", {}).values():
                for f in arr:
                    form, start, end = str(f.get("form") or ""), f.get("start"), f.get("end")
                    if not (start and end and form.startswith("10-K")):
                        continue
                    try:
                        days = (date.fromisoformat(end) - date.fromisoformat(start)).days
                    except ValueError:
                        continue
                    if 340 <= days <= 400:
                        fy = date.fromisoformat(end).year
                        votes[(fy, end)] = votes.get((fy, end), 0) + 1
    best: dict[int, tuple[int, str]] = {}
    for (fy, end), n in votes.items():
        if fy not in best or n > best[fy][0]:
            best[fy] = (n, end)
    return {fy: end for fy, (_, end) in best.items()}


def _duration_facts(tag_blob: dict, end: str) -> list[dict]:
    out = []
    for unit, arr in tag_blob.get("units", {}).items():
        for f in arr:
            if f.get("end") != end or not f.get("start"):
                continue
            try:
                days = (date.fromisoformat(end) - date.fromisoformat(f["start"])).days
            except ValueError:
                continue
            if 340 <= days <= 400:
                out.append({**f, "_unit": unit})
    # Latest filing wins (restatements / stock splits are already applied in newer filings).
    out.sort(key=lambda f: (str(f.get("filed") or ""), int(f.get("fy") or 0)), reverse=True)
    return out


def _instant_facts(tag_blob: dict, end: str | None = None, before: str | None = None, after: str | None = None) -> list[dict]:
    out = []
    for unit, arr in tag_blob.get("units", {}).items():
        for f in arr:
            if f.get("start") or not f.get("end"):
                continue
            e = f["end"]
            if end is not None and e != end:
                continue
            if before is not None and not (e < before):
                continue
            if after is not None and not (e >= after):
                continue
            out.append({**f, "_unit": unit})
    out.sort(key=lambda f: (str(f.get("end") or ""), str(f.get("filed") or ""), int(f.get("fy") or 0)), reverse=True)
    return out


def _scale(unit: str, target_units: str) -> tuple[float | None, str]:
    unit = unit or ""
    if unit == "USD":
        return (1e-6 if target_units.lower().startswith("million") else 1.0), unit
    if unit == "shares":
        return (1e-6 if target_units.lower().startswith("million") else 1.0), "shares"
    if unit in ("USD/shares", "USD/share"):
        return 1.0, "per share"
    return None, unit


class Xbrl:
    def __init__(self, companyfacts: dict, units: str):
        self.gaap: dict = (companyfacts.get("facts") or {}).get("us-gaap") or {}
        self.units = units
        self.fy_end = _fiscal_year_ends(companyfacts.get("facts") or {})
        self._tag_histories: dict[str, dict[str, list[dict]]] = {}

    def end_for(self, fy: int) -> str | None:
        return self.fy_end.get(fy)

    def duration(self, tags: list[str], fy: int) -> dict | None:
        end = self.end_for(fy)
        if not end:
            return None
        for tag in tags:
            blob = self.gaap.get(tag)
            if not blob:
                continue
            facts = _duration_facts(blob, end)
            if not facts:
                continue
            for f in facts:
                scale, unit = _scale(f.get("_unit", ""), self.units)
                if scale is not None and _num(f.get("val")):
                    return {"value": round(f["val"] * scale, 4), "unit": unit, "tag": tag}
        return None

    def instant(self, tags: list[str], fy: int, offset_years: int = 0) -> dict | None:
        end = self.end_for(fy)
        if offset_years:
            # Opening balance: the annual (10-K) period-end closest before `end`.
            # Only annual year-ends count, so a quarterly 10-Q date can never be
            # mistaken for the opening balance, and a tag first reported later
            # (a new line item) yields nothing.
            if not end:
                return None
            annual_ends = sorted(set(self.fy_end.values()))
            prior = [d for d in annual_ends if d < end]
            if not prior:
                return None
            opening_date = prior[-1]
            for tag in tags:
                blob = self.gaap.get(tag)
                if not blob:
                    continue
                for f in _instant_facts(blob, end=opening_date):
                    if not str(f.get("form") or "").startswith("10-K"):
                        continue
                    scale, unit = _scale(f.get("_unit", ""), self.units)
                    if scale is not None and _num(f.get("val")):
                        return {"value": round(f["val"] * scale, 4), "unit": unit, "tag": tag, "end": opening_date}
        if not end:
            return None
        for tag in tags:
            blob = self.gaap.get(tag)
            if not blob:
                continue
            for f in _instant_facts(blob, end=end):
                scale, unit = _scale(f.get("_unit", ""), self.units)
                if scale is not None and _num(f.get("val")):
                    return {"value": round(f["val"] * scale, 4), "unit": unit, "tag": tag}
        return None


def _combine(*parts: dict | None) -> dict | None:
    have = [p for p in parts if p]
    if not have:
        return None
    if len(have) != len(parts):
        return None
    total = round(sum(p["value"] for p in have), 4)
    return {"value": total, "unit": have[0]["unit"], "tag": "+".join(p["tag"] for p in have), "aggregate": True,
            "parts": [{"value": p["value"], "tag": p["tag"]} for p in have]}


# ------------------------------------------------------------------ line map
# Each entry: (line_item, section, resolver). Resolver(x, fy, ctx) -> {"value", "unit", "tag"} | None
def _dur(tags, sign=1.0):
    def r(x: Xbrl, fy: int, ctx: dict):
        f = x.duration(tags, fy)
        if f:
            f = {**f, "value": round(sign * f["value"], 4), "tag": ("-" if sign < 0 else "") + f["tag"]}
        return f
    return r


def _inst(tags, opening=False):
    def r(x: Xbrl, fy: int, ctx: dict):
        return x.instant(tags, fy, 1 if opening else 0)
    return r


def _sum(*resolvers):
    def r(x: Xbrl, fy: int, ctx: dict):
        return _combine(*[fn(x, fy, ctx) for fn in resolvers])
    return r


def _derived_other_opex(x: Xbrl, fy: int, ctx: dict):
    total = x.duration(["OperatingExpenses"], fy)
    rnd = x.duration(["ResearchAndDevelopmentExpense"], fy)
    sga = x.duration(["SellingGeneralAndAdministrativeExpense"], fy)
    if not (total and rnd and sga):
        return None
    return {"value": round(total["value"] - rnd["value"] - sga["value"], 4), "unit": total["unit"], "tag": "OperatingExpenses-R&D-SG&A", "aggregate": True,
            "parts": [{"value": total["value"], "tag": "OperatingExpenses"}, {"value": -rnd["value"], "tag": "-" + rnd["tag"]}, {"value": -sga["value"], "tag": "-" + sga["tag"]}]}


def _beginning_cash(x: Xbrl, fy: int, ctx: dict):
    if ctx.get("period_index", 0) > 0:
        prev = ctx.get("prev_cash")
        if prev is not None:
            # not an independent XBRL fact: the prior year's ending balance, carried forward in analysis.json
            return {"value": prev, "unit": "USD", "tag": "prior-period ending cash", "carried": True}
        return None
    return x.instant(["CashAndCashEquivalentsAtCarryingValue"], fy, 1)


LINE_MAP: list[tuple[str, str, object]] = [
    # income statement
    ("incomeStatement.revenue", "incomeStatement", _dur(["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"])),
    ("incomeStatement.costOfRevenue", "incomeStatement", _dur(["CostOfRevenue", "CostOfGoodsAndServicesSold"])),
    ("incomeStatement.sga", "incomeStatement", _dur(["SellingGeneralAndAdministrativeExpense"])),
    ("incomeStatement.rnd", "incomeStatement", _dur(["ResearchAndDevelopmentExpense"])),
    ("incomeStatement.otherOpex", "incomeStatement", _derived_other_opex),
    ("incomeStatement.interestExpense", "incomeStatement", _dur(["InterestExpenseNonoperating", "InterestExpense", "InterestExpenseDebt"])),
    ("incomeStatement.interestIncome", "incomeStatement", _dur(["InvestmentIncomeInterest", "InterestIncomeOther"])),
    ("incomeStatement.otherIncome", "incomeStatement", _dur(["OtherNonoperatingIncomeExpense", "NonoperatingIncomeExpense"])),
    ("incomeStatement.tax", "incomeStatement", _dur(["IncomeTaxExpenseBenefit"])),
    ("incomeStatement.shares", "incomeStatement", _dur(["WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfSharesOutstandingDiluted"])),
    # cash flow
    ("cashFlow.dna", "cashFlow", _dur(["DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet"])),
    ("cashFlow.capex", "cashFlow", _dur(["PaymentsToAcquireProductiveAssets", "PaymentsToAcquirePropertyPlantAndEquipment"], sign=-1.0)),
    ("cashFlow.otherInvesting", "cashFlow", None),
    ("cashFlow.dividends", "cashFlow", _dur(["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"], sign=-1.0)),
    ("cashFlow.netDebtIssuance", "cashFlow", _dur(["RepaymentsOfDebt", "RepaymentsOfLongTermDebt"], sign=-1.0)),
    ("cashFlow.otherFinancing", "cashFlow", None),
    ("cashFlow.beginningCash", "cashFlow", _beginning_cash),
    # balance sheet (ending balances)
    ("balanceSheet.cash", "balanceSheet", _inst(["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"])),
    ("balanceSheet.accountsReceivable", "balanceSheet", _inst(["AccountsReceivableNetCurrent", "ReceivablesNetCurrent"])),
    ("balanceSheet.inventory", "balanceSheet", _inst(["InventoryNet"])),
    ("balanceSheet.otherCurrentAssets", "balanceSheet", None),
    ("balanceSheet.ppeNet", "balanceSheet", _inst(["PropertyPlantAndEquipmentNet"])),
    ("balanceSheet.goodwillIntangibles", "balanceSheet", _sum(_inst(["Goodwill"]), _inst(["IntangibleAssetsNetExcludingGoodwill"]))),
    ("balanceSheet.otherNonCurrentAssets", "balanceSheet", None),
    ("balanceSheet.accountsPayable", "balanceSheet", _inst(["AccountsPayableCurrent"])),
    ("balanceSheet.otherCurrentLiabilities", "balanceSheet", _sum(_inst(["AccruedLiabilitiesCurrent", "AccruedLiabilities"]), _inst(["LongTermDebtCurrent"]))),
    ("balanceSheet.longTermDebt", "balanceSheet", _inst(["LongTermDebtNoncurrent"])),
    ("balanceSheet.otherNonCurrentLiabilities", "balanceSheet", _sum(_inst(["OperatingLeaseLiabilityNoncurrent"]), _inst(["OtherLiabilitiesNoncurrent"]))),
    ("balanceSheet.commonStockApic", "balanceSheet", _sum(_inst(["CommonStockValue"]), _inst(["AdditionalPaidInCapital", "AdditionalPaidInCapitalCommonStock"]))),
    ("balanceSheet.retainedEarnings", "balanceSheet", _inst(["RetainedEarningsAccumulatedDeficit"])),
    ("balanceSheet.otherEquity", "balanceSheet", _inst(["AccumulatedOtherComprehensiveIncomeLossNetOfTax"])),
    # opening balance sheet (start of first historical year)
    ("balanceSheet.opening.accountsReceivable", "opening", _inst(["AccountsReceivableNetCurrent", "ReceivablesNetCurrent"], opening=True)),
    ("balanceSheet.opening.inventory", "opening", _inst(["InventoryNet"], opening=True)),
    ("balanceSheet.opening.accountsPayable", "opening", _inst(["AccountsPayableCurrent"], opening=True)),
]

# Lines that fall back to the declared analysis value unless XBRL resolves them.
FALLBACK_NOTE = "composite or balancing line: no single XBRL tag resolves it; value taken from analysis.json and its cited page"
CARRY_NOTE = "cross-year carry: prior year's ending balance carried forward in analysis.json; not an independent XBRL tag"
AGGREGATE_NOTE = "sum of separately reported XBRL lines (model aggregate); each component is printed on the cited page, the sum is not"
NO_XBRL_NOTE = "no XBRL company facts available for this run; value taken from analysis.json and its cited page"


def is_directly_reported(row: dict) -> bool:
    """True when the row's value is a figure printed in the filing, not a model aggregate.

    Rows that came from an XBRL tag are printed figures by construction.  Declared rows are printed
    figures unless they are composites/balancing lines (no single tag or printed line equals them)
    or cross-year carries (the prior year's closing balance, checked as that year's cash).
    """
    gap = str(row.get("gap") or "")
    if row.get("method") == "unverified":
        return False
    if gap.startswith(FALLBACK_NOTE[:30]) or gap.startswith(CARRY_NOTE[:30]):
        return False
    return row.get("value") != ""


# ------------------------------------------------------------------ citations & pages
def _citation(hist: dict, line: str) -> dict | None:
    cits = hist.get("citations") or {}
    key = "history." + line if not line.startswith("history.") else line
    c = cits.get(key) or cits.get(line)
    if not c:
        # segment citations are keyed by the segment name, not the line-item path
        c = cits.get(line)
    if c:
        return c
    return hist.get("defaultCitation")


def _declared_values(hist: dict, line: str) -> list | None:
    parts = line.split(".")
    if parts[0] == "opening":
        return None
    cur = hist
    for p in parts[:-1]:
        if not isinstance(cur, dict) or p not in cur:
            return None
        cur = cur[p]
    if isinstance(cur, dict) and parts[-1] in cur:
        v = cur[parts[-1]]
        return v if isinstance(v, list) else None
    return None


_PAGE_CACHE: dict[tuple[str, str, str], dict[str, str] | None] = {}


def _load_pages(run_dir: Path, source: dict) -> dict[str, str] | None:
    """Return {printed_page: text} for a source, or None when no page split exists.

    Sources, in order:
      1. ``sources/extract/<id>/*.pages.text.json`` written by ``fetch_sources.py``
         (matched by ``locator`` = the original filename when several exist);
      2. legacy ``sources/**/PAGES_*.json`` (``{source_id|id, locator, pages}``);
      3. legacy ``sources/PAGES_*.txt`` split on ``===== PAGE n =====`` markers.
    """
    sid = source.get("id", "")
    want_locator = Path(str(source.get("locator") or "")).name
    ckey = (str(Path(run_dir).resolve()), sid, want_locator)
    if ckey in _PAGE_CACHE:
        return _PAGE_CACHE[ckey]
    src_dir = run_dir / "sources"
    pages: dict[str, str] | None = None
    # 1) fetch_sources.py page splits
    extract_dir = src_dir / "extract" / sid
    if extract_dir.is_dir():
        exact = sorted(extract_dir.glob("*.pages.text.json"))
        for p in exact:
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            loc = Path(str(data.get("locator") or "")).name
            if want_locator and loc and loc != want_locator:
                continue
            if isinstance(data.get("pages"), list):
                pages = {str(pg.get("printed") or pg.get("page", i + 1)): str(pg.get("text", ""))
                         for i, pg in enumerate(data["pages"]) if isinstance(pg, dict)}
            if pages:
                break
    # 2) legacy PAGES_*.json
    if not pages:
        for p in sorted(src_dir.rglob("PAGES_*.json")):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(data, dict) and data.get("source_id") not in (None, sid) and data.get("id") not in (None, sid):
                continue
            if isinstance(data, dict) and data.get("locator") and want_locator and Path(data["locator"]).name != want_locator:
                continue
            if isinstance(data, dict) and isinstance(data.get("pages"), (list, dict)):
                raw = data["pages"]
                if isinstance(raw, dict):
                    pages = {str(k): str(v) for k, v in raw.items()}
                else:
                    pages = {str(pg.get("page", i + 1)): str(pg.get("text", "")) for i, pg in enumerate(raw) if isinstance(pg, dict)}
                if pages:
                    break
    # 3) legacy PAGES_*.txt
    if not pages:
        want_fy = source.get("fiscalYear")
        want_kind = str(source.get("kind") or "")
        txts = sorted(src_dir.glob("PAGES_*.txt"))
        for p in txts:
            stem = p.stem.lower()
            # exact id match first
            if stem == f"pages_{sid.lower()}":
                pages = _split_txt(p.read_text(encoding="utf-8", errors="replace"))
                break
        if not pages and want_fy:
            # convention: PAGES_fy26.txt -> FY2026 annual, PAGES_q3fy27.txt -> quarter 3 of FY2027
            for p in txts:
                stem = p.stem.lower()
                m = re.fullmatch(r"pages_q([1-4])fy(\d{2})", stem)
                if m:
                    if "quarterly" in want_kind and int(m.group(2)) + 2000 == int(want_fy):
                        pages = _split_txt(p.read_text(encoding="utf-8", errors="replace"))
                        break
                    continue
                m = re.fullmatch(r"pages_fy(\d{2})", stem)
                if m and "annual" in want_kind and int(m.group(1)) + 2000 == int(want_fy):
                    pages = _split_txt(p.read_text(encoding="utf-8", errors="replace"))
                    break
    _PAGE_CACHE[ckey] = pages or None
    return _PAGE_CACHE[ckey]


def _split_txt(text: str) -> dict[str, str]:
    ms = list(re.finditer(r"^===== PAGE (\d+) =====\s*$", text, flags=re.M))
    out: dict[str, str] = {}
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        out[m.group(1)] = text[m.end():end].strip()
    return out


def _page_text(pages: dict[str, str], page) -> str | None:
    if not pages or page is None:
        return None
    s = str(page).strip()
    if s in pages:
        return pages[s]
    # ranges like "50-55" are default citations, not a single page
    m = re.fullmatch(r"(\d+)", s)
    return pages.get(m.group(1)) if m else None


def _fmt_value(v: float) -> str:
    if abs(v - round(v)) < 1e-6:
        return f"{int(round(v)):,}"
    return f"{v:,.1f}"


def _needles(value: float) -> list[str]:
    """Printed forms of a figure: as declared, and (for outflows held negative in the model) its magnitude.

    Cash-flow statements print dividends and capex as positive numbers or in parentheses
    ("Dividends paid(974)(834)"); the model carries them negative.  Both are the same figure.
    """
    forms = [_fmt_value(value)]
    if value < 0:
        forms.append(_fmt_value(abs(value)))
    return forms


def _find_needle(page_text: str, needle: str) -> int:
    """Index of a formatted figure in page text, not as part of a longer number ("1" inside "1,000")."""
    pat = r"(?<!\d)(?<!\d[.,])" + re.escape(needle) + r"(?!\d)(?!\.\d)(?!,\d)"
    m = re.search(pat, page_text)
    return m.start() if m else -1


def _quote_for(page_text: str, needle: str) -> str | None:
    """Return a verbatim substring of page_text around the figure."""
    idx = _find_needle(page_text, needle)
    if idx < 0:
        return None
    # sentence-ish window: up to 160 chars before and 160 after, trimmed to whole words
    start = max(0, idx - 160)
    end = min(len(page_text), idx + len(needle) + 160)
    seg = page_text[start:end]
    # snap to whitespace at both ends, never cut mid-token
    if start > 0:
        sp = seg.find(" ")
        if sp > 0:
            seg = seg[sp + 1:]
    if end < len(page_text):
        sp = seg.rfind(" ")
        if sp > 0:
            seg = seg[:sp]
    seg = seg.strip()
    return seg if seg in page_text else None


# ------------------------------------------------------------------ core
def extract(run_dir: Path, facts_path: Path | None = None, quotes_path: Path | None = None,
            spot_check: int = 10, write_quotes: bool = True) -> dict:
    run_dir = Path(run_dir)
    analysis_path = run_dir / "analysis.json"
    if not analysis_path.exists():
        return {"status": "bad_input", "error": f"analysis.json not found in {run_dir}", "findings": []}
    analysis = json.loads(analysis_path.read_text(encoding="utf-8"))
    hist = analysis.get("history") or {}
    periods = list(hist.get("periods") or [])
    units = str(hist.get("units") or "millions")
    sources = {s.get("id"): s for s in analysis.get("sources") or [] if isinstance(s, dict)}
    facts_path = Path(facts_path) if facts_path else run_dir / "facts.csv"
    quotes_path = Path(quotes_path) if quotes_path else run_dir / "quotes.json"

    cf_paths = sorted((run_dir / "sources").glob("sec_companyfacts*.json"))
    cf = json.loads(cf_paths[0].read_text(encoding="utf-8")) if cf_paths else {}
    xbrl = Xbrl(cf, units) if cf else None

    rows: list[dict] = []
    findings: list[dict] = []

    agg_parts: dict[tuple[str, str], list] = {}

    def add_row(line: str, period: str, value, unit: str, cit: dict | None, method: str, gap: str, is_aggregate: bool = False):
        src_id = (cit or {}).get("source")
        page = (cit or {}).get("page")
        page = None if page is None else str(page)
        src_ok = bool(src_id and src_id in sources)
        page_ok = bool(page and re.search(r"\d", page))
        if not (src_ok and page_ok):
            method = "unverified"
            gap = (gap + "; " if gap else "") + f"missing citation (source={src_id!r}, page={page!r})"
        if method == "xbrl" and not gap and is_aggregate:
            gap = AGGREGATE_NOTE
            method = "xbrl-aggregate"
        rows.append({"line_item": line, "period": period, "value": "" if value is None else value, "unit": unit,
                     "source_id": src_id or "", "page": page or "", "method": method, "gap": gap})

    for line, section, resolver in LINE_MAP:
        declared = _declared_values(hist, line)
        is_opening = line.startswith("balanceSheet.opening.")
        cit = _citation(hist, line)
        unit = units if section != "opening" else units
        if is_opening:
            # opening balances belong to the start of the first historical year
            if not periods:
                continue
            val = ((hist.get("balanceSheet") or {}).get("opening") or {}).get(line.split(".")[-1])
            xv = resolver(xbrl, _period_fy(periods[0]), {}) if xbrl else None
            method, gap = "analysis", ""
            agg = False
            if xv is not None:
                if _num(val) and abs(xv["value"] - val) <= TOL:
                    val, method, agg = xv["value"], "xbrl", bool(xv.get("aggregate"))
                    if agg:
                        agg_parts[(line, "opening")] = xv.get("parts") or []
                else:
                    gap = f"XBRL {xv['value']} differs from declared {val}"
                    method = "xbrl-mismatch"
            elif val is not None:
                gap = FALLBACK_NOTE if resolver is None else NO_XBRL_NOTE
            add_row(line, "opening", val, xv["unit"] if xv else unit, cit, method, gap, agg)
            continue
        for i, period in enumerate(periods):
            val = declared[i] if (declared and i < len(declared)) else None
            fy = _period_fy(period)
            ctx = {"period_index": i, "unit": "USD", "prev_cash": (declared[i - 1] if (declared and i > 0) else None)}
            xv = None
            if xbrl and fy:
                try:
                    xv = resolver(xbrl, fy, ctx) if resolver else None
                except Exception as exc:  # a malformed fact must not abort the whole table
                    findings.append({"severity": "Info", "area": "xbrl", "message": f"{line} {period}: {type(exc).__name__}: {exc}"})
                    xv = None
            method, gap, agg = "analysis", "", False
            if xv is not None and xv.get("carried"):
                # cross-year carry (beginning cash = prior year's ending balance): declared, not independently tagged
                method, gap = "analysis", CARRY_NOTE
            elif xv is not None and _num(xv.get("value")):
                agg = bool(xv.get("aggregate"))
                if _num(val) and abs(xv["value"] - val) <= TOL:
                    val, method = xv["value"], "xbrl"
                    if agg:
                        agg_parts[(line, period)] = xv.get("parts") or []
                elif _num(val):
                    gap = f"XBRL {xv['value']} differs from declared {val}"
                    val, method = xv["value"], "xbrl-mismatch"
                else:
                    val, method = xv["value"], "xbrl"
                    if agg:
                        agg_parts[(line, period)] = xv.get("parts") or []
            elif val is not None:
                gap = FALLBACK_NOTE if resolver is None else (NO_XBRL_NOTE if not xbrl else "no XBRL fact for this period/tag; value taken from analysis.json")
            add_row(line, period, val, unit, cit, method, gap, agg)

    # segments (declared values; cited by segment name)
    seg = hist.get("segments") or {}
    for name in seg.get("names") or []:
        vals = (seg.get("values") or {}).get(name) or []
        cit = _citation(hist, f"segments.{name}")
        for i, period in enumerate(periods):
            add_row(f"segments.{name}", period, vals[i] if i < len(vals) else None, units, cit, "analysis", FALLBACK_NOTE)

    # ---------------- spot-check against the page text
    pages_by_sid = {}
    for sid in {r["source_id"] for r in rows if r["source_id"]}:
        if sid in sources:
            pages_by_sid[sid] = _load_pages(run_dir, sources[sid])
    has_any_pages = any(pages_by_sid.get(r["source_id"]) is not None for r in rows if r["source_id"] in sources)
    n = max(0, int(spot_check))
    # Sampling frame: for each directly reported line item, its MOST RECENT historical period -- the period
    # whose column a cited page prints (a three-year income statement, or the latest balance-sheet date).
    # The frame is fixed by the line items and periods alone, before any page is consulted; a figure that
    # is not on its cited page is never dropped from it, it is reported as a miss.
    # Model aggregates (sums of reported XBRL lines) are not printed as one figure; they are checked
    # separately, component by component, on the same cited page.
    pool, agg_rows, latest, nil_rows = [], [], {}, []
    for r in rows:
        if r["value"] == "" or r["value"] is None or r["method"] == "unverified":
            continue
        ptxt = _page_text(pages_by_sid.get(r["source_id"]), r["page"])
        if r["method"] == "xbrl-aggregate":
            if ptxt is not None:
                agg_rows.append((r, ptxt))
            continue
        if abs(float(r["value"])) < 1e-9:
            nil_rows.append(r)
            continue  # a nil balance is printed as a dash in financial tables, never as "0"
        if ptxt is None or not is_directly_reported(r):
            continue
        latest[r["line_item"]] = (r, ptxt)
    pool = [(r, ptxt, _needles(float(r["value"]))) for r, ptxt in latest.values()]
    if pool and n:
        # spread the sample across line items and periods deterministically
        step = max(1, len(pool) // n)
        picked = pool[::step][:n]
    else:
        picked = []
    spot_results = []
    for r, ptxt, needles in picked:
        quote, needle = None, needles[0]
        for nd in needles:
            quote = _quote_for(ptxt, nd)
            if quote is not None:
                needle = nd
                break
        spot_results.append({"line_item": r["line_item"], "period": r["period"], "value": r["value"], "source_id": r["source_id"],
                             "page": r["page"], "needle": needle, "match": quote is not None, "quote": quote or ""})
        if quote is None:
            findings.append({"severity": "Critical", "area": "spot-check",
                             "message": f"{r['line_item']} {r['period']} = {needle} not found on {r['source_id']} p.{r['page']}"})
    agg_results = []
    for r, ptxt in agg_rows:
        parts = agg_parts.get((r["line_item"], r["period"])) or []
        miss, quote = [], ""
        for part in parts:
            if abs(float(part["value"])) < 1e-9:
                continue  # a nil component (e.g. current debt of 0) prints as a dash: nothing to cite
            hit = None
            for nd in _needles(float(part["value"])):
                hit = _quote_for(ptxt, nd)
                if hit is not None:
                    break
            if hit is None:
                miss.append(f"{part['tag']} {_fmt_value(part['value'])}")
            elif not quote:
                quote = hit
        ok = bool(parts) and not miss
        agg_results.append({"line_item": r["line_item"], "period": r["period"], "value": r["value"], "source_id": r["source_id"],
                            "page": r["page"], "components": [f"{p_['tag']}={p_['value']}" for p_ in parts], "match": ok,
                            "missing": miss, "quote": quote})
        if not ok:
            # advisory: the rows are XBRL-confirmed and the cited page may simply not reprint an earlier
            # year's column; the analyst should confirm the period's own page carries the components
            detail = "; ".join(miss) if miss else "no components recorded"
            findings.append({"severity": "Warning", "area": "aggregate-check",
                             "message": f"{r['line_item']} {r['period']} = {_fmt_value(float(r['value']))}: component(s) not printed on "
                                        f"{r['source_id']} p.{r['page']} ({detail}); cite the page that prints this period"})
    if n and not pool:
        if not has_any_pages:
            msg = "no cited page text available to spot-check any figure (needs sources/extract page text, or legacy PAGES_*.json / PAGES_*.txt)"
        else:
            msg = "no directly reported figure with page text could be spot-checked"
        findings.append({"severity": "Critical", "area": "spot-check", "message": msg})
    elif n and len(spot_results) < n:
        findings.append({"severity": "Warning", "area": "spot-check",
                         "message": f"only {len(spot_results)} of {n} requested figures had page text to check"})

    # ---------------- gate
    verified = [r for r in rows if r["method"] in ("xbrl", "xbrl-aggregate", "analysis", "xbrl-mismatch", "derived")]
    unverified = [r for r in rows if r["method"] == "unverified"]
    mismatches = [r for r in rows if r["method"] == "xbrl-mismatch"]
    for r in unverified:
        findings.append({"severity": "Critical", "area": "citation", "message": f"{r['line_item']} {r['period']}: {r['gap']}"})
    for r in mismatches:
        findings.append({"severity": "Warning", "area": "xbrl", "message": f"{r['line_item']} {r['period']}: {r['gap']}"})
    gate = "pass" if not unverified and not any(f["severity"] == "Critical" for f in findings) else "fail"

    # ---------------- outputs: a failed gate never leaves a facts file that looks complete
    if gate == "pass":
        facts_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_facts = facts_path.with_name(facts_path.name + ".tmp")
        with tmp_facts.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            w.writeheader()
            for r in rows:
                w.writerow({k: r[k] for k in FIELDS})
        tmp_facts.replace(facts_path)
        artifacts = [str(facts_path)]
        if write_quotes:
            quotes: dict[str, list[dict]] = {}
            for r, ptxt, needles in pool:
                quote = None
                for nd in needles:
                    quote = _quote_for(ptxt, nd)
                    if quote:
                        break
                if quote:
                    quotes.setdefault(r["line_item"], []).append(
                        {"text": quote, "source_id": r["source_id"], "page": r["page"], "period": r["period"], "value": r["value"]})
            for ag in agg_results:
                if ag["match"] and ag["quote"]:
                    quotes.setdefault(ag["line_item"], []).append(
                        {"text": ag["quote"], "source_id": ag["source_id"], "page": ag["page"], "period": ag["period"],
                         "value": ag["value"], "kind": "aggregate components"})
            quotes_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_quotes = quotes_path.with_name(quotes_path.name + ".tmp")
            tmp_quotes.write_text(json.dumps(quotes, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
            tmp_quotes.replace(quotes_path)
            artifacts.append(str(quotes_path))
    else:
        # a cache never stores a partial/failed result: remove any stale output from an earlier pass
        for stale in (facts_path, quotes_path if write_quotes else None):
            if stale is not None and stale.is_file():
                try:
                    stale.unlink()
                except OSError:
                    pass
        artifacts = []

    return {"status": "ok" if gate == "pass" else "failed", "gate": gate, "rows": rows, "quotes": len(pool),
            "spot_check": {"requested": n, "checked": len(spot_results), "matched": sum(1 for s in spot_results if s["match"]),
                           "results": spot_results, "zero_rows_not_sampled": len(nil_rows)},
            "aggregate_check": {"checked": len(agg_results), "matched": sum(1 for a_ in agg_results if a_["match"]), "results": agg_results},
            "findings": findings, "facts_path": str(facts_path), "quotes_path": str(quotes_path) if write_quotes else None,
            "counts": {"rows": len(rows), "xbrl": sum(1 for r in rows if r["method"] == "xbrl"),
                       "analysis": sum(1 for r in rows if r["method"] == "analysis"),
                       "xbrl_aggregate": sum(1 for r in rows if r["method"] == "xbrl-aggregate"),
                       "xbrl_mismatch": len(mismatches), "unverified": len(unverified),
                       "aggregates_checked": len(agg_results), "aggregates_matched": sum(1 for a_ in agg_results if a_["match"]),
                       "spot_checked": len(spot_results), "spot_matched": sum(1 for s in spot_results if s["match"])}}


def main(argv: list[str] | None = None) -> int:
    t0 = time.time()
    ap = argparse.ArgumentParser(description="Extract cited historical facts (facts.csv) and verbatim quotes (quotes.json) from XBRL + page-split text.")
    ap.add_argument("--run", required=True, help="run folder containing analysis.json and sources/")
    ap.add_argument("--facts", default=None, help="output CSV path (default: <run>/facts.csv)")
    ap.add_argument("--quotes", default=None, help="output quotes JSON path (default: <run>/quotes.json)")
    ap.add_argument("--spot-check", type=int, default=10, help="number of figures to verify against the cited page text (default 10; 0 disables)")
    ap.add_argument("--no-quotes", action="store_true", help="skip writing quotes.json")
    args = ap.parse_args(argv)
    run_dir = Path(args.run)
    if not run_dir.is_dir():
        return _bad_input(f"run folder not found: {run_dir}", time.time() - t0)
    try:
        res = extract(run_dir, Path(args.facts) if args.facts else None, Path(args.quotes) if args.quotes else None,
                      args.spot_check, not args.no_quotes)
    except (OSError, ValueError, KeyError) as exc:
        return _bad_input(f"{type(exc).__name__}: {exc}", time.time() - t0)
    if res.get("status") == "bad_input":
        return _bad_input(str(res.get("error")), time.time() - t0)

    counts = res["counts"]
    log(f"[extract_facts] {res['gate'].upper()}: {counts['rows']} rows ({counts['xbrl']} XBRL-verified, {counts['xbrl_aggregate']} XBRL aggregates, "
        f"{counts['analysis']} from analysis.json, {counts['xbrl_mismatch']} XBRL mismatches, {counts['unverified']} unverified)")
    for f in res["findings"]:
        log(f"  [{f['severity']}] {f['area']}: {f['message']}")
    if res["spot_check"]["requested"]:
        log(f"  spot-check: {res['spot_check']['matched']}/{res['spot_check']['checked']} matched against cited page text")
        for s in res["spot_check"]["results"]:
            log(f"    {'OK ' if s['match'] else 'BAD'} {s['line_item']} {s['period']} = {s['needle']}  {s['source_id']} p.{s['page']}")
    ag = res.get("aggregate_check") or {}
    if ag.get("checked"):
        log(f"  aggregate check: {ag['matched']}/{ag['checked']} model sums had every component printed on the cited page")
        for a_ in ag["results"]:
            if not a_["match"]:
                log(f"    NOTE {a_['line_item']} {a_['period']} = {a_['value']}  components not printed on the cited page: {', '.join(a_['missing']) or 'none recorded'}")
    warnings = [f["message"] for f in res["findings"] if f["severity"] in ("Critical", "Warning", "Info")]
    artifacts = ([res["facts_path"]] + ([res["quotes_path"]] if res.get("quotes_path") else [])) if res["gate"] == "pass" else []
    return emit("ok" if res["gate"] == "pass" else "failed", counts, warnings, artifacts, time.time() - t0)


def _bad_input(msg: str, dt: float) -> int:
    log(f"ERROR: {msg}")
    return emit("failed", {}, [msg], [], dt, exit_code=2)


if __name__ == "__main__":
    raise SystemExit(main())
