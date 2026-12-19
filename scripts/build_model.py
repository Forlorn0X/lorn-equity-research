#!/usr/bin/env python3
"""Lorn Equity Research: build the Excel model from analysis.json.

Everything forecast, every ratio and every run-rate is written as a live Excel
formula. The only hardcoded numbers are reported history, scenario drivers,
market inputs (price, WACC inputs, peer data, sensitivity axis values) and labels.

Usage:
    python build_model.py analysis.json --out out_dir
Writes:
    Lorn_<TICKER>_Model_<YYYYMMDD>.xlsx
Layout is documented in references/financial-model-spec.md and is fixed so
validate_model.py can audit it independently of this builder.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date as _date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

SCHEMA_VERSION = "1.0"

# ------------------------------------------------------------------ style constants
BLUE = "0000CC"      # hardcoded inputs
BLACK = "000000"     # formulas within the tab
GREEN = "008000"     # links to another tab (used for cross-sheet summary values)
GREY = "7F7F7F"
FILL_BLOCK = PatternFill("solid", fgColor="1F4E79")
FILL_HDR = PatternFill("solid", fgColor="D9E1F2")
FILL_INPUT = PatternFill("solid", fgColor="F7F9FC")
FILL_CHECK = PatternFill("solid", fgColor="BDD7EE")
FILL_SECTION = PatternFill("solid", fgColor="DDEBF7")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(bottom=THIN)
TITLE_FONT = Font(bold=True, color="FFFFFF", size=13)
HDR_FONT = Font(bold=True, color="1F4E79", size=10)
BOLD = Font(bold=True)

PCT = "0.0%"
PCT2 = "0.00%"
NUM = "#,##0;(#,##0)"
NUM1 = "#,##0.0;(#,##0.0)"
NUM2 = "#,##0.00;(#,##0.00)"
PRICE = "#,##0.00"
DAYS = "0.0"
MULT = '0.0"x"'
DIFF = "0.000;(0.000);0.000"

HIST = ["C", "D", "E"]
FCST = ["F", "G", "H", "I", "J"]
PERIOD_COLS = HIST + FCST
YEARS = ["2022A", "2023A", "2024A", "2025E", "2026E", "2027E", "2028E", "2029E"]

DISCLAIMER = (
    "For educational and research purposes only. This is not investment advice and not a recommendation "
    "to buy or sell any security. Figures come from the sources listed on the Cover tab and in analysis.json; "
    "verify before relying on them. Forecasts are assumptions, not facts.")

# Assumptions tab: (key, label, unit, number format, row)
DRIVERS = [
    ("revenueGrowth", "Revenue growth", "%", PCT, 7),
    ("grossMargin", "Gross margin", "% of revenue", PCT, 8),
    ("sgaPctRev", "SG&A", "% of revenue", PCT, 9),
    ("rndPctRev", "R&D", "% of revenue", PCT, 10),
    ("otherOpexPctRev", "Other operating expenses", "% of revenue", PCT, 11),
    ("daPctRev", "D&A", "% of revenue", PCT, 12),
    ("capexPctRev", "Capital expenditure", "% of revenue", PCT, 13),
    ("taxRate", "Tax rate", "% of pre-tax income", PCT, 14),
    ("dso", "Days sales outstanding (DSO)", "days", DAYS, 15),
    ("dio", "Days inventory outstanding (DIO)", "days", DAYS, 16),
    ("dpo", "Days payables outstanding (DPO)", "days", DAYS, 17),
    ("interestRateDebt", "Interest rate on opening debt", "%", PCT, 18),
    ("interestYieldCash", "Interest income yield on opening cash", "%", PCT, 19),
    ("payoutRatio", "Dividend payout ratio", "% of net income", PCT, 20),
    ("sharesOutstanding", "Diluted shares outstanding", "millions", NUM1, 21),
]

DRIVER_ROW = {k: r for k, _, _, _, r in DRIVERS}
SHEET_NAMES = ["Cover", "Assumptions", "Revenue", "IS", "BS", "CF", "WACC", "DCF", "Comps", "Scenarios", "Checks", "Charts"]


# ------------------------------------------------------------------ generic helpers
def _ref(sheet: str, cell: str) -> str:
    return f"'{sheet}'!{cell}"


def _prev(col: str) -> str:
    return PERIOD_COLS[PERIOD_COLS.index(col) - 1]


def _scenario_delta(driver_key: str) -> int:
    """Row on Scenarios tab holding the per-scenario delta for a driver."""
    return {"revenueGrowth": 6, "grossMargin": 7, "sgaPctRev": 8, "taxRate": 0,
            "terminalGrowth": 9, "exitMultiple": 10}[driver_key]


def style_title(ws, title: str, subtitle: str, ncols: int = 10) -> None:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
    c = ws.cell(row=1, column=1, value=title)
    c.font = TITLE_FONT
    for col in range(1, ncols + 1):
        ws.cell(row=1, column=col).fill = FILL_BLOCK
    ws.row_dimensions[1].height = 22
    ws.cell(row=2, column=1, value=subtitle).font = Font(italic=True, color=GREY, size=9)
    ws.freeze_panes = "C5"


def style_year_header(ws, ncols: int = 10, header_row: int = 4) -> None:
    hdr = ["Line item", "Unit"] + YEARS + [""] * max(0, ncols - 10)
    for i, val in enumerate(hdr[:ncols], start=1):
        c = ws.cell(row=header_row, column=i, value=val)
        if i <= 10:
            c.font = HDR_FONT
            c.fill = FILL_HDR
            c.alignment = Alignment(horizontal="center" if i > 2 else "left", vertical="center")
        c.border = BORDER
    ws.cell(row=header_row + 1, column=1)  # spacer


def section(ws, row: int, text: str, ncols: int = 10) -> None:
    c = ws.cell(row=row, column=1, value=text)
    c.font = Font(bold=True, color="1F4E79", size=10)
    for col in range(1, ncols + 1):
        ws.cell(row=row, column=col).fill = FILL_SECTION


def put(ws, coord: str, value, fmt: str | None = None, *, color: str = BLACK, bold: bool = False,
        fill: PatternFill | None = None, comment: str | None = None, align: str | None = None):
    c = ws[coord]
    c.value = value
    c.font = Font(color=color, bold=bold, size=10)
    if fmt:
        c.number_format = fmt
    if fill is not None:
        c.fill = fill
    if comment:
        c.comment = Comment(comment[:900], "Lorn Equity Research")
        c.comment.width = 320
        c.comment.height = 110
    if align:
        c.alignment = Alignment(horizontal=align)
    return c


def inp(ws, coord: str, value, fmt: str, comment: str):
    return put(ws, coord, value, fmt, color=BLUE, fill=FILL_INPUT, comment=comment)


def fml(ws, coord: str, formula: str, fmt: str, *, bold: bool = False, fill: PatternFill | None = None, link: bool = False):
    # No spaces after commas: keeps formulas compact and avoids a tokenizer quirk in the
    # pure-Python formulas engine; Excel and LibreOffice treat both forms identically.
    formula = formula.replace(", ", ",")
    return put(ws, coord, formula, fmt, color=GREEN if link else BLACK, bold=bold, fill=fill)


def label(ws, coord: str, text: str, *, bold: bool = False, indent: int = 0):
    c = ws.cell(row=ws[coord].row, column=ws[coord].column, value=text)
    c.font = Font(bold=bold, size=10)
    if indent:
        c.alignment = Alignment(indent=indent)
    return c


def check(ws, coord: str, formula: str):
    formula = formula.replace(", ", ",")
    if not formula.startswith("="):
        formula = "=" + formula
    return put(ws, coord, formula, "TRUE/FALSE", fill=FILL_CHECK, bold=True, align="center")


def widths(ws, spec: dict[int, float]):
    for col, w in spec.items():
        ws.column_dimensions[get_column_letter(col)].width = w


def cite_text(analysis: dict, key: str, fallback: str = "") -> str:
    """Build a cell comment from history.citations[key] or the default citation."""
    hist = analysis.get("history", {})
    cits = hist.get("citations") or {}
    c = cits.get(key) or cits.get(fallback) or hist.get("defaultCitation")
    sources = {s["id"]: s for s in analysis.get("sources", [])}
    if not c:
        s = analysis["sources"][0]
        return f"Source {s['id']} | {s.get('title','')} | page not recorded per cell (see analysis.json history.citations) | {s.get('locator','')}"
    s = sources.get(c.get("source"), {})
    page = c.get("page", "n/a")
    return f"{c.get('source','S?')} | {s.get('title','')} | p.{page} | {s.get('locator','')} | {c.get('note','')}".strip()


def assumption_comment(key: str) -> str:
    return (f"Base-case assumption from analysis.json assumptions.drivers.{key}. "
            "Blue input: change here to re-drive the model; every forecast cell is a formula.")


def period_range(sheet: str, row: int, cols: list[str]) -> str:
    return f"{_ref(sheet, cols[0] + str(row))}:{_ref(sheet, cols[-1] + str(row))}"


def and_all(parts: list[str]) -> str:
    return "AND(" + ", ".join(parts) + ")"


# ==== BUILDERS ====
def build_cover(wb, a: dict):
    ws = wb["Cover"]
    co, run = a["company"], a["run"]
    style_title(ws, "Lorn Equity Research — Financial Model", "Portable equity research model (openpyxl; live formulas).", 10)
    rows = [
        ("Company", co["name"]),
        ("Ticker / exchange", f"{co['tickerSource']} ({co['exchange']})"),
        ("Currency / units", f"{co['currency']}, {co['units']}"),
        ("Fiscal year end", co["fiscalYearEnd"]),
        ("Industry", co.get("industry", "")),
        ("Sector pack", co.get("sectorPack") or "standard (DCF + comps)"),
        ("Model date", run["date"]),
        ("Run mode", run["mode"]),
    ]
    r = 4
    for k, v in rows:
        put(ws, f"A{r}", k, bold=True)
        put(ws, f"B{r}", v)
        r += 1
    r = 13
    put(ws, f"A{r}", "Valuation snapshot", bold=True).fill = FILL_SECTION
    snapshot = [
        ("Current share price", "='WACC'!C13", PRICE),
        ("Base-case DCF value per share", "='DCF'!C28", PRICE),
        ("Comps implied value per share", "='Comps'!F30", PRICE),
        ("Probability-weighted price target", "='Scenarios'!B72", PRICE),
        ("Upside/(downside) to target", "='Scenarios'!B74", PCT),
        ("Rating", "='Scenarios'!B75", None),
    ]
    for i, (k, f, fmt) in enumerate(snapshot):
        put(ws, f"A{14+i}", k)
        fml(ws, f"B{14+i}", f, fmt or "@", bold=(k.startswith("Probability") or k == "Rating"), link=True)
    put(ws, "A21", "Colour legend", bold=True).fill = FILL_SECTION
    put(ws, "A22", "Blue font on pale fill = hardcoded input (reported history, driver, market input); every input cell has a source comment", color=BLUE)
    put(ws, "A23", "Black font = formula calculated on this tab", color=BLACK)
    put(ws, "A24", "Green font = link to another tab", color=GREEN)
    put(ws, "A25", "Ice-blue fill = check cell (TRUE is good)", fill=FILL_CHECK)
    put(ws, "A27", "Sheets", bold=True).fill = FILL_SECTION
    sheet_notes = [
        ("Assumptions", "Blue driver inputs for the five forecast years, terminal inputs and rating thresholds."),
        ("Revenue", "Segment revenue build, growth, cost of revenue and gross margin."),
        ("IS", "Income statement from revenue to diluted EPS and EBITDA."),
        ("BS", "Balance sheet with cash from CF and retained-earnings roll-forward."),
        ("CF", "Indirect cash flow statement; ending cash feeds the balance sheet."),
        ("WACC", "Cost of equity/debt, capital weights and WACC."),
        ("DCF", "Unlevered FCF, Gordon and exit-multiple terminal values, three 5x5 sensitivity grids."),
        ("Comps", "Peer multiples, quartile statistics and implied value per share."),
        ("Scenarios", "Bear/Base/Bull deltas, scenario FCF, probability-weighted target and rating."),
        ("Checks", "Model integrity checks; master status must be TRUE."),
        ("Charts", "Native Excel charts fed from workbook ranges."),
    ]
    for i, (s, note) in enumerate(sheet_notes):
        put(ws, f"A{28+i}", s, bold=True)
        put(ws, f"B{28+i}", note)
    put(ws, "A41", "Sources", bold=True).fill = FILL_SECTION
    for i, s in enumerate(a.get("sources", [])):
        put(ws, f"A{42+i}", f"{s['id']}: {s.get('title','')} ({s.get('kind','')}; accessed {s.get('retrievedAt','')}) — {s.get('locator','')}")
    r = 42 + len(a.get("sources", [])) + 1
    put(ws, f"A{r}", "Disclaimer", bold=True).fill = FILL_SECTION
    put(ws, f"A{r+1}", DISCLAIMER)
    put(ws, f"A{r+3}", "Model conventions: no circular references; interest is computed on opening debt and cash. "
                        "Forecast cells contain formulas only. If the workbook has not been recalculated by LibreOffice or Excel, "
                        "formula results may display blank until opened in a spreadsheet application.")
    widths(ws, {1: 46, 2: 110, 3: 14, 4: 14})
    for rr in range(4, 42):
        ws.cell(row=rr, column=2).alignment = Alignment(wrap_text=False)


def build_assumptions(wb, a: dict):
    ws = wb["Assumptions"]
    co = a["company"]
    style_title(ws, "Assumptions — Base-case drivers", f"{co['name']} ({co['tickerSource']}) | {co['currency']} {co['units']} | blue = input, change only blue cells", 10)
    style_year_header(ws)
    section(ws, 6, "Operating drivers — Base case (apply to forecast columns F:J)")
    drv = a["assumptions"]["drivers"]
    for key, lab, unit, fmt, row in DRIVERS:
        put(ws, f"A{row}", lab)
        put(ws, f"B{row}", unit, color=GREY)
        for i, col in enumerate(FCST):
            inp(ws, f"{col}{row}", drv[key][i], fmt, assumption_comment(key))
    section(ws, 23, "Terminal value inputs")
    term = a["assumptions"]["terminal"]
    put(ws, "A24", "Terminal growth rate (g)")
    put(ws, "B24", "%", color=GREY)
    inp(ws, "C24", term["growthRate"], PCT, "Terminal growth from analysis.json assumptions.terminal.growthRate (must be below WACC).")
    put(ws, "A25", "Exit multiple (EV/EBITDA)")
    put(ws, "B25", "x", color=GREY)
    inp(ws, "C25", term["exitMultiple"], MULT, "Terminal exit multiple from analysis.json assumptions.terminal.exitMultiple.")
    put(ws, "A26", "Terminal weight — Gordon growth")
    put(ws, "B26", "%", color=GREY)
    inp(ws, "C26", term["gordonWeight"], PCT, "Weight on Gordon growth terminal value (analysis.json assumptions.terminal.gordonWeight).")
    put(ws, "A27", "Terminal weight — exit multiple")
    put(ws, "B27", "%", color=GREY)
    inp(ws, "C27", term["exitWeight"], PCT, "Weight on exit-multiple terminal value (analysis.json assumptions.terminal.exitWeight).")
    put(ws, "A28", "Check: terminal weights sum to 100%")
    check(ws, "C28", "=ABS(C26+C27-1)<0.000001")
    section(ws, 30, "Rating thresholds (applied to probability-weighted upside)")
    put(ws, "A31", "BUY minimum upside to target")
    put(ws, "B31", "%", color=GREY)
    thr = a["assumptions"].get("thresholds", {"buyUpside": 0.15, "sellUpside": -0.10})
    inp(ws, "C31", thr["buyUpside"], PCT, "Rating threshold from analysis.json assumptions.thresholds.buyUpside (research convention, not advice).")
    put(ws, "A32", "SELL maximum upside to target")
    put(ws, "B32", "%", color=GREY)
    inp(ws, "C32", thr["sellUpside"], PCT, "Rating threshold from analysis.json assumptions.thresholds.sellUpside (negative number).")
    widths(ws, {1: 44, 2: 16})
    for i in range(len(PERIOD_COLS)):
        ws.column_dimensions[get_column_letter(3 + i)].width = 12


def build_revenue(wb, a: dict):
    ws = wb["Revenue"]
    co, h = a["company"], a["history"]
    style_title(ws, "Revenue — segment build", f"{co['name']} | {co['currency']} {co['units']} | historical = blue inputs, forecast = formulas", 10)
    style_year_header(ws)
    section(ws, 6, "Revenue by segment")
    seg = h["segments"]
    names = seg["names"]
    rows_for_seg = [7, 8, 9, 10][: len(names)]
    for name, row in zip(names, rows_for_seg):
        put(ws, f"A{row}", f"Segment — {name}")
        for i, col in enumerate(HIST):
            inp(ws, f"{col}{row}", seg["values"][name][i], NUM1,
                cite_text(a, f"history.segments.{name}", "history.defaultCitation"))
        for col in FCST:
            fml(ws, f"{col}{row}", f"={_prev(col)}{row}*(1+Assumptions!{col}$7)", NUM1)
    total_row = 11
    put(ws, f"A{total_row}", "Total revenue", bold=True)
    for col in PERIOD_COLS:
        fmt = NUM1
        fml(ws, f"{col}{total_row}", f"=SUM({col}{rows_for_seg[0]}:{col}{rows_for_seg[-1]})", fmt, bold=True)
    growth_row = 12
    put(ws, f"A{growth_row}", "Revenue growth %", color=GREY)
    for col in PERIOD_COLS:
        if col == "C":
            continue
        fml(ws, f"{col}{growth_row}", f"={col}{total_row}/{_prev(col)}{total_row}-1", PCT)
    section(ws, 14, "Cost of revenue and gross profit")
    put(ws, "A15", "Cost of revenue")
    for i, col in enumerate(HIST):
        # historical COGS uses the same citation container as the income statement
        inp(ws, f"{col}15", h["incomeStatement"]["costOfRevenue"][i], NUM1,
            cite_text(a, "history.incomeStatement.costOfRevenue", "history.defaultCitation"))
    for col in FCST:
        fml(ws, f"{col}15", f"={col}11*(1-Assumptions!{col}$8)", NUM1)
    put(ws, "A16", "Gross profit")
    for col in PERIOD_COLS:
        fml(ws, f"{col}16", f"={col}11-{col}15", NUM1, bold=True)
    put(ws, "A17", "Gross margin %")
    for col in PERIOD_COLS:
        fml(ws, f"{col}17", f"={col}16/{col}11", PCT)
    # Segment mix rows 19.. (after COGS block; fixed rows for up to 4 segments)
    section(ws, 19, "Segment mix (% of total revenue)")
    for i, name in enumerate(names):
        r = 20 + i
        put(ws, f"A{r}", f"{name} share of total")
        for col in PERIOD_COLS:
            fml(ws, f"{col}{r}", f"={col}{rows_for_seg[i]}/{col}{total_row}", PCT)
    widths(ws, {1: 40, 2: 10})
    for i in range(len(PERIOD_COLS)):
        ws.column_dimensions[get_column_letter(3 + i)].width = 12


# ==== BUILDERS2 ====
def build_is(wb, a: dict):
    ws = wb["IS"]
    co, h = a["company"], a["history"]
    inc = h["incomeStatement"]
    style_title(ws, "Income statement", f"{co['name']} | {co['currency']} {co['units']} except per-share data | historical = blue inputs, forecast = formulas", 10)
    style_year_header(ws)

    def hist_row(row: int, label_text: str, key: str, fmt: str, *, bold: bool = False):
        put(ws, f"A{row}", label_text, bold=bold)
        for i, col in enumerate(HIST):
            inp(ws, f"{col}{row}", inc[key][i], fmt, cite_text(a, f"history.incomeStatement.{key}", "history.defaultCitation"))

    put(ws, "A6", "Revenue", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}6", f"=Revenue!{col}11", NUM1, bold=True, link=True)
    put(ws, "A7", "Cost of revenue")
    for col in PERIOD_COLS:
        fml(ws, f"{col}7", f"=Revenue!{col}15", NUM1, link=True)
    put(ws, "A8", "Gross profit", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}8", f"={col}6-{col}7", NUM1, bold=True)
    hist_row(9, "Selling, general & administrative (SG&A)", "sga", NUM1)
    hist_row(10, "Research & development (R&D)", "rnd", NUM1)
    hist_row(11, "Other operating expenses", "otherOpex", NUM1)
    for row, key in ((9, "sgaPctRev"), (10, "rndPctRev"), (11, "otherOpexPctRev")):
        for col in FCST:
            fml(ws, f"{col}{row}", f"={col}6*Assumptions!{col}${DRIVER_ROW[key]}", NUM1)
    put(ws, "A12", "Total operating expenses")
    for col in PERIOD_COLS:
        fml(ws, f"{col}12", f"=SUM({col}9:{col}11)", NUM1)
    put(ws, "A13", "EBIT (operating income)", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}13", f"={col}8-{col}12", NUM1, bold=True)
    hist_row(14, "Interest expense", "interestExpense", NUM1)
    hist_row(15, "Interest income", "interestIncome", NUM1)
    hist_row(16, "Other income/(expense), net", "otherIncome", NUM1)
    for col in FCST:
        prev = _prev(col)
        fml(ws, f"{col}14", f"=BS!{prev}18*Assumptions!{col}$18", NUM1)       # opening debt x rate
        fml(ws, f"{col}15", f"=BS!{prev}6*Assumptions!{col}$19", NUM1)        # opening cash x yield
        fml(ws, f"{col}16", "=0", NUM1)                                       # forecast other income = 0 (last actual may contain one-offs)
    put(ws, "A17", "Pre-tax income", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}17", f"={col}13-{col}14+{col}15+{col}16", NUM1, bold=True)
    hist_row(18, "Income tax expense", "tax", NUM1)
    for col in FCST:
        fml(ws, f"{col}18", f"={col}17*Assumptions!{col}${DRIVER_ROW['taxRate']}", NUM1)
    put(ws, "A19", "Net income", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}19", f"={col}17-{col}18", NUM1, bold=True)
    put(ws, "A20", "Net income margin %")
    for col in PERIOD_COLS:
        fml(ws, f"{col}20", f"={col}19/{col}6", PCT)
    hist_row(21, "Diluted shares outstanding (millions)", "shares", NUM1)
    for col in FCST:
        fml(ws, f"{col}21", f"=Assumptions!{col}${DRIVER_ROW['sharesOutstanding']}", NUM1)
    put(ws, "A22", "Diluted EPS", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}22", f"={col}19/{col}21", NUM2, bold=True)
    put(ws, "A23", "Dividends per share (DPS)")
    for col in FCST:
        fml(ws, f"{col}23", f"={col}22*Assumptions!{col}${DRIVER_ROW['payoutRatio']}", NUM2)
    put(ws, "A24", "EBITDA", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}24", f"={col}13+CF!{col}7", NUM1, bold=True, link=True)
    put(ws, "A25", "EBITDA margin %")
    for col in PERIOD_COLS:
        fml(ws, f"{col}25", f"={col}24/{col}6", PCT)
    widths(ws, {1: 42, 2: 10})
    for i in range(len(PERIOD_COLS)):
        ws.column_dimensions[get_column_letter(3 + i)].width = 12


def build_cf(wb, a: dict):
    ws = wb["CF"]
    co, h = a["company"], a["history"]
    cf = h["cashFlow"]
    style_title(ws, "Cash flow statement (indirect method)", f"{co['name']} | {co['currency']} {co['units']} | historical = blue inputs, forecast = formulas", 10)
    style_year_header(ws)

    put(ws, "A6", "Net income", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}6", f"=IS!{col}19", NUM1, bold=True, link=True)

    put(ws, "A7", "Depreciation & amortisation (D&A)")
    for i, col in enumerate(HIST):
        inp(ws, f"{col}7", cf["dna"][i], NUM1, cite_text(a, "history.cashFlow.dna", "history.defaultCitation"))
    for col in FCST:
        fml(ws, f"{col}7", f"=Revenue!{col}11*Assumptions!{col}${DRIVER_ROW['daPctRev']}", NUM1)

    put(ws, "A8", "Change in working capital (increase in NWC deducted)")
    opening = h["balanceSheet"]["opening"]
    # C: first historical year uses explicit opening AR/Inventory/AP in rows 30-32
    fml(ws, "C8", "=-((BS!C7-$C$30)+(BS!C8-$C$31)-(BS!C15-$C$32))", NUM1)
    for col in ["D", "E"] + FCST:
        p = _prev(col)
        fml(ws, f"{col}8", f"=-((BS!{col}7-BS!{p}7)+(BS!{col}8-BS!{p}8)-(BS!{col}15-BS!{p}15))", NUM1)

    put(ws, "A9", "Cash flow from operations", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}9", f"=SUM({col}6:{col}8)", NUM1, bold=True)

    put(ws, "A10", "Capital expenditure (capex)")
    for i, col in enumerate(HIST):
        inp(ws, f"{col}10", cf["capex"][i], NUM1, cite_text(a, "history.cashFlow.capex", "history.defaultCitation"))
    for col in FCST:
        fml(ws, f"{col}10", f"=-Revenue!{col}11*Assumptions!{col}${DRIVER_ROW['capexPctRev']}", NUM1)

    put(ws, "A11", "Other investing cash flow")
    for i, col in enumerate(HIST):
        inp(ws, f"{col}11", cf["otherInvesting"][i], NUM1, cite_text(a, "history.cashFlow.otherInvesting", "history.defaultCitation"))
    for col in FCST:
        fml(ws, f"{col}11", "=0", NUM1)

    put(ws, "A12", "Cash flow from investing", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}12", f"={col}10+{col}11", NUM1, bold=True)

    put(ws, "A13", "Dividends paid")
    for i, col in enumerate(HIST):
        inp(ws, f"{col}13", cf["dividends"][i], NUM1, cite_text(a, "history.cashFlow.dividends", "history.defaultCitation"))
    for col in FCST:
        fml(ws, f"{col}13", f"=-IS!{col}19*Assumptions!{col}${DRIVER_ROW['payoutRatio']}", NUM1)

    put(ws, "A14", "Net debt issuance/(repayment)")
    for i, col in enumerate(HIST):
        inp(ws, f"{col}14", cf["netDebtIssuance"][i], NUM1, cite_text(a, "history.cashFlow.netDebtIssuance", "history.defaultCitation"))
    for col in FCST:
        fml(ws, f"{col}14", f"={_prev(col)}14*0", NUM1)  # no new net debt assumed in forecasts; change in Assumptions/CF to model otherwise

    put(ws, "A15", "Other financing cash flow")
    for i, col in enumerate(HIST):
        inp(ws, f"{col}15", cf["otherFinancing"][i], NUM1, cite_text(a, "history.cashFlow.otherFinancing", "history.defaultCitation"))
    for col in FCST:
        fml(ws, f"{col}15", "=0", NUM1)

    put(ws, "A16", "Cash flow from financing", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}16", f"=SUM({col}13:{col}15)", NUM1, bold=True)

    put(ws, "A17", "Net change in cash", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}17", f"={col}9+{col}12+{col}16", NUM1, bold=True)

    put(ws, "A18", "Beginning cash")
    inp(ws, "C18", cf["beginningCash"][0], NUM1, cite_text(a, "history.cashFlow.beginningCash", "history.defaultCitation"))
    fml(ws, "D18", "=C19", NUM1)
    fml(ws, "E18", "=D19", NUM1)
    for col in FCST:
        fml(ws, f"{col}18", f"={_prev(col)}19", NUM1)

    put(ws, "A19", "Ending cash", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}19", f"={col}18+{col}17", NUM1, bold=True)

    put(ws, "A20", "Free cash flow (CFO + capex)")
    for col in PERIOD_COLS:
        fml(ws, f"{col}20", f"={col}9+{col}10", NUM1)

    section(ws, 28, "Opening working capital at the start of the first historical year")
    put(ws, "A30", "Accounts receivable (opening)")
    inp(ws, "C30", opening["accountsReceivable"], NUM1, cite_text(a, "history.balanceSheet.opening.accountsReceivable", "history.defaultCitation"))
    put(ws, "A31", "Inventory (opening)")
    inp(ws, "C31", opening["inventory"], NUM1, cite_text(a, "history.balanceSheet.opening.inventory", "history.defaultCitation"))
    put(ws, "A32", "Accounts payable (opening)")
    inp(ws, "C32", opening["accountsPayable"], NUM1, cite_text(a, "history.balanceSheet.opening.accountsPayable", "history.defaultCitation"))
    put(ws, "A34", "Note", color=GREY)
    put(ws, "C34", "Forecast net debt issuance, other investing and other financing are held at zero by formula: the historical other-investing/other-financing lines are balancing aggregates (including non-cash reconciling items absorbed by the simplified CFO build) and are not carried forward. Replace those formulas with input rows linked to your financing plan if needed.", color=GREY)
    widths(ws, {1: 52, 2: 10})
    for i in range(len(PERIOD_COLS)):
        ws.column_dimensions[get_column_letter(3 + i)].width = 12


def build_bs(wb, a: dict):
    ws = wb["BS"]
    co, h = a["company"], a["history"]
    bs = h["balanceSheet"]
    style_title(ws, "Balance sheet", f"{co['name']} | {co['currency']} {co['units']} | historical = blue inputs, forecast = formulas", 10)
    style_year_header(ws)

    def hist_bs(row: int, label_text: str, key: str, fmt: str = NUM1, bold: bool = False):
        put(ws, f"A{row}", label_text, bold=bold)
        for i, col in enumerate(HIST):
            inp(ws, f"{col}{row}", bs[key][i], fmt, cite_text(a, f"history.balanceSheet.{key}", "history.defaultCitation"))

    hist_bs(6, "Cash and cash equivalents", "cash")
    for col in FCST:
        fml(ws, f"{col}6", f"=CF!{col}19", NUM1, link=True)

    put(ws, "A7", "Accounts receivable")
    for i, col in enumerate(HIST):
        inp(ws, f"{col}7", bs["accountsReceivable"][i], NUM1, cite_text(a, "history.balanceSheet.accountsReceivable", "history.defaultCitation"))
    for col in FCST:
        fml(ws, f"{col}7", f"=Revenue!{col}11/365*Assumptions!{col}${DRIVER_ROW['dso']}", NUM1)

    put(ws, "A8", "Inventory")
    for i, col in enumerate(HIST):
        inp(ws, f"{col}8", bs["inventory"][i], NUM1, cite_text(a, "history.balanceSheet.inventory", "history.defaultCitation"))
    for col in FCST:
        fml(ws, f"{col}8", f"=Revenue!{col}15/365*Assumptions!{col}${DRIVER_ROW['dio']}", NUM1)

    hist_bs(9, "Other current assets", "otherCurrentAssets")
    for col in FCST:
        fml(ws, f"{col}9", f"={_prev(col)}9", NUM1)
    put(ws, "A10", "Total current assets", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}10", f"=SUM({col}6:{col}9)", NUM1, bold=True)

    hist_bs(11, "Property, plant & equipment, net", "ppeNet")
    for col in FCST:
        fml(ws, f"{col}11", f"={_prev(col)}11-CF!{col}10-CF!{col}7", NUM1)
    hist_bs(12, "Goodwill & intangibles", "goodwillIntangibles")
    for col in FCST:
        fml(ws, f"{col}12", f"={_prev(col)}12", NUM1)
    hist_bs(13, "Other non-current assets", "otherNonCurrentAssets")
    for col in FCST:
        fml(ws, f"{col}13", f"={_prev(col)}13", NUM1)
    put(ws, "A14", "Total assets", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}14", f"={col}10+{col}11+{col}12+{col}13", NUM1, bold=True)

    # Liabilities and equity (fixed rows; see references/financial-model-spec.md)
    put(ws, "A15", "Accounts payable")
    for i, col in enumerate(HIST):
        inp(ws, f"{col}15", bs["accountsPayable"][i], NUM1, cite_text(a, "history.balanceSheet.accountsPayable", "history.defaultCitation"))
    for col in FCST:
        fml(ws, f"{col}15", f"=Revenue!{col}15/365*Assumptions!{col}${DRIVER_ROW['dpo']}", NUM1)

    hist_bs(16, "Other current liabilities", "otherCurrentLiabilities")
    for col in FCST:
        fml(ws, f"{col}16", f"={_prev(col)}16", NUM1)
    put(ws, "A17", "Total current liabilities", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}17", f"={col}15+{col}16", NUM1, bold=True)

    hist_bs(18, "Long-term debt", "longTermDebt")
    for col in FCST:
        fml(ws, f"{col}18", f"={_prev(col)}18+CF!{col}14", NUM1)
    hist_bs(19, "Other non-current liabilities", "otherNonCurrentLiabilities")
    for col in FCST:
        fml(ws, f"{col}19", f"={_prev(col)}19", NUM1)
    put(ws, "A20", "Total liabilities", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}20", f"={col}17+{col}18+{col}19", NUM1, bold=True)

    hist_bs(21, "Common stock & additional paid-in capital", "commonStockApic")
    for col in FCST:
        fml(ws, f"{col}21", f"={_prev(col)}21", NUM1)
    hist_bs(22, "Retained earnings", "retainedEarnings")
    for col in FCST:
        fml(ws, f"{col}22", f"={_prev(col)}22+IS!{col}19+CF!{col}13", NUM1)
    hist_bs(23, "Other equity (AOCI, minority interest, etc.)", "otherEquity")
    for col in FCST:
        fml(ws, f"{col}23", f"={_prev(col)}23", NUM1)
    put(ws, "A24", "Total equity", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}24", f"=SUM({col}21:{col}23)", NUM1, bold=True)
    put(ws, "A25", "Total liabilities and equity", bold=True)
    for col in PERIOD_COLS:
        fml(ws, f"{col}25", f"={col}20+{col}24", NUM1, bold=True)

    put(ws, "A26", "Check: total assets − (total liabilities + equity)  [must be 0]")
    for col in PERIOD_COLS:
        fml(ws, f"{col}26", f"={col}14-{col}25", DIFF)
    put(ws, "A27", "Total debt")
    for col in PERIOD_COLS:
        fml(ws, f"{col}27", f"={col}18", NUM1)
    put(ws, "A28", "Net debt (total debt − cash)")
    for col in PERIOD_COLS:
        fml(ws, f"{col}28", f"={col}18-{col}6", NUM1)
    put(ws, "A30", "Note: cash on the forecast balance sheet is linked from the cash flow statement; "
                   "the balance sheet check in row 26 proves the three statements stay integrated.")
    widths(ws, {1: 52, 2: 10})
    for i in range(len(PERIOD_COLS)):
        ws.column_dimensions[get_column_letter(3 + i)].width = 12
    return ws


def build_wacc(wb, a: dict):
    ws = wb["WACC"]
    co = a["company"]
    w = a["assumptions"]["waccInputs"]
    style_title(ws, "WACC — weighted average cost of capital", f"{co['name']} | inputs in column C (blue); formulas in black", 10)
    for i, h in enumerate(["Item", "Unit", "Value"]):
        c = ws.cell(row=4, column=1 + i, value=h)
        c.font = HDR_FONT
        c.fill = FILL_HDR
    rows = [
        (6, "Risk-free rate", "%", "riskFree", w["riskFree"], PCT, "analysis.json assumptions.waccInputs.riskFree"),
        (7, "Equity risk premium", "%", "erp", w["erp"], PCT, "analysis.json assumptions.waccInputs.erp"),
        (8, "Beta (levered)", "x", "beta", w["beta"], NUM2, "analysis.json assumptions.waccInputs.beta"),
        (10, "Pre-tax cost of debt", "%", "costOfDebtPreTax", w["costOfDebtPreTax"], PCT, "analysis.json assumptions.waccInputs.costOfDebtPreTax"),
        (13, "Current share price", "per share", "sharePrice", w["sharePrice"], PRICE, "analysis.json assumptions.waccInputs.sharePrice (market data; record date in run.date)"),
        (14, "Diluted shares outstanding", "millions", "dilutedShares", w["dilutedShares"], NUM1, "analysis.json assumptions.waccInputs.dilutedShares"),
    ]
    fmt_by_row = {6: PCT, 7: PCT, 8: NUM2, 10: PCT, 13: PRICE, 14: NUM1}
    unit_by_row = {6: "%", 7: "%", 8: "x", 10: "%", 13: "per share", 14: "millions"}
    # label/unit for input rows, other rows as formulas
    for r, lab, unit, _k, val, fmt, com in rows:
        put(ws, f"A{r}", lab)
        put(ws, f"B{r}", unit, color=GREY)
        inp(ws, f"C{r}", val, fmt, com)
    put(ws, "A9", "Cost of equity (CAPM)")
    put(ws, "B9", "%", color=GREY)
    fml(ws, "C9", "=C6+C8*C7", PCT)
    put(ws, "A11", "Tax rate (forecast)")
    put(ws, "B11", "%", color=GREY)
    fml(ws, "C11", "=Assumptions!F14", PCT)
    put(ws, "A12", "After-tax cost of debt")
    put(ws, "B12", "%", color=GREY)
    fml(ws, "C12", "=C10*(1-C11)", PCT)
    put(ws, "A15", "Market value of equity")
    put(ws, "B15", co["currency"], color=GREY)
    fml(ws, "C15", "=C13*C14", NUM1)
    put(ws, "A16", "Total debt (latest actual)")
    put(ws, "B16", co["currency"], color=GREY)
    fml(ws, "C16", "=BS!E18", NUM1, link=True)
    put(ws, "A17", "Cash (latest actual)")
    put(ws, "B17", co["currency"], color=GREY)
    fml(ws, "C17", "=BS!E6", NUM1, link=True)
    put(ws, "A18", "Net debt")
    put(ws, "B18", co["currency"], color=GREY)
    fml(ws, "C18", "=C16-C17", NUM1)
    put(ws, "A19", "Enterprise value (market cap + net debt)")
    put(ws, "B19", co["currency"], color=GREY)
    fml(ws, "C19", "=C15+C18", NUM1)
    put(ws, "A20", "Equity weight")
    put(ws, "B20", "%", color=GREY)
    fml(ws, "C20", "=C15/C19", PCT)
    put(ws, "A21", "Debt weight")
    put(ws, "B21", "%", color=GREY)
    fml(ws, "C21", "=C18/C19", PCT)
    put(ws, "A22", "WACC", bold=True)
    put(ws, "B22", "%", color=GREY)
    fml(ws, "C22", "=C20*C9+C21*C12", PCT, bold=True)
    put(ws, "A23", "Terminal growth rate (g)")
    put(ws, "B23", "%", color=GREY)
    fml(ws, "C23", "=Assumptions!C24", PCT, link=True)
    put(ws, "A24", "Exit multiple")
    put(ws, "B24", "x", color=GREY)
    fml(ws, "C24", "=Assumptions!C25", MULT, link=True)
    put(ws, "A25", "Terminal weight — Gordon")
    put(ws, "B25", "%", color=GREY)
    fml(ws, "C25", "=Assumptions!C26", PCT, link=True)
    put(ws, "A26", "Terminal weight — exit multiple")
    put(ws, "B26", "%", color=GREY)
    fml(ws, "C26", "=Assumptions!C27", PCT, link=True)
    put(ws, "A27", "Check: WACC exceeds terminal growth")
    check(ws, "C27", "=C22>C23")
    put(ws, "A28", "Check: capital weights sum to 100%")
    check(ws, "C28", "=ABS(C20+C21-1)<0.000001")
    put(ws, "A30", "Check: debt + equity weights use market value of equity and net debt; the same WACC discounts unlevered FCF on the DCF tab and every scenario on the Scenarios tab.")
    widths(ws, {1: 48, 2: 14, 3: 16})
    return ws


# ==== BUILDERS3 ====
def _pv_fcf_expr(w: str) -> str:
    """Sum of discounted unlevered FCF over the five forecast columns (DCF tab refs)."""
    return " + ".join(f"$F$11/(1+{w})^$F$12" if c == "F" else f"${c}$11/(1+{w})^${c}$12" for c in FCST)


def _gordon_expr(w: str, g: str) -> str:
    return f"$J$11*(1+{g})/({w}-{g})/(1+{w})^$J$12"


def _exit_expr(w: str, m: str) -> str:
    return f"IS!$J$24*{m}/(1+{w})^$J$12"


def build_dcf(wb, a: dict):
    ws = wb["DCF"]
    co = a["company"]
    style_title(ws, "DCF — unlevered free cash flow and sensitivity", f"{co['name']} | {co['currency']} {co['units']} | forecast columns F:J; blue = input only on other tabs, every cell here is a formula", 10)
    style_year_header(ws)
    row_defs = [
        (6, "EBIT", "=IS!{c}13", NUM1, "=IS!{c}13"),
        (7, "NOPAT = EBIT × (1 − tax rate)", "={c}6*(1-Assumptions!{c}$14)", NUM1, None),
        (8, "Add: D&A", "=CF!{c}7", NUM1, None),
        (9, "Less: capital expenditure", "=CF!{c}10", NUM1, None),
        (10, "Less: increase in net working capital", "=CF!{c}8", NUM1, None),
        (11, "Unlevered free cash flow (FCF)", "={c}7+{c}8+{c}9+{c}10", NUM1, None),
        (13, "Discount factor @ WACC", "=1/(1+WACC!$C$22)^{c}12", "0.0000", None),
        (14, "PV of FCF", "={c}11*{c}13", NUM1, None),
    ]
    for row, lab, tmpl, fmt, _ in row_defs:
        put(ws, f"A{row}", lab, bold=row in (6, 11, 14))
        for col in FCST:
            formula = tmpl.replace("{c}", col)
            fml(ws, f"{col}{row}", formula, fmt, bold=row in (11, 14))
    put(ws, "A12", "Discount period (years)")
    for i, col in enumerate(FCST):
        if i == 0:
            fml(ws, f"{col}12", "=1", DAYS)
        else:
            fml(ws, f"{col}12", f"={_prev(col)}12+1", DAYS)
    # Terminal value rows (J only)
    put(ws, "A15", "Terminal value — Gordon growth (at end of FY2031E)")
    put(ws, "A16", "PV of terminal value — Gordon growth")
    put(ws, "A17", "Terminal value — exit multiple × terminal EBITDA")
    put(ws, "A18", "PV of terminal value — exit multiple")
    put(ws, "A19", "PV of terminal value — weighted blend", bold=True)
    fml(ws, "J15", "=J11*(1+Assumptions!$C$24)/(WACC!$C$22-Assumptions!$C$24)", NUM1)
    fml(ws, "J16", "=J15*J13", NUM1)
    fml(ws, "J17", "=IS!J24*Assumptions!$C$25", NUM1)
    fml(ws, "J18", "=J17*J13", NUM1)
    fml(ws, "J19", "=Assumptions!$C$26*J16+Assumptions!$C$27*J18", NUM1, bold=True)

    section(ws, 22, "Valuation summary — Base case")
    summary = [
        (22, "PV of forecast FCF (FY2027E–FY2031E)", "=SUM(F14:J14)", NUM1),
        (23, "PV of terminal value (weighted blend)", "=J19", NUM1),
        (24, "Enterprise value", "=C22+C23", NUM1),
        (25, "Less: net debt", "=-WACC!C18", NUM1),
        (26, "Equity value", "=C24+C25", NUM1),
        (27, "Diluted shares (millions)", "=WACC!C14", NUM1),
        (28, "Implied value per share", "=C26/C27", PRICE),
        (29, "Current share price", "=WACC!C13", PRICE),
        (30, "Upside/(downside) to implied value", "=C28/C29-1", PCT),
        (31, "Implied EV / LTM EBITDA", "=C24/IS!E24", MULT),
    ]
    for row, lab, f, fmt in summary:
        put(ws, f"A{row}", lab, bold=row in (24, 28))
        fml(ws, f"C{row}", f, fmt, bold=row in (24, 28))

    def grid_header(title_row: int, title: str, header_cells: list[str], row_labels: list[str]):
        c = ws.cell(row=title_row, column=1, value=title)
        c.font = Font(bold=True, color="1F4E79", size=10)
        for col in range(1, 8):
            ws.cell(row=title_row, column=col).fill = FILL_SECTION
        ws.cell(row=title_row + 1, column=2, value="Rows ↓ / Columns →").font = HDR_FONT
        for letter, val in zip("CDEFG", header_cells):
            ws.cell(row=title_row + 1, column="ABCDEFG".index(letter) + 1, value=val).fill = FILL_HDR
            fml(ws, f"{letter}{title_row + 1}", val, PCT2 if "growth" in title.lower() or "%" in title else MULT, bold=True)
        for i, letter in enumerate("BCDEF"):
            pass
        for i, (r, val, fmt) in enumerate(row_labels):
            fml(ws, f"B{title_row + 2 + i}", val, fmt, bold=True)

    # Grid 1: WACC (rows) × terminal growth (columns)
    g1 = 33
    ws.cell(row=g1, column=1, value="Sensitivity 1 — implied value per share: WACC (rows) × terminal growth g (columns); exit multiple held at base").font = Font(bold=True, color="1F4E79", size=10)
    for col in range(1, 8):
        ws.cell(row=g1, column=col).fill = FILL_SECTION
    ws.cell(row=g1 + 1, column=2, value="WACC ↓ / g →").font = HDR_FONT
    g1_headers = ["=Assumptions!$C$24-0.005", "=Assumptions!$C$24-0.0025", "=Assumptions!$C$24", "=Assumptions!$C$24+0.0025", "=Assumptions!$C$24+0.005"]
    for i, f in enumerate(g1_headers):
        col = "CDEFG"[i]
        fml(ws, f"{col}{g1+1}", f, PCT2, bold=True, fill=FILL_HDR)
    g1_rows = ["=WACC!$C$22-0.01", "=WACC!$C$22-0.005", "=WACC!$C$22", "=WACC!$C$22+0.005", "=WACC!$C$22+0.01"]
    for i, f in enumerate(g1_rows):
        r = g1 + 2 + i
        fml(ws, f"B{r}", f, PCT2, bold=True, fill=FILL_HDR)
        for j, col in enumerate("CDEFG"):
            w, g = f"$B{r}", f"{col}${g1+1}"
            formula = f"=(({_pv_fcf_expr(w)}) + Assumptions!$C$26*({_gordon_expr(w, g)}) + Assumptions!$C$27*({_exit_expr(w, 'Assumptions!$C$25')}) - WACC!$C$18)/WACC!$C$14"
            fml(ws, f"{col}{r}", formula, PRICE, fill=FILL_INPUT if (i == 2 and j == 2) else None, bold=(i == 2 and j == 2))

    # Grid 2: WACC (rows) × exit multiple (columns)
    g2 = 42
    ws.cell(row=g2, column=1, value="Sensitivity 2 — implied value per share: WACC (rows) × exit multiple (columns); terminal growth held at base").font = Font(bold=True, color="1F4E79", size=10)
    for col in range(1, 8):
        ws.cell(row=g2, column=col).fill = FILL_SECTION
    ws.cell(row=g2 + 1, column=2, value="WACC ↓ / EV/EBITDA →").font = HDR_FONT
    g2_headers = ["=Assumptions!$C$25*0.8", "=Assumptions!$C$25*0.9", "=Assumptions!$C$25", "=Assumptions!$C$25*1.1", "=Assumptions!$C$25*1.2"]
    for i, f in enumerate(g2_headers):
        col = "CDEFG"[i]
        fml(ws, f"{col}{g2+1}", f, MULT, bold=True, fill=FILL_HDR)
    for i, f in enumerate(g1_rows):
        r = g2 + 2 + i
        fml(ws, f"B{r}", f, PCT2, bold=True, fill=FILL_HDR)
        for j, col in enumerate("CDEFG"):
            w, m = f"$B{r}", f"{col}${g2+1}"
            formula = f"=(({_pv_fcf_expr(w)}) + Assumptions!$C$26*({_gordon_expr(w, 'Assumptions!$C$24')}) + Assumptions!$C$27*({_exit_expr(w, m)}) - WACC!$C$18)/WACC!$C$14"
            fml(ws, f"{col}{r}", formula, PRICE, fill=FILL_INPUT if (i == 2 and j == 2) else None, bold=(i == 2 and j == 2))

    # Grid 3: terminal growth (rows) × exit multiple (columns), WACC at base
    g3 = 51
    ws.cell(row=g3, column=1, value="Sensitivity 3 — implied value per share: terminal growth g (rows) × exit multiple (columns); WACC held at base").font = Font(bold=True, color="1F4E79", size=10)
    for col in range(1, 8):
        ws.cell(row=g3, column=col).fill = FILL_SECTION
    ws.cell(row=g3 + 1, column=2, value="g ↓ / EV/EBITDA →").font = HDR_FONT
    for i, f in enumerate(g2_headers):
        col = "CDEFG"[i]
        fml(ws, f"{col}{g3+1}", f, MULT, bold=True, fill=FILL_HDR)
    g3_rows = ["=Assumptions!$C$24-0.01", "=Assumptions!$C$24-0.005", "=Assumptions!$C$24", "=Assumptions!$C$24+0.005", "=Assumptions!$C$24+0.01"]
    for i, f in enumerate(g3_rows):
        r = g3 + 2 + i
        fml(ws, f"B{r}", f, PCT2, bold=True, fill=FILL_HDR)
        for j, col in enumerate("CDEFG"):
            g, m, w = f"$B{r}", f"{col}${g3+1}", "WACC!$C$22"
            formula = f"=($C$22 + Assumptions!$C$26*({_gordon_expr(w, g)}) + Assumptions!$C$27*({_exit_expr(w, m)}) - WACC!$C$18)/WACC!$C$14"
            fml(ws, f"{col}{r}", formula, PRICE, fill=FILL_INPUT if (i == 2 and j == 2) else None, bold=(i == 2 and j == 2))

    put(ws, "A59", "Base case sits in the centre cell of each grid (E37, E46, E55) and must equal DCF!C28; the Checks tab tests this. "
                   "Axis values are formulas around the base WACC, terminal growth and exit multiple, so changing an input moves the whole grid.", color=GREY)
    widths(ws, {1: 54, 2: 16, 3: 12, 4: 12, 5: 12, 6: 12, 7: 12})
    for i in range(len(PERIOD_COLS)):
        ws.column_dimensions[get_column_letter(3 + i)].width = 12.5
    return ws


# ==== BUILDERS4 ====
COMPS_HEADERS = ["Company", "Ticker", "Exchange", "Price", "Shares (m)", "Market cap", "Net debt", "EV",
                 "Revenue", "EBITDA", "EPS", "BVPS", "DPS", "P/E", "EV/Revenue", "EV/EBITDA", "P/B", "Dividend yield"]
COMPS_FMT = {"D": PRICE, "E": NUM1, "F": NUM1, "G": NUM1, "H": NUM1, "I": NUM1, "J": NUM1, "K": NUM2, "L": NUM2, "M": NUM2,
             "N": MULT, "O": MULT, "P": MULT, "Q": MULT, "R": PCT}
PEER_INPUT_COLS = ["D", "E", "G", "I", "J", "K", "L", "M"]
PEER_INPUT_KEYS = {"D": "price", "E": "shares", "G": "netDebt", "I": "revenue", "J": "ebitda", "K": "eps", "L": "bvps", "M": "dps"}


def build_comps(wb, a: dict):
    ws = wb["Comps"]
    co, peers = a["company"], a.get("peers", [])
    if not peers:
        raise ValueError("peers[] is empty: the Comps tab needs at least one peer (full runs need 3+ for quartile statistics)")
    if len(peers) > 10:
        raise ValueError("peers[] has more than 10 entries; keep the 5-10 closest comparables")
    style_title(ws, "Comparable companies — trading multiples", f"{co['name']} | {co['currency']} {co['units']} for target and peers; multiples ×; blue = peer inputs", 18)
    for i, h in enumerate(COMPS_HEADERS):
        c = ws.cell(row=4, column=1 + i, value=h)
        c.font = HDR_FONT
        c.fill = FILL_HDR
        c.alignment = Alignment(horizontal="center", wrap_text=True, vertical="center")
    # Target row (row 6) — every cell a formula linking to the model
    tr = 6
    put(ws, f"A{tr}", f"{co['name']} (target)", bold=True)
    put(ws, f"B{tr}", co["ticker"], bold=True)
    put(ws, f"C{tr}", co["exchange"])
    target_formulas = {
        "D": "=WACC!C13", "E": "=WACC!C14", "F": "=D6*E6", "G": "=WACC!C18", "H": "=F6+G6",
        "I": "=IS!E6", "J": "=IS!E24", "K": "=IS!E22", "L": "=BS!E24/IS!E21", "M": "=-CF!E13/IS!E21",
        "N": "=D6/K6", "O": "=H6/I6", "P": "=H6/J6", "Q": "=D6/L6", "R": "=M6/D6",
    }
    for col, f in target_formulas.items():
        fml(ws, f"{col}{tr}", f, COMPS_FMT[col], bold=True, fill=FILL_SECTION)
    # Peer rows 7..16
    for i, peer in enumerate(peers):
        r = 7 + i
        put(ws, f"A{r}", peer["name"])
        put(ws, f"B{r}", peer["ticker"])
        put(ws, f"C{r}", peer["exchange"])
        src = peer.get("source", "")
        for col in PEER_INPUT_COLS:
            key = PEER_INPUT_KEYS[col]
            com = f"Peer {peer['ticker']} {key} from analysis.json peers[{i}] (source: {src}); market data timestamp = run.date."
            inp(ws, f"{col}{r}", peer[key], COMPS_FMT[col], com)
        fml(ws, f"F{r}", f"=D{r}*E{r}", COMPS_FMT["F"])
        fml(ws, f"H{r}", f"=F{r}+G{r}", COMPS_FMT["H"])
        for col, formula in (("N", f"=D{r}/K{r}"), ("O", f"=H{r}/I{r}"), ("P", f"=H{r}/J{r}"), ("Q", f"=D{r}/L{r}"), ("R", f"=M{r}/D{r}")):
            fml(ws, f"{col}{r}", formula, COMPS_FMT[col])
    last_peer_row = 6 + len(peers)
    # Stats block rows 18..22 across columns N:R over peer rows 7..16 (blanks ignored)
    stats = [
        (18, "Peer maximum", "=MAX({col}$7:{col}$16)"),
        (19, "Peer 75th percentile", "=QUARTILE({col}$7:{col}$16,3)"),
        (20, "Peer median", "=MEDIAN({col}$7:{col}$16)"),
        (21, "Peer 25th percentile", "=QUARTILE({col}$7:{col}$16,1)"),
        (22, "Peer minimum", "=MIN({col}$7:{col}$16)"),
    ]
    for r, lab, tmpl in stats:
        put(ws, f"A{r}", lab, bold=(r == 20))
        for col in "NOPQR":
            fml(ws, f"{col}{r}", tmpl.replace("{col}", col), COMPS_FMT[col], bold=(r == 20))
    put(ws, "A17", "Peer statistics — columns N:R, peers only (target excluded)", bold=True).fill = FILL_SECTION
    # Implied valuation block
    section(ws, 24, "Implied value from peer median multiples (applied to FY1 forecast or latest actual)", 18)
    for i, h in enumerate(["Method", "Peer statistic", "Multiple", "Target metric", "Implied EV", "Implied value per share"]):
        c = ws.cell(row=25, column=1 + i, value=h)
        c.font = HDR_FONT
        c.fill = FILL_HDR
    put(ws, "A26", "EV/EBITDA (FY1 forecast)")
    put(ws, "B26", "Peer median")
    fml(ws, "C26", "=P20", MULT)
    fml(ws, "D26", "=IS!F24", NUM1)
    fml(ws, "E26", "=C26*D26", NUM1)
    fml(ws, "F26", "=(E26-WACC!$C$18)/WACC!$C$14", PRICE)
    put(ws, "A27", "P/E (FY1 forecast EPS)")
    put(ws, "B27", "Peer median")
    fml(ws, "C27", "=N20", MULT)
    fml(ws, "D27", "=IS!F22", NUM2)
    put(ws, "E27", "n/a")
    fml(ws, "F27", "=C27*D27", PRICE)
    put(ws, "A28", "EV/Revenue (FY1 forecast)")
    put(ws, "B28", "Peer median")
    fml(ws, "C28", "=O20", MULT)
    fml(ws, "D28", "=IS!F6", NUM1)
    fml(ws, "E28", "=C28*D28", NUM1)
    fml(ws, "F28", "=(E28-WACC!$C$18)/WACC!$C$14", PRICE)
    put(ws, "A29", "P/B (latest book value per share)")
    put(ws, "B29", "Peer median")
    fml(ws, "C29", "=Q20", MULT)
    fml(ws, "D29", "=BS!E24/IS!E21", NUM2)
    put(ws, "E29", "n/a")
    fml(ws, "F29", "=C29*D29", PRICE)
    put(ws, "A30", "Comps implied value per share (simple average of the four methods)", bold=True)
    fml(ws, "F30", "=AVERAGE(F26:F29)", PRICE, bold=True, fill=FILL_CHECK)
    put(ws, "A31", "Current share price")
    fml(ws, "F31", "=WACC!C13", PRICE)
    put(ws, "A32", "Upside/(downside) to comps implied value")
    fml(ws, "F32", "=F30/F31-1", PCT)
    put(ws, "A34", "Peer median dividend yield (reference only, not used in valuation)")
    fml(ws, "C34", "=R20", PCT)
    put(ws, "A35", f"Peer sample: {len(peers)} companies (rows 7–{last_peer_row}). Statistics ignore blank rows, so up to 10 peers fit in rows 7–16.")
    widths(ws, {1: 46, 2: 14, 3: 10, 4: 12, 5: 11, 6: 13, 7: 12, 8: 13, 9: 13, 10: 13, 11: 11, 12: 11, 13: 11, 14: 10, 15: 12, 16: 12, 17: 10, 18: 12})
    return ws


SCENARIO_BLOCKS = [("Bear", "B", 15), ("Base", "C", 32), ("Bull", "D", 49)]
SCENARIO_BLOCK_ROWS = 17


def build_scenarios(wb, a: dict):
    ws = wb["Scenarios"]
    co = a["company"]
    hist, drv_ws = a["history"], None
    style_title(ws, "Scenarios — Bear / Base / Bull and probability-weighted target", f"{co['name']} | {co['currency']} {co['units']} | scenario deltas are blue inputs; projections are formulas", 12)
    section(ws, 4, "Scenario parameters — deltas added to Base-case drivers on the Assumptions tab", 12)
    put(ws, "A5", "Scenario →", bold=True)
    for col, name in zip("BCD", ("Bear", "Base", "Bull")):
        c = ws[f"{col}5"]
        c.value = name
        c.font = HDR_FONT
        c.fill = FILL_HDR
        c.alignment = Alignment(horizontal="center")
    put(ws, "A6", "Revenue growth delta (pp)")
    put(ws, "A7", "Gross margin delta (pp)")
    put(ws, "A8", "SG&A % of revenue delta (pp; positive = higher cost)")
    put(ws, "A9", "Terminal growth delta (pp)")
    put(ws, "A10", "Exit multiple delta (x)")
    put(ws, "A11", "Scenario probability")
    params = a["valuation"].get("scenarioDeltas") or {
        "Bear": {"revenueGrowth": -0.02, "grossMargin": -0.015, "sgaPctRev": 0.015, "terminalGrowth": -0.005, "exitMultiple": -1.5, "probability": 0.25},
        "Base": {"revenueGrowth": 0.0, "grossMargin": 0.0, "sgaPctRev": 0.0, "terminalGrowth": 0.0, "exitMultiple": 0.0, "probability": 0.5},
        "Bull": {"revenueGrowth": 0.02, "grossMargin": 0.015, "sgaPctRev": -0.01, "terminalGrowth": 0.005, "exitMultiple": 1.5, "probability": 0.25},
    }
    key_rows = [("revenueGrowth", 6, "pct"), ("grossMargin", 7, "pct"), ("sgaPctRev", 8, "pct"),
                ("terminalGrowth", 9, "pct"), ("exitMultiple", 10, "mult"), ("probability", 11, "pct")]
    for key, row, kind in key_rows:
        for col, name in zip("BCD", ("Bear", "Base", "Bull")):
            val = params[name][key]
            fmt = MULT if kind == "mult" else PCT
            inp(ws, f"{col}{row}", val, fmt,
                f"Scenario delta from analysis.json valuation.scenarioDeltas.{name}.{key} (added to Base drivers). Blue input.")
    put(ws, "A12", "Check: probabilities sum to 100%")
    check(ws, "B12", "=ABS(SUM(B11:D11)-1)<0.000001")

    for name, pcol, r0 in SCENARIO_BLOCKS:
        section(ws, r0, f"{name} case — projected free cash flow (delta column {pcol})", 12)
        hdrs = ["Year", "Revenue", "COGS", "EBIT", "NOPAT", "D&A", "Capex", "NWC", "Change in NWC",
                "FCF", "Discount factor", "PV of FCF"]
        for i, h in enumerate(hdrs):
            c = ws.cell(row=r0 + 1, column=1 + i, value=h)
            c.font = HDR_FONT
            c.fill = FILL_HDR
        first = r0 + 2
        for t in range(5):
            r = first + t
            acol = FCST[t]
            prev = r - 1
            put(ws, f"A{r}", hist["forecastYears"][t])
            if t == 0:
                fml(ws, f"B{r}", f"=Revenue!$E$11*(1+Assumptions!{acol}$7+{pcol}$6)", NUM1)
            else:
                fml(ws, f"B{r}", f"=B{prev}*(1+Assumptions!{acol}$7+{pcol}$6)", NUM1)
            fml(ws, f"C{r}", f"=B{r}*(1-(Assumptions!{acol}$8+{pcol}$7))", NUM1)
            fml(ws, f"D{r}", f"=B{r}-C{r}-B{r}*((Assumptions!{acol}$9+{pcol}$8)+Assumptions!{acol}$10+Assumptions!{acol}$11)", NUM1)
            fml(ws, f"E{r}", f"=D{r}*(1-Assumptions!{acol}$14)", NUM1)
            fml(ws, f"F{r}", f"=B{r}*Assumptions!{acol}$12", NUM1)
            fml(ws, f"G{r}", f"=-B{r}*Assumptions!{acol}$13", NUM1)
            fml(ws, f"H{r}", f"=B{r}/365*Assumptions!{acol}$15+C{r}/365*(Assumptions!{acol}$16-Assumptions!{acol}$17)", NUM1)
            if t == 0:
                fml(ws, f"I{r}", f"=-(H{r}-(BS!$E$7+BS!$E$8-BS!$E$15))", NUM1)
            else:
                fml(ws, f"I{r}", f"=-(H{r}-H{prev})", NUM1)
            fml(ws, f"J{r}", f"=E{r}+F{r}+G{r}+I{r}", NUM1, bold=True)
            fml(ws, f"K{r}", f"=DCF!{acol}$13", "0.0000")
            fml(ws, f"L{r}", f"=J{r}*K{r}", NUM1)
        last = first + 4
        summary = [
            ("PV of forecast FCF", f"=SUM(L{first}:L{last})", NUM1, False),
            ("Terminal value — Gordon growth", f"=J{last}*(1+Assumptions!$C$24+{pcol}$9)/(WACC!$C$22-(Assumptions!$C$24+{pcol}$9))", NUM1, False),
            ("PV of terminal value — Gordon growth", f"=B{first+6}*DCF!$J$13", NUM1, False),
            ("Terminal value — exit multiple", f"=(D{last}+F{last})*(Assumptions!$C$25+{pcol}$10)", NUM1, False),
            ("PV of terminal value — exit multiple", f"=B{first+8}*DCF!$J$13", NUM1, False),
            ("PV of terminal value — weighted blend", f"=Assumptions!$C$26*B{first+7}+Assumptions!$C$27*B{first+9}", NUM1, False),
            ("Enterprise value", f"=B{first+5}+B{first+10}", NUM1, False),
            ("Equity value", f"=B{first+11}-WACC!$C$18", NUM1, False),
            ("Implied value per share", f"=B{first+12}/WACC!$C$14", PRICE, True),
        ]
        assert first + 13 == r0 + 15
        for k, (lab, f, fmt, is_bold) in enumerate(summary):
            rr = first + 5 + k
            put(ws, f"A{rr}", f"{name}: {lab}", bold=is_bold)
            fml(ws, f"B{rr}", f, fmt, bold=is_bold)

    # Block layout check: Bear rows 15..30, Base 32..47, Bull 49..64, summary 66+
    section(ws, 66, "Probability-weighted valuation", 12)
    for i, h in enumerate(["Scenario", "Probability", "Value per share", "Weighted value"]):
        c = ws.cell(row=67, column=1 + i, value=h)
        c.font = HDR_FONT
        c.fill = FILL_HDR
    rows = [("Bear", "B11", "B30"), ("Base", "C11", "B47"), ("Bull", "D11", "B64")]
    for i, (name, prob_ref, val_ref) in enumerate(rows):
        r = 68 + i
        put(ws, f"A{r}", name)
        fml(ws, f"B{r}", f"={prob_ref}", PCT)
        fml(ws, f"C{r}", f"={val_ref}", PRICE)
        fml(ws, f"D{r}", f"=B{r}*C{r}", PRICE)
    put(ws, "A71", "Total", bold=True)
    fml(ws, "B71", "=SUM(B68:B70)", PCT, bold=True)
    fml(ws, "D71", "=SUM(D68:D70)", PRICE, bold=True)
    put(ws, "A72", "Probability-weighted price target per share", bold=True)
    fml(ws, "B72", "=D71", PRICE, bold=True, fill=FILL_CHECK)
    put(ws, "A73", "Current share price")
    fml(ws, "B73", "=WACC!C13", PRICE)
    put(ws, "A74", "Upside/(downside) to price target", bold=True)
    fml(ws, "B74", "=B72/B73-1", PCT, bold=True)
    put(ws, "A75", "Rating (research convention, not advice)", bold=True)
    fml(ws, "B75", '=IF(B74>=Assumptions!$C$31,"BUY",IF(B74<=Assumptions!$C$32,"SELL","HOLD"))', None, bold=True, fill=FILL_CHECK)
    put(ws, "A76", "Check: Base case per share ties to DCF implied value")
    check(ws, "B76", "=ABS(C69-DCF!C28)<0.01")
    put(ws, "A77", "Check: scenario ordering Bull > Base > Bear")
    check(ws, "B77", "=AND(C70>C69,C69>C68)")
    put(ws, "A78", "Check: probabilities sum to 100% (same as B12)")
    check(ws, "B78", "=B12")
    put(ws, "A80", "Method: each scenario re-runs a five-year unlevered FCF projection with deltas added to the Base-case drivers, discounts at the same WACC, "
                   "and blends Gordon growth and exit-multiple terminal values using the Assumptions weights. The target is the probability-weighted average of the three per-share values.", color=GREY)
    widths(ws, {1: 52, 2: 14, 3: 14, 4: 14, 5: 13, 6: 12, 7: 12, 8: 12, 9: 14, 10: 12, 11: 12, 12: 12})
    return ws


# ==== BUILDERS5 ====
def build_checks(wb, a: dict, n_segments: int):
    ws = wb["Checks"]
    co = a["company"]
    style_title(ws, "Checks — model integrity and tie-outs", f"{co['name']} | every check must be TRUE; master status in B5; severity handling is in validate_model.py", 6)
    for i, h in enumerate(["Check", "Result", "What it proves"]):
        c = ws.cell(row=4, column=1 + i, value=h)
        c.font = HDR_FONT
        c.fill = FILL_HDR
    put(ws, "A5", "Master status: all checks TRUE", bold=True)
    check(ws, "B5", "=AND(B6:B31)")
    widths(ws, {1: 80, 2: 14, 3: 80})
    def all_cols(tmpl: str, cols: list[str] = PERIOD_COLS) -> str:
        return and_all([tmpl.replace("{c}", c) for c in cols])
    checks = [
        (6, "Balance sheet balances (Assets = Liabilities + Equity), all 8 periods",
         all_cols("ABS(BS!{c}26)<0.01"), "Three-statement integration"),
        (7, "Cash tie-out: CF ending cash = BS cash, all 8 periods",
         all_cols("ABS(CF!{c}19-BS!{c}6)<0.01"), "Cash flow rolls into the balance sheet"),
        (8, "Net income links IS to CF, all 8 periods",
         all_cols("ABS(CF!{c}6-IS!{c}19)<0.0001"), "CF starts from the same net income"),
        (9, "Retained earnings roll-forward, forecast years (prior RE + NI − dividends)",
         and_all([f"ABS(BS!{c}22-(BS!{_prev(c)}22+IS!{c}19+CF!{c}13))<0.01" for c in FCST]), "Equity roll-forward"),
        (10, "CF: CFO + CFI + CFF = net change in cash, and ending = beginning + change, all periods",
         and_all([tmpl.replace("{c}", c) for tmpl in ("ABS(CF!{c}17-(CF!{c}9+CF!{c}12+CF!{c}16))<0.01", "ABS(CF!{c}19-(CF!{c}18+CF!{c}17))<0.01") for c in PERIOD_COLS]), "Cash flow sums"),
        (11, "D&A ties to D&A % of revenue, forecast years",
         all_cols("ABS(CF!{c}7-Revenue!{c}11*Assumptions!{c}12)<0.01", FCST), "D&A driver on Assumptions flows to CF"),
        (12, "Capex ties to capex % of revenue (signed negative), forecast years",
         all_cols("ABS(CF!{c}10+Revenue!{c}11*Assumptions!{c}13)<0.01", FCST), "Capex driver on Assumptions flows to CF"),
        (13, "Tax expense = pre-tax income × tax rate, forecast years",
         all_cols("ABS(IS!{c}18-IS!{c}17*Assumptions!{c}14)<0.01", FCST), "Tax logic uses the same driver"),
        (14, "WACC capital weights sum to 100%", "=ABS(WACC!C20+WACC!C21-1)<0.000001", "WACC construction"),
        (15, "Terminal value weights sum to 100%", "=ABS(Assumptions!C26+Assumptions!C27-1)<0.000001", "Blended terminal value"),
        (16, "WACC exceeds terminal growth rate", "=WACC!C22>Assumptions!C24", "Gordon growth denominator is positive"),
        (17, "Scenario probabilities sum to 100%", "=ABS(SUM(Scenarios!B11:D11)-1)<0.000001", "Probability weighting"),
        (18, "Scenario ordering: Bull > Base > Bear value per share", "=AND(Scenarios!C70>Scenarios!C69,Scenarios!C69>Scenarios!C68)", "Scenarios are economically ordered"),
        (19, "Scenario Base value per share equals DCF implied value per share", "=ABS(Scenarios!C69-DCF!C28)<0.01", "Scenario engine ties to DCF tab"),
        (20, "Sensitivity grid 1 centre cell equals DCF base value (WACC × g)", "=ABS(DCF!E37-DCF!C28)<0.01", "Grid centre = base case"),
        (21, "Sensitivity grid 2 centre cell equals DCF base value (WACC × exit multiple)", "=ABS(DCF!E46-DCF!C28)<0.01", "Grid centre = base case"),
        (22, "Sensitivity grid 3 centre cell equals DCF base value (g × exit multiple)", "=ABS(DCF!E55-DCF!C28)<0.01", "Grid centre = base case"),
        (23, "Share counts are positive in forecast years and WACC", "=AND(IS!F21>0,IS!J21>0,WACC!C14>0)", "Per-share denominators"),
        (24, "Key outputs are numeric (DCF per share, target, comps value, WACC)", "=AND(ISNUMBER(DCF!C28),ISNUMBER(Scenarios!B72),ISNUMBER(Comps!F30),ISNUMBER(WACC!C22))", "No formula errors in key outputs"),
        (25, "Segment mix sums to 100% in final forecast year", f"=ABS(SUM(Revenue!J20:J{19 + n_segments})-1)<0.001", "Revenue build is complete"),
        (26, "Scenario Base free cash flow equals DCF unlevered FCF, all forecast years",
         and_all([f"ABS(Scenarios!J{34 + t}-DCF!{c}11)<0.01" for t, c in enumerate(FCST)]), "Scenario projection matches the DCF build"),
    ]
    for row, lab, f, why in checks:
        put(ws, f"A{row}", lab)
        check(ws, f"B{row}", f)
        put(ws, f"C{row}", why, color=GREY)
    return ws


def _style_chart(chart, title: str, y_title: str, width: float = 17.0, height: float = 8.0):
    chart.title = title
    chart.y_axis.title = y_title
    chart.x_axis.title = None
    chart.width = width
    chart.height = height
    chart.style = 10
    chart.legend.position = "b" if chart.legend is not None else None
    try:
        chart.y_axis.numFmt = "#,##0"
        chart.y_axis.majorGridlines = None
    except Exception:
        pass
    return chart


def build_charts(wb, a: dict):
    from openpyxl.chart.series import SeriesLabel
    ws = wb["Charts"]
    co = a["company"]
    style_title(ws, "Charts — native Excel charts linked to model ranges", f"{co['name']} | every chart reads workbook cells, so it updates when inputs change", 18)
    put(ws, "A2", "PNG chart pack for the PDF reports is produced separately by scripts/build_charts.py.", color=GREY)
    cats_rev = Reference(wb["Revenue"], min_col=3, max_col=10, min_row=4, max_row=4)
    cats_fy = Reference(wb["DCF"], min_col=6, max_col=10, min_row=4, max_row=4)

    # 1 Revenue trend
    ch1 = BarChart()
    ch1.type = "col"
    ch1.add_data(Reference(wb["Revenue"], min_col=3, max_col=10, min_row=11, max_row=11), from_rows=True, titles_from_data=False)
    ch1.set_categories(cats_rev)
    ch1.series[0].tx = SeriesLabel(v="Total revenue")
    _style_chart(ch1, "Revenue trend", f"{co['currency']} {co['units']}")
    ws.add_chart(ch1, "A3")

    # 2 Margin trend
    ch2 = LineChart()
    ch2.add_data(Reference(wb["IS"], min_col=3, max_col=10, min_row=20, max_row=20), from_rows=True, titles_from_data=False)
    ch2.add_data(Reference(wb["IS"], min_col=3, max_col=10, min_row=25, max_row=25), from_rows=True, titles_from_data=False)
    ch2.set_categories(cats_rev)
    ch2.series[0].tx = SeriesLabel(v="Net income margin")
    ch2.series[1].tx = SeriesLabel(v="EBITDA margin")
    _style_chart(ch2, "Margin trend", "% of revenue")
    ch2.y_axis.numFmt = "0%"
    ws.add_chart(ch2, "A22")

    # 3 Unlevered FCF
    ch3 = BarChart()
    ch3.type = "col"
    ch3.add_data(Reference(wb["DCF"], min_col=6, max_col=10, min_row=11, max_row=11), from_rows=True, titles_from_data=False)
    ch3.set_categories(cats_fy)
    ch3.series[0].tx = SeriesLabel(v="Unlevered FCF")
    _style_chart(ch3, "Unlevered free cash flow (forecast)", f"{co['currency']} {co['units']}")
    ws.add_chart(ch3, "A41")

    # 4 Scenario values
    ch4 = BarChart()
    ch4.type = "col"
    ch4.add_data(Reference(wb["Scenarios"], min_col=3, max_col=3, min_row=68, max_row=70), from_rows=False, titles_from_data=False)
    ch4.set_categories(Reference(wb["Scenarios"], min_col=1, max_col=1, min_row=68, max_row=70))
    ch4.series[0].tx = SeriesLabel(v="Value per share")
    _style_chart(ch4, "Scenario value per share (Bear / Base / Bull)", f"{co['currency']} per share")
    ws.add_chart(ch4, "A60")

    # 5 Comps EV/EBITDA
    last_peer = 6 + len(a.get("peers", []))
    ch5 = BarChart()
    ch5.type = "col"
    ch5.add_data(Reference(wb["Comps"], min_col=16, max_col=16, min_row=6, max_row=last_peer), from_rows=False, titles_from_data=False)
    ch5.set_categories(Reference(wb["Comps"], min_col=1, max_col=1, min_row=6, max_row=last_peer))
    ch5.series[0].tx = SeriesLabel(v="EV/EBITDA (x)")
    _style_chart(ch5, "EV/EBITDA: target vs peers", "x")
    ws.add_chart(ch5, "A79")

    # 6 Comps P/E
    ch6 = BarChart()
    ch6.type = "col"
    ch6.add_data(Reference(wb["Comps"], min_col=14, max_col=14, min_row=6, max_row=last_peer), from_rows=False, titles_from_data=False)
    ch6.set_categories(Reference(wb["Comps"], min_col=1, max_col=1, min_row=6, max_row=last_peer))
    ch6.series[0].tx = SeriesLabel(v="P/E (x)")
    _style_chart(ch6, "P/E: target vs peers", "x")
    ws.add_chart(ch6, "A98")
    widths(ws, {1: 16})
    return ws


def build(analysis: dict, out_dir: Path, date_override: str | None = None) -> Path:
    co = analysis["company"]
    h = analysis["history"]
    if len(h.get("periods", [])) != 3 or len(h.get("forecastYears", [])) != 5:
        raise ValueError("history.periods must have 3 entries and history.forecastYears must have 5")
    global YEARS
    YEARS = list(h["periods"]) + list(h["forecastYears"])
    names = h["segments"]["names"]
    if not (2 <= len(names) <= 3):
        raise ValueError("history.segments.names must contain 2 or 3 segments for the fixed Revenue layout")
    if len(h["segments"]["values"]) != len(names):
        raise ValueError("history.segments.values keys must match history.segments.names")
    wb = Workbook()
    wb.active.title = "Cover"
    for name in SHEET_NAMES[1:]:
        wb.create_sheet(name)
    build_cover(wb, analysis)
    build_assumptions(wb, analysis)
    build_revenue(wb, analysis)
    build_is(wb, analysis)
    build_cf(wb, analysis)
    build_bs(wb, analysis)
    build_wacc(wb, analysis)
    build_dcf(wb, analysis)
    build_comps(wb, analysis)
    build_scenarios(wb, analysis)
    build_checks(wb, analysis, len(names))
    build_charts(wb, analysis)
    # tab colours
    colours = {"Cover": "1F4E79", "Assumptions": "2E75B6", "Revenue": "2E75B6", "IS": "2E75B6", "BS": "2E75B6",
               "CF": "2E75B6", "WACC": "548235", "DCF": "548235", "Comps": "548235", "Scenarios": "BF8F00",
               "Checks": "C00000", "Charts": "7030A0"}
    for name, col in colours.items():
        wb[name].sheet_properties.tabColor = col
    wb.calculation.fullCalcOnLoad = True
    date_str = date_override or analysis["run"]["date"]
    stamp = date_str.replace("-", "")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"Lorn_{co['ticker']}_Model_{stamp}.xlsx"
    wb.save(path)
    return path


def _write_snapshot_bundle(analysis_path: Path, out_dir: Path) -> int:
    """Optional --snapshot hook: write snapshot.json and run.manifest.json for the run folder."""
    run_dir = out_dir.resolve()
    if analysis_path.resolve().parent != run_dir or analysis_path.name != "analysis.json":
        print("build_model: --snapshot needs --out to be the folder that holds analysis.json and sources/",
              file=sys.stderr)
        return 3
    scripts = Path(__file__).resolve().parents[1] / "subskills" / "lorn-data-versioning" / "scripts"
    if not (scripts / "snapshot_inputs.py").is_file() or not (scripts / "run_manifest.py").is_file():
        print("build_model: --snapshot needs subskills/lorn-data-versioning/scripts next to scripts/",
              file=sys.stderr)
        return 2
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import run_manifest
    import snapshot_inputs
    try:
        snapshot = snapshot_inputs.snapshot_run(run_dir)
        snapshot_inputs.write_snapshot(snapshot, run_dir / "snapshot.json")
        run_manifest.write_manifest(run_dir, run_dir / "snapshot.json", refresh=True)
    except (snapshot_inputs.SnapshotError, run_manifest.ManifestError) as exc:
        print(f"build_model: --snapshot failed: {exc}", file=sys.stderr)
        return 3
    except OSError as exc:
        print(f"build_model: --snapshot failed: {exc}", file=sys.stderr)
        return 2
    print(f"snapshot_id: {snapshot['snapshot_id']}")
    print("manifest: run.manifest.json")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the Lorn Equity Research Excel model from analysis.json")
    ap.add_argument("analysis", help="path to analysis.json")
    ap.add_argument("--out", default=".", help="output directory")
    ap.add_argument("--date", default=None, help="override run.date for the file name")
    ap.add_argument("--snapshot", action="store_true",
                    help="after a successful build, write snapshot.json and run.manifest.json in the --out run "
                         "folder (default off; requires analysis.json and sources/ in --out)")
    args = ap.parse_args(argv)
    analysis = json.loads(Path(args.analysis).read_text(encoding="utf-8"))
    path = build(analysis, Path(args.out), args.date)
    print(path)
    if args.snapshot:
        return _write_snapshot_bundle(Path(args.analysis), Path(args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
