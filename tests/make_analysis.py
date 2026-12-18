#!/usr/bin/env python3
"""Create the synthetic worked-example analysis.json for Acme Instruments Inc.

All figures are invented for testing the skill. No real company data is used.
The script mirrors the workbook formulas in plain Python so the declared
valuation block in analysis.json matches what the Excel model will recalculate.
If you change drivers here, rebuild examples/acme/ and rerun the validator.
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples" / "acme" / "Lorn_ACME_20261218"

RUN_DATE = "2026-12-18"
TICKER = "ACME"

SOURCES = [
    {"id": "S1", "kind": "annual_report", "title": "Acme Instruments Inc. 2024 Annual Report on Form 10-K (synthetic example)",
     "originalLanguage": "en", "fiscalYear": 2024, "date": "2025-02-14", "pagesUsed": "52-96",
     "locator": "sources/S1_acme-2024-10k-extract.md", "retrievedAt": RUN_DATE},
    {"id": "S2", "kind": "market_data", "title": "Acme Instruments market data, peer prices and estimates (synthetic example)",
     "originalLanguage": "en", "fiscalYear": 2026, "date": RUN_DATE, "pagesUsed": "1-5",
     "locator": "sources/S2_market-data.json", "retrievedAt": RUN_DATE},
    {"id": "S3", "kind": "esg_report", "title": "Acme Instruments 2024 Sustainability Report (synthetic example)",
     "originalLanguage": "en", "fiscalYear": 2024, "date": "2025-05-02", "pagesUsed": "8-24",
     "locator": "sources/S3_acme-2024-esg-extract.md", "retrievedAt": RUN_DATE},
]

HIST = {
    "periods": ["FY2022A", "FY2023A", "FY2024A"],
    "forecastYears": ["FY2025E", "FY2026E", "FY2027E", "FY2028E", "FY2029E"],
    "currency": "USD", "units": "millions",
    "defaultCitation": {"source": "S1", "page": "62"},
    "citations": {
        "history.incomeStatement.revenue": {"source": "S1", "page": "70"},
        "history.incomeStatement.costOfRevenue": {"source": "S1", "page": "70"},
        "history.incomeStatement.sga": {"source": "S1", "page": "71"},
        "history.incomeStatement.rnd": {"source": "S1", "page": "71"},
        "history.incomeStatement.otherOpex": {"source": "S1", "page": "71"},
        "history.incomeStatement.interestExpense": {"source": "S1", "page": "72"},
        "history.incomeStatement.interestIncome": {"source": "S1", "page": "72"},
        "history.incomeStatement.otherIncome": {"source": "S1", "page": "72"},
        "history.incomeStatement.tax": {"source": "S1", "page": "73"},
        "history.incomeStatement.shares": {"source": "S1", "page": "73"},
        "history.balanceSheet.cash": {"source": "S1", "page": "74"},
        "history.balanceSheet.accountsReceivable": {"source": "S1", "page": "74"},
        "history.balanceSheet.inventory": {"source": "S1", "page": "74"},
        "history.balanceSheet.otherCurrentAssets": {"source": "S1", "page": "74"},
        "history.balanceSheet.ppeNet": {"source": "S1", "page": "75"},
        "history.balanceSheet.goodwillIntangibles": {"source": "S1", "page": "75"},
        "history.balanceSheet.otherNonCurrentAssets": {"source": "S1", "page": "75"},
        "history.balanceSheet.accountsPayable": {"source": "S1", "page": "76"},
        "history.balanceSheet.otherCurrentLiabilities": {"source": "S1", "page": "76"},
        "history.balanceSheet.longTermDebt": {"source": "S1", "page": "76"},
        "history.balanceSheet.otherNonCurrentLiabilities": {"source": "S1", "page": "76"},
        "history.balanceSheet.commonStockApic": {"source": "S1", "page": "77"},
        "history.balanceSheet.retainedEarnings": {"source": "S1", "page": "77"},
        "history.balanceSheet.otherEquity": {"source": "S1", "page": "77"},
        "history.cashFlow.dna": {"source": "S1", "page": "79"},
        "history.cashFlow.capex": {"source": "S1", "page": "79"},
        "history.cashFlow.dividends": {"source": "S1", "page": "80"},
        "history.cashFlow.netDebtIssuance": {"source": "S1", "page": "80"},
        "history.balanceSheet.opening.accountsReceivable": {"source": "S1", "page": "74"},
        "history.segments.Instruments": {"source": "S1", "page": "84"},
        "history.segments.Consumables": {"source": "S1", "page": "84"},
    },
    "incomeStatement": {
        "revenue": [1000.0, 1100.0, 1210.0],
        "costOfRevenue": [600.0, 650.0, 715.0],
        "sga": [180.0, 190.0, 205.0],
        "rnd": [80.0, 88.0, 95.0],
        "otherOpex": [20.0, 22.0, 24.0],
        "interestExpense": [12.0, 13.0, 13.8],
        "interestIncome": [2.0, 3.0, 3.5],
        "otherIncome": [0.0, 0.0, 0.0],
        "tax": [24.2, 30.8, 35.354],
        "shares": [50.0, 50.0, 50.0],
    },
    "balanceSheet": {
        "opening": {"accountsReceivable": 125.0, "inventory": 75.0, "accountsPayable": 65.0},
        "cash": [74.26, 120.70, 173.442],
        "accountsReceivable": [120.0, 135.0, 150.0],
        "inventory": [90.0, 100.0, 108.0],
        "otherCurrentAssets": [20.0, 20.0, 20.0],
        "ppeNet": [300.0, 320.0, 345.0],
        "goodwillIntangibles": [150.0, 150.0, 150.0],
        "otherNonCurrentAssets": [40.0, 40.0, 40.0],
        "accountsPayable": [70.0, 80.0, 85.0],
        "otherCurrentLiabilities": [40.0, 40.0, 40.0],
        "longTermDebt": [200.0, 205.0, 213.0],
        "otherNonCurrentLiabilities": [30.0, 30.0, 30.0],
        "commonStockApic": [250.0, 250.0, 250.0],
        "retainedEarnings": [204.26, 280.70, 368.442],
        "otherEquity": [0.0, 0.0, 0.0],
    },
    "cashFlow": {
        "dna": [50.0, 55.0, 60.0],
        "capex": [-60.0, -75.0, -85.0],
        "otherInvesting": [0.0, 0.0, 0.0],
        "dividends": [-25.74, -32.76, -37.604],
        "netDebtIssuance": [10.0, 5.0, 8.0],
        "otherFinancing": [0.0, 0.0, 0.0],
        "beginningCash": [19.2, 74.26, 120.70],
    },
    "segments": {
        "names": ["Instruments", "Consumables"],
        "values": {"Instruments": [700.0, 760.0, 830.0], "Consumables": [300.0, 340.0, 380.0]},
    },
}

DRIVERS = {
    "revenueGrowth": [0.08, 0.075, 0.07, 0.06, 0.05],
    "grossMargin": [0.415, 0.42, 0.425, 0.43, 0.43],
    "sgaPctRev": [0.17, 0.168, 0.165, 0.163, 0.16],
    "rndPctRev": [0.078, 0.077, 0.076, 0.075, 0.075],
    "otherOpexPctRev": [0.02, 0.02, 0.02, 0.02, 0.02],
    "daPctRev": [0.05, 0.05, 0.049, 0.048, 0.048],
    "capexPctRev": [0.07, 0.068, 0.065, 0.062, 0.06],
    "taxRate": [0.22, 0.22, 0.22, 0.22, 0.22],
    "dso": [45.0, 45.0, 44.0, 44.0, 43.0],
    "dio": [55.0, 55.0, 54.0, 54.0, 53.0],
    "dpo": [43.0, 43.0, 43.0, 43.0, 43.0],
    "interestRateDebt": [0.06, 0.06, 0.06, 0.06, 0.06],
    "interestYieldCash": [0.03, 0.03, 0.03, 0.03, 0.03],
    "payoutRatio": [0.30, 0.30, 0.30, 0.30, 0.30],
    "sharesOutstanding": [50.0, 50.0, 50.0, 50.0, 50.0],
}
TERMINAL = {"growthRate": 0.025, "exitMultiple": 10.0, "gordonWeight": 0.5, "exitWeight": 0.5}
WACC_IN = {"riskFree": 0.042, "erp": 0.05, "beta": 1.1, "costOfDebtPreTax": 0.06, "sharePrice": 28.0, "dilutedShares": 50.0}
THRESHOLDS = {"buyUpside": 0.15, "sellUpside": -0.10}
DELTAS = {
    "Bear": {"revenueGrowth": -0.02, "grossMargin": -0.015, "sgaPctRev": 0.015, "terminalGrowth": -0.005, "exitMultiple": -1.5, "probability": 0.25},
    "Base": {"revenueGrowth": 0.0, "grossMargin": 0.0, "sgaPctRev": 0.0, "terminalGrowth": 0.0, "exitMultiple": 0.0, "probability": 0.50},
    "Bull": {"revenueGrowth": 0.02, "grossMargin": 0.015, "sgaPctRev": -0.01, "terminalGrowth": 0.005, "exitMultiple": 1.5, "probability": 0.25},
}
PEERS = [
    {"ticker": "PEER1", "exchange": "US", "name": "Peer One Corp.", "price": 45.0, "shares": 20.0, "netDebt": 100.0, "revenue": 500.0, "ebitda": 100.0, "eps": 2.5, "bvps": 20.0, "dps": 0.8, "source": "S2"},
    {"ticker": "PEER2", "exchange": "US", "name": "Peer Two Inc.", "price": 30.0, "shares": 40.0, "netDebt": 150.0, "revenue": 650.0, "ebitda": 135.0, "eps": 1.6, "bvps": 14.0, "dps": 0.5, "source": "S2"},
    {"ticker": "PEER3", "exchange": "US", "name": "Peer Three Ltd.", "price": 80.0, "shares": 15.0, "netDebt": 250.0, "revenue": 720.0, "ebitda": 145.0, "eps": 4.0, "bvps": 32.0, "dps": 1.2, "source": "S2"},
    {"ticker": "PEER4", "exchange": "US", "name": "Peer Four Co.", "price": 22.0, "shares": 60.0, "netDebt": 80.0, "revenue": 610.0, "ebitda": 133.0, "eps": 1.4, "bvps": 12.0, "dps": 0.4, "source": "S2"},
    {"ticker": "PEER5", "exchange": "US", "name": "Peer Five Group", "price": 55.0, "shares": 25.0, "netDebt": 120.0, "revenue": 700.0, "ebitda": 146.0, "eps": 2.9, "bvps": 24.0, "dps": 0.9, "source": "S2"},
]


def compute_wacc() -> tuple[float, dict]:
    ke = WACC_IN["riskFree"] + WACC_IN["beta"] * WACC_IN["erp"]
    tax = DRIVERS["taxRate"][0]
    kd_at = WACC_IN["costOfDebtPreTax"] * (1 - tax)
    debt = HIST["balanceSheet"]["longTermDebt"][-1]
    cash = HIST["balanceSheet"]["cash"][-1]
    mcap = WACC_IN["sharePrice"] * WACC_IN["dilutedShares"]
    net_debt = debt - cash
    ev = mcap + net_debt
    we, wd = mcap / ev, net_debt / ev
    wacc = we * ke + wd * kd_at
    return wacc, {"costOfEquity": ke, "afterTaxCostOfDebt": kd_at, "marketCap": mcap, "netDebt": net_debt,
                  "enterpriseValue": ev, "equityWeight": we, "debtWeight": wd}


def project_base() -> dict:
    """Replicate the base-case three statements; assert the balance sheet ties."""
    inc, bs, cf, drv = HIST["incomeStatement"], HIST["balanceSheet"], HIST["cashFlow"], DRIVERS
    rev_prev = inc["revenue"][-1]
    debt_prev, cash_prev = bs["longTermDebt"][-1], bs["cash"][-1]
    ar_prev, inv_prev, ap_prev = bs["accountsReceivable"][-1], bs["inventory"][-1], bs["accountsPayable"][-1]
    ppe_prev, re_prev = bs["ppeNet"][-1], bs["retainedEarnings"][-1]
    other_inc = inc["otherIncome"][-1]
    other_ca_prev, other_cl_prev = bs["otherCurrentAssets"][-1], bs["otherCurrentLiabilities"][-1]
    out = []
    for t in range(5):
        rev = rev_prev * (1 + drv["revenueGrowth"][t])
        cogs = rev * (1 - drv["grossMargin"][t])
        sga, rnd, other = rev * drv["sgaPctRev"][t], rev * drv["rndPctRev"][t], rev * drv["otherOpexPctRev"][t]
        ebit = rev - cogs - sga - rnd - other
        interest_exp = debt_prev * drv["interestRateDebt"][t]
        interest_inc = cash_prev * drv["interestYieldCash"][t]
        pbt = ebit - interest_exp + interest_inc + other_inc
        tax = pbt * drv["taxRate"][t]
        ni = pbt - tax
        shares = drv["sharesOutstanding"][t]
        eps = ni / shares
        dividends = -ni * drv["payoutRatio"][t]
        dna = rev * drv["daPctRev"][t]
        capex = -rev * drv["capexPctRev"][t]
        ar = rev / 365 * drv["dso"][t]
        inv = cogs / 365 * drv["dio"][t]
        ap = cogs / 365 * drv["dpo"][t]
        chg_wc = -((ar - ar_prev) + (inv - inv_prev) - (ap - ap_prev))
        cfo = ni + dna + chg_wc
        cfi = capex
        cff = dividends
        end_cash = cash_prev + cfo + cfi + cff
        ppe = ppe_prev - capex - dna
        re = re_prev + ni + dividends
        debt = debt_prev
        ebitda = ebit + dna
        total_assets = end_cash + ar + inv + other_ca_prev + ppe + bs["goodwillIntangibles"][-1] + bs["otherNonCurrentAssets"][-1]
        total_le = (ap + other_cl_prev + debt + bs["otherNonCurrentLiabilities"][-1]) + (bs["commonStockApic"][-1] + re + 0.0)
        assert abs(total_assets - total_le) < 1e-6, (t, total_assets, total_le)
        out.append({"revenue": rev, "cogs": cogs, "ebit": ebit, "ebitda": ebitda, "ni": ni, "eps": eps, "dps": eps * drv["payoutRatio"][t],
                    "fcf": (ebit * (1 - drv["taxRate"][t])) + dna + capex + chg_wc, "cash": end_cash, "debt": debt})
        rev_prev, debt_prev, cash_prev = rev, debt, end_cash
        ar_prev, inv_prev, ap_prev, ppe_prev, re_prev = ar, inv, ap, ppe, re
    return {"years": out}


def scenario_value(name: str, wacc: float) -> float:
    d = DELTAS[name]
    drv = DRIVERS
    rev = HIST["incomeStatement"]["revenue"][-1]
    nwc_prev = HIST["balanceSheet"]["accountsReceivable"][-1] + HIST["balanceSheet"]["inventory"][-1] - HIST["balanceSheet"]["accountsPayable"][-1]
    pv = 0.0
    for t in range(5):
        rev = rev * (1 + drv["revenueGrowth"][t] + d["revenueGrowth"])
        cogs = rev * (1 - (drv["grossMargin"][t] + d["grossMargin"]))
        ebit = rev - cogs - rev * ((drv["sgaPctRev"][t] + d["sgaPctRev"]) + drv["rndPctRev"][t] + drv["otherOpexPctRev"][t])
        nopat = ebit * (1 - drv["taxRate"][t])
        dna = rev * drv["daPctRev"][t]
        capex = -rev * drv["capexPctRev"][t]
        nwc = rev / 365 * drv["dso"][t] + cogs / 365 * (drv["dio"][t] - drv["dpo"][t])
        chg = -(nwc - nwc_prev)
        fcf = nopat + dna + capex + chg
        pv += fcf / (1 + wacc) ** (t + 1)
        nwc_prev = nwc
    g = TERMINAL["growthRate"] + d["terminalGrowth"]
    m = TERMINAL["exitMultiple"] + d["exitMultiple"]
    pv_g = fcf * (1 + g) / (wacc - g) / (1 + wacc) ** 5
    pv_e = (ebit + dna) * m / (1 + wacc) ** 5
    ev = pv + TERMINAL["gordonWeight"] * pv_g + TERMINAL["exitWeight"] * pv_e
    net_debt = HIST["balanceSheet"]["longTermDebt"][-1] - HIST["balanceSheet"]["cash"][-1]
    return (ev - net_debt) / WACC_IN["dilutedShares"]


def comps_value(proj: dict) -> tuple[float, dict]:
    def ratio(p):
        mcap = p["price"] * p["shares"]
        ev = mcap + p["netDebt"]
        return {"pe": p["price"] / p["eps"], "ev_rev": ev / p["revenue"], "ev_ebitda": ev / p["ebitda"], "pb": p["price"] / p["bvps"]}

    rs = [ratio(p) for p in PEERS]
    med = {k: statistics.median([r[k] for r in rs]) for k in ("pe", "ev_rev", "ev_ebitda", "pb")}
    fy1 = proj["years"][0]
    net_debt = HIST["balanceSheet"]["longTermDebt"][-1] - HIST["balanceSheet"]["cash"][-1]
    shares = WACC_IN["dilutedShares"]
    val_ev_ebitda = (med["ev_ebitda"] * fy1["ebitda"] - net_debt) / shares
    val_pe = med["pe"] * fy1["eps"]
    val_ev_rev = (med["ev_rev"] * fy1["revenue"] - net_debt) / shares
    bvps = HIST["balanceSheet"]["retainedEarnings"][-1] + HIST["balanceSheet"]["commonStockApic"][-1] + HIST["balanceSheet"]["otherEquity"][-1]
    bvps = bvps / HIST["incomeStatement"]["shares"][-1]
    val_pb = med["pb"] * bvps
    methods = {"ev_ebitda": val_ev_ebitda, "pe": val_pe, "ev_rev": val_ev_rev, "pb": val_pb}
    return sum(methods.values()) / 4, {"medians": med, "methods": methods, "bvps": bvps}


def build_analysis() -> dict:
    wacc, wacc_detail = compute_wacc()
    proj = project_base()
    vals = {name: scenario_value(name, wacc) for name in ("Bear", "Base", "Bull")}
    target = sum(DELTAS[n]["probability"] * vals[n] for n in vals)
    upside = target / WACC_IN["sharePrice"] - 1
    rating = "BUY" if upside >= THRESHOLDS["buyUpside"] else ("SELL" if upside <= THRESHOLDS["sellUpside"] else "HOLD")
    comps, comps_detail = comps_value(proj)
    hist = HIST
    hist_out = {k: v for k, v in hist.items() if k != "defaultCitation"}
    analysis = {
        "schemaVersion": "1.0",
        "company": {
            "name": "Acme Instruments Inc. (synthetic example)", "ticker": TICKER, "tickerSource": "ACME",
            "exchange": "US", "cik": None, "lei": None, "currency": "USD", "units": "millions",
            "rawUnitLabel": "in millions, except per-share data", "fiscalYearEnd": "12-31",
            "industry": "Electronic equipment & instruments (synthetic)", "sectorPack": None,
        },
        "run": {"date": RUN_DATE, "mode": "full", "language": "en", "audience": "generalist investor",
                "recalculated": False, "note": "Synthetic worked example generated by tests/make_analysis.py; not a real company."},
        "sources": SOURCES,
        "history": hist_out,
        "analysis": {
            "businessModel": {
                "summary": "Sells precision instruments (about two-thirds of revenue) and recurring consumables (about one-third). Installed-base consumables carry a higher margin and grow with the installed base.",
                "moat": "Switching costs from calibration workflows and a consumables pull-through attach rate; scale in field service.",
                "evidence": ["S1 p.12", "S1 p.84"],
            },
            "earningsQuality": {
                "score": 7, "scale": "1-10 (10 = highest quality)",
                "signals": [
                    {"signal": "Cash conversion", "reading": "Cumulative FY2022-FY2024 CFO of $447.3m versus net income of $320.3m (1.40x).", "evidence": "S1 p.70, p.79"},
                    {"signal": "Revenue growth vs receivables", "reading": "Revenue grew 10.0% in FY2024 while receivables grew 11.1%; DSO held near 45 days.", "evidence": "S1 p.70, p.74"},
                    {"signal": "Inventory build", "reading": "Inventory grew 8.0% in FY2024, below revenue growth; DIO eased to 55 days.", "evidence": "S1 p.74"},
                    {"signal": "Non-recurring items", "reading": "No material restructuring or one-off gains were identified in the three years reviewed.", "evidence": "S1 p.71-73"},
                ],
            },
            "reportingQuality": {"flags": [], "note": "No material reporting flags identified in the reviewed statements; this is a synthetic example."},
            "management": {
                "capitalAllocation": "Dividends were $37.6m, 30% of FY2024 net income and in line with the 30% payout assumed in forecasts; capex was 7.0% of revenue; net debt of $39.6m is 0.17x FY2024 EBITDA.",
                "evidence": "S1 p.77-80",
            },
            "esg": {
                "materialIssues": ["Energy use in instrument manufacturing", "Product take-back and e-waste", "Supply-chain labour standards"],
                "reading": "Scope 1 and 2 emissions disclosed for FY2024; no third-party assurance of the sustainability report was identified (synthetic example).",
                "evidence": "S3 p.8-24",
            },
            "risks": [
                {"name": "Cyclical capex in industrial end-markets", "severity": "high", "note": "About 45% of instrument revenue is tied to industrial capital budgets (synthetic assumption).", "evidence": "S1 p.14"},
                {"name": "Consumables gross-margin pressure", "severity": "medium", "note": "A 100 bp decline in group gross margin lowers base-case value per share by roughly 2-3%; see DCF sensitivity grid 1 for WACC and growth interactions.", "evidence": "S1 p.71"},
                {"name": "Customer concentration", "severity": "medium", "note": "Top ten customers were 28% of revenue in FY2024.", "evidence": "S1 p.15"},
            ],
            "thesis": {
                "bull": "Instrument growth sustains high single digits, consumables mix lifts gross margin toward 43%, and the stock re-rates toward 11x EV/EBITDA.",
                "bear": "Industrial capex slows, gross margin slips, and the multiple compresses to about 8.5x EV/EBITDA on lower growth.",
                "base": "Mid-single-digit to high-single-digit revenue growth with gradual margin expansion and steady cash conversion.",
            },
        },
        "assumptions": {
            "drivers": DRIVERS, "terminal": TERMINAL, "waccInputs": WACC_IN, "thresholds": THRESHOLDS,
        },
        "peers": PEERS,
        "valuation": {
            "method": "Probability-weighted scenario DCF (blended Gordon growth and exit multiple), cross-checked against peer multiples",
            "currency": "USD", "currentPrice": WACC_IN["sharePrice"],
            "perShare": {"dcf": round(vals["Base"], 4), "comps": round(comps, 4)},
            "scenarios": [
                {"name": "Bear", "probability": DELTAS["Bear"]["probability"], "value": round(vals["Bear"], 4)},
                {"name": "Base", "probability": DELTAS["Base"]["probability"], "value": round(vals["Base"], 4)},
                {"name": "Bull", "probability": DELTAS["Bull"]["probability"], "value": round(vals["Bull"], 4)},
            ],
            "priceTarget": round(target, 4), "rating": rating, "upside": round(upside, 4),
            "wacc": round(wacc, 6),
            "waccDetail": {k: round(v, 6) for k, v in wacc_detail.items()},
            "compsDetail": {"medians": {k: round(v, 4) for k, v in comps_detail["medians"].items()},
                            "methods": {k: round(v, 4) for k, v in comps_detail["methods"].items()},
                            "targetBvps": round(comps_detail["bvps"], 4)},
            "scenarioDeltas": DELTAS,
            "notes": "Synthetic example. Target is the probability-weighted average of Bear, Base and Bull per-share DCF values. Rating: BUY if upside >= 15%, SELL if upside <= -10%, otherwise HOLD. Research convention, not investment advice.",
        },
        "priorRun": None,
        "gaps": [
            {"area": "Data provenance", "detail": "All figures in this worked example are synthetic and exist only to exercise the skill; they do not describe a real company.", "impact": "None for testing; do not cite in real research."},
            {"area": "Quarterly data", "detail": "Quarterly statements, transcripts and consensus estimates were not supplied in the synthetic example.", "impact": "Near-term catalyst analysis is limited to the annual figures."},
        ],
        "checks": {},
    }
    return analysis


def main() -> int:
    analysis = build_analysis()
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "analysis.json"
    path.write_text(json.dumps(analysis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    v = analysis["valuation"]
    print("wrote", path)
    print("WACC", v["wacc"], "scenarios", {s["name"]: s["value"] for s in v["scenarios"]}, "target", v["priceTarget"], "rating", v["rating"], "comps", v["perShare"]["comps"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
