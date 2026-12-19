#!/usr/bin/env python3
"""Explore valuation assumptions without opening Excel.

Replicates the workbook's Base-case and scenario DCF formula chain in plain
Python (the same chain as ``scripts/build_model.py``: Revenue -> IS -> CF ->
NWC -> FCF -> WACC -> Gordon/exit terminal value -> equity bridge -> per-share
value -> probability-weighted target and rating), taking **every** assumption
from ``analysis.json``.  It carries no defaults of its own: a missing input is
an error, not an invitation to guess.

Three things it does:

1. **Parity gate** (always on when a workbook is present).  Recomputes the
   case and compares with the recalculated workbook values (``*.calc.json``
   next to the model, recalculating with ``recalc.py`` if absent):
   ``DCF!C28``, ``Scenarios!C68:C70``, ``Scenarios!B72`` and ``WACC!C22``.
   Any difference above 0.01 per share (0.0001 for WACC) exits **3**.
2. **Grid** (``--grid key=v1,v2,...``, repeatable for a cartesian product):
   sets one or more assumptions and prints a compact table of WACC, Bear,
   Base DCF, weighted target, upside and rating for each row.
3. **Solver** (``--solve key``): finds the value of one assumption that makes
   the Base-case DCF per share equal the current share price (or
   ``--solve-value``).

Keys accepted by ``--grid`` / ``--solve``:
  * any ``assumptions.drivers`` key (``revenueGrowth``, ``grossMargin``,
    ``sgaPctRev``, ``rndPctRev``, ``otherOpexPctRev``, ``daPctRev``,
    ``capexPctRev``, ``taxRate``, ``dso``, ``dio``, ``dpo``, ...) — a scalar
    replaces that driver in **all five** forecast years;
  * ``terminal`` keys: ``growthRate``, ``exitMultiple``, ``gordonWeight``,
    ``exitWeight`` (also spelled ``terminalGrowth`` / ``terminalGrowthRate``);
  * ``waccInputs`` keys: ``riskFree``, ``erp``, ``beta``, ``costOfDebtPreTax``,
    ``sharePrice``, ``dilutedShares`` (``beta``/``riskFree``/``erp`` are
    unambiguous and need no prefix).
  For --grid only, a driver may be given as a full five-year path:
  ``revenueGrowth=[0.10,0.08,0.06,0.05,0.04]``.

Usage:
    python scripts/explore.py --run RUN_DIR [--grid KEY=V1,V2 ...]
        [--solve KEY] [--solve-value PRICE] [--json-out PATH]
        [--workbook XLSX] [--calc CALC_JSON] [--no-parity]

Exit codes (docs/pipeline-contract.md): 0 ok, 2 bad input, 3 parity/gate
failed.  Stdout carries exactly one ``@@lorn-step`` marker line; the table goes
to stderr and, with ``--json-out``, to a JSON artifact.
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _step  # noqa: E402

SCRIPT = "explore"
TOL_PARITY = 0.01 + 1e-9       # per-share tie-out tolerance required by the contract
TOL_WACC = 0.0001
FORECAST_YEARS = 5

DRIVER_KEYS = [
    "revenueGrowth", "grossMargin", "sgaPctRev", "rndPctRev", "otherOpexPctRev", "daPctRev", "capexPctRev",
    "taxRate", "dso", "dio", "dpo", "interestRateDebt", "interestYieldCash", "payoutRatio", "sharesOutstanding",
]
TERMINAL_KEYS = ["growthRate", "exitMultiple", "gordonWeight", "exitWeight"]
WACC_KEYS = ["riskFree", "erp", "beta", "costOfDebtPreTax", "sharePrice", "dilutedShares"]
ALIASES = {
    "terminalGrowth": ("terminal", "growthRate"), "terminalGrowthRate": ("terminal", "growthRate"),
    "terminal.growthRate": ("terminal", "growthRate"), "terminal.exitMultiple": ("terminal", "exitMultiple"),
    "terminal.gordonWeight": ("terminal", "gordonWeight"), "terminal.exitWeight": ("terminal", "exitWeight"),
    "waccInputs.beta": ("waccInputs", "beta"), "waccInputs.riskFree": ("waccInputs", "riskFree"),
    "waccInputs.erp": ("waccInputs", "erp"), "waccInputs.costOfDebtPreTax": ("waccInputs", "costOfDebtPreTax"),
    "waccInputs.sharePrice": ("waccInputs", "sharePrice"), "waccInputs.dilutedShares": ("waccInputs", "dilutedShares"),
    "g": ("terminal", "growthRate"), "rf": ("waccInputs", "riskFree"), "riskFreeRate": ("waccInputs", "riskFree"),
}


class BadInput(ValueError):
    """Missing or malformed inputs in analysis.json / CLI (exit 2)."""


def _num(x, name: str) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        raise BadInput(f"analysis.json value {name} is missing or not numeric ({x!r})")
    return float(x)


def _vec(container: dict, key: str, name: str) -> list[float]:
    v = container.get(key)
    if not isinstance(v, list) or len(v) != FORECAST_YEARS:
        raise BadInput(f"analysis.json {name}.{key} must be a list of {FORECAST_YEARS} numbers (found {v!r})")
    return [_num(x, f"{name}.{key}") for x in v]


# --------------------------------------------------------------------------- model inputs
def resolve_key(key: str) -> tuple[str, str]:
    """Map a CLI key to (section, canonical key) in analysis.json assumptions."""
    k = key.strip()
    if k in ALIASES:
        return ALIASES[k]
    if k in DRIVER_KEYS:
        return "drivers", k
    if k in TERMINAL_KEYS:
        return "terminal", k
    if k in WACC_KEYS:
        return "waccInputs", k
    if k == "beta":
        return "waccInputs", "beta"
    raise BadInput(f"unknown assumption key {key!r}; use one of {DRIVER_KEYS + TERMINAL_KEYS + WACC_KEYS}")


class Inputs:
    """A deep copy of the assumption blocks plus the balance-sheet anchors the chain needs."""

    def __init__(self, analysis: dict):
        if not isinstance(analysis, dict):
            raise BadInput("analysis.json is not a JSON object")
        self.ticker = ((analysis.get("company") or {}).get("ticker")) or "?"
        a = analysis.get("assumptions")
        if not isinstance(a, dict):
            raise BadInput("analysis.json is missing assumptions{}")
        drv, term, wacc = a.get("drivers") or {}, a.get("terminal") or {}, a.get("waccInputs") or {}
        self.drivers = {k: _vec(drv, k, "assumptions.drivers") for k in DRIVER_KEYS}
        self.terminal = {k: _num(term.get(k), f"assumptions.terminal.{k}") for k in TERMINAL_KEYS}
        self.wacc_inputs = {k: _num(wacc.get(k), f"assumptions.waccInputs.{k}") for k in WACC_KEYS}
        hist = analysis.get("history") or {}
        seg = (hist.get("segments") or {})
        names = seg.get("names") or []
        vals = seg.get("values") or {}
        if not names:
            raise BadInput("analysis.json history.segments.names is empty")
        try:
            self.revenue_last_actual = float(sum(float(vals[n][-1]) for n in names))
        except (KeyError, IndexError, TypeError, ValueError):
            raise BadInput("analysis.json history.segments.values must give a list of actuals per segment name")
        bs = hist.get("balanceSheet") or {}

        def last(key: str) -> float:
            v = bs.get(key)
            if not isinstance(v, list) or not v:
                raise BadInput(f"analysis.json history.balanceSheet.{key} is missing")
            return _num(v[-1], f"history.balanceSheet.{key}[-1]")

        # Latest actual balance-sheet anchors used by WACC!C16/C17 and CF!C8.
        self.debt_last_actual = last("longTermDebt")
        self.cash_last_actual = last("cash")
        self.ar_last_actual = last("accountsReceivable")
        self.inv_last_actual = last("inventory")
        self.ap_last_actual = last("accountsPayable")
        thr = a.get("thresholds")
        self.thresholds = ({k: float(v) for k, v in thr.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
                           if isinstance(thr, dict) else {})
        val = analysis.get("valuation") or {}
        sd = val.get("scenarioDeltas")
        if not isinstance(sd, dict):
            raise BadInput("analysis.json valuation.scenarioDeltas is missing; explore.py has no built-in scenario defaults")
        self.scenario_deltas: dict[str, dict] = {}
        for name in ("Bear", "Base", "Bull"):
            d = sd.get(name)
            if not isinstance(d, dict):
                raise BadInput(f"analysis.json valuation.scenarioDeltas.{name} is missing")
            try:
                self.scenario_deltas[name] = {
                    "revenueGrowth": float(d["revenueGrowth"]), "grossMargin": float(d["grossMargin"]),
                    "sgaPctRev": float(d["sgaPctRev"]), "terminalGrowth": float(d["terminalGrowth"]),
                    "exitMultiple": float(d["exitMultiple"]), "probability": float(d["probability"]),
                }
            except (KeyError, TypeError, ValueError) as exc:
                raise BadInput(f"analysis.json valuation.scenarioDeltas.{name} is incomplete: {exc!r}")
        self.copy = Inputs.__new__(Inputs)
        self.copy.__dict__ = {
            **self.__dict__,
            "drivers": {k: list(v) for k, v in self.drivers.items()},
            "terminal": dict(self.terminal),
            "wacc_inputs": dict(self.wacc_inputs),
            "scenario_deltas": {k: dict(v) for k, v in self.scenario_deltas.items()},
        }
        return

    def fresh(self) -> "Inputs":
        return self.copy

    def set(self, section: str, key: str, value) -> None:
        if section == "drivers":
            if isinstance(value, (list, tuple)):
                if len(value) != FORECAST_YEARS:
                    raise BadInput(f"driver {key} path needs {FORECAST_YEARS} values, got {len(value)}")
                self.drivers[key] = [float(v) for v in value]
            else:
                self.drivers[key] = [float(value)] * FORECAST_YEARS
        elif section == "terminal":
            self.terminal[key] = float(value)
        elif section == "waccInputs":
            self.wacc_inputs[key] = float(value)
        else:  # pragma: no cover - guarded by resolve_key
            raise BadInput(f"unknown section {section!r}")


# --------------------------------------------------------------------------- formula chain
def _wacc(inp: Inputs) -> dict:
    w = inp.wacc_inputs
    tax = inp.drivers["taxRate"][0]  # WACC!C11 = Assumptions!F14 (first forecast year)
    cost_equity = w["riskFree"] + w["beta"] * w["erp"]                      # WACC!C9
    cost_debt_at = w["costOfDebtPreTax"] * (1.0 - tax)                      # WACC!C12
    market_equity = w["sharePrice"] * w["dilutedShares"]                    # WACC!C15
    net_debt = inp.debt_last_actual - inp.cash_last_actual                  # WACC!C18 = C16 - C17
    ev = market_equity + net_debt                                          # WACC!C19
    if ev == 0:
        raise BadInput("enterprise value (market equity + net debt) is zero; WACC is undefined")
    wacc = (market_equity / ev) * cost_equity + (net_debt / ev) * cost_debt_at  # WACC!C22
    return {"costOfEquity": cost_equity, "afterTaxCostOfDebt": cost_debt_at, "marketEquity": market_equity,
            "netDebt": net_debt, "enterpriseValue": ev, "equityWeight": market_equity / ev,
            "debtWeight": net_debt / ev, "wacc": wacc}


def _project(inp: Inputs, d: dict | None = None) -> dict:
    """One five-year unlevered FCF projection.  ``d`` = scenario deltas (None = Base)."""
    drv = inp.drivers
    d = d or {"revenueGrowth": 0.0, "grossMargin": 0.0, "sgaPctRev": 0.0, "terminalGrowth": 0.0, "exitMultiple": 0.0}
    rev_prev = inp.revenue_last_actual
    nwc_prev = inp.ar_last_actual + inp.inv_last_actual - inp.ap_last_actual  # BS!E7+BS!E8-BS!E15
    fcf, revs, ebits, ebitdas = [], [], [], []
    for t in range(FORECAST_YEARS):
        rev = rev_prev * (1.0 + drv["revenueGrowth"][t] + d["revenueGrowth"])                 # Scenarios!B{r}
        cogs = rev * (1.0 - (drv["grossMargin"][t] + d["grossMargin"]))                       # Scenarios!C{r}
        opex = rev * ((drv["sgaPctRev"][t] + d["sgaPctRev"]) + drv["rndPctRev"][t] + drv["otherOpexPctRev"][t])
        ebit = rev - cogs - opex                                                              # Scenarios!D{r}
        nopat = ebit * (1.0 - drv["taxRate"][t])                                              # Scenarios!E{r}
        dna = rev * drv["daPctRev"][t]                                                        # Scenarios!F{r}
        capex = -rev * drv["capexPctRev"][t]                                                  # Scenarios!G{r}
        nwc = rev / 365.0 * drv["dso"][t] + cogs / 365.0 * (drv["dio"][t] - drv["dpo"][t])    # Scenarios!H{r}
        dnwc = -(nwc - nwc_prev)                                                              # Scenarios!I{r}
        fcf.append(nopat + dna + capex + dnwc)                                                # Scenarios!J{r}
        revs.append(rev)
        ebits.append(ebit)
        ebitdas.append(ebit + dna)
        rev_prev, nwc_prev = rev, nwc
    return {"fcf": fcf, "revenue": revs, "ebit": ebits, "ebitda": ebitdas}


def valuation(inp: Inputs, with_scenarios: bool = True) -> dict:
    """Full model chain for one Inputs state: WACC, Base DCF per share, scenarios, target, upside, rating."""
    w = _wacc(inp)
    wacc = w["wacc"]
    term = inp.terminal
    base_proj = _project(inp)

    def per_share(deltas: dict | None, g_mult: float | None = None) -> dict:
        proj = _project(inp, deltas)
        d = deltas or {"terminalGrowth": 0.0, "exitMultiple": 0.0}
        pv_fcf = 0.0
        for t in range(FORECAST_YEARS):
            pv_fcf += proj["fcf"][t] / ((1.0 + wacc) ** (t + 1))
        g = term["growthRate"] + d["terminalGrowth"]
        m = term["exitMultiple"] + d["exitMultiple"]
        tv_gordon = proj["fcf"][-1] * (1.0 + g) / (wacc - g) if wacc != g else float("nan")
        pv_gordon = tv_gordon / ((1.0 + wacc) ** FORECAST_YEARS)
        tv_exit = proj["ebitda"][-1] * m
        pv_exit = tv_exit / ((1.0 + wacc) ** FORECAST_YEARS)
        tv_blend = term["gordonWeight"] * pv_gordon + term["exitWeight"] * pv_exit
        equity = pv_fcf + tv_blend - w["netDebt"]
        return {"perShare": equity / inp.wacc_inputs["dilutedShares"], "pvFcf": pv_fcf, "pvGordon": pv_gordon,
                "pvExit": pv_exit, "pvTerminal": tv_blend, "enterpriseValue": pv_fcf + tv_blend, "equity": equity,
                "netDebt": w["netDebt"], "ebitdaFinal": proj["ebitda"][-1], "fcf": proj["fcf"]}

    base = per_share(None)
    out = {"wacc": wacc, "waccDetail": w, "base": base, "perShareDcf": base["perShare"]}
    price = inp.wacc_inputs["sharePrice"]
    out["currentPrice"] = price
    if with_scenarios:
        scen = {}
        for name in ("Bear", "Base", "Bull"):
            scen[name] = per_share(inp.scenario_deltas[name])
        out["scenarios"] = scen
        target = sum(inp.scenario_deltas[n]["probability"] * scen[n]["perShare"] for n in ("Bear", "Base", "Bull"))
        out["priceTarget"] = target
        out["upside"] = target / price - 1.0 if price else float("nan")
        buy, sell = inp.thresholds.get("buyUpside"), inp.thresholds.get("sellUpside")
        if buy is None or sell is None:
            out["rating"] = None
        else:
            out["rating"] = "BUY" if out["upside"] >= buy else ("SELL" if out["upside"] <= sell else "HOLD")
    return out


# --------------------------------------------------------------------------- parity with the workbook
def _find_workbook(run_dir: Path, ticker: str) -> Path | None:
    cands = sorted(run_dir.glob(f"Lorn_{ticker}_Model_*.xlsx"))
    return cands[-1] if cands else None


def parity(inp: Inputs, run_dir: Path, workbook: Path | None = None, calc_path: Path | None = None) -> dict:
    """Compare the Python chain with the recalculated workbook.  Returns a report dict."""
    import recalc as recalc_mod

    wb = Path(workbook) if workbook else _find_workbook(run_dir, inp.ticker)
    if not wb or not wb.exists():
        raise BadInput(f"model workbook not found for ticker {inp.ticker} in {run_dir}; pass --workbook or --no-parity")
    cj = Path(calc_path) if calc_path else wb.with_name(wb.stem + ".calc.json")
    calc = None
    if cj.exists():
        try:
            calc = recalc_mod.load_calc(cj)
        except Exception:
            calc = None
    recalculated_now = False
    if not calc or calc.get("status") != "ok" or not calc.get("values"):
        calc = recalc_mod.recalc(wb, cj)
        recalculated_now = True
    if not calc or calc.get("status") != "ok" or not calc.get("recalculated"):
        reason = (calc or {}).get("reason") or (calc or {}).get("error") or "recalculation failed"
        return {"status": "failed", "error": f"workbook could not be recalculated: {reason}", "workbook": str(wb),
                "calc_json": str(cj), "rows": [], "maxAbsDiff": None}
    v = calc.get("values") or {}
    res = valuation(inp)
    expect = [
        ("WACC!C22", "WACC", res["wacc"], TOL_WACC),
        ("DCF!C28", "Base DCF per share", res["perShareDcf"], TOL_PARITY),
        ("Scenarios!C68", "Bear per share", res["scenarios"]["Bear"]["perShare"], TOL_PARITY),
        ("Scenarios!C69", "Base scenario per share", res["scenarios"]["Base"]["perShare"], TOL_PARITY),
        ("Scenarios!C70", "Bull per share", res["scenarios"]["Bull"]["perShare"], TOL_PARITY),
        ("Scenarios!B72", "Price target", res["priceTarget"], TOL_PARITY),
        ("DCF!E37", "Grid 1 centre (WACC x g)", res["perShareDcf"], TOL_PARITY),
        ("DCF!E46", "Grid 2 centre (WACC x exit)", res["perShareDcf"], TOL_PARITY),
        ("DCF!E55", "Grid 3 centre (g x exit)", res["perShareDcf"], TOL_PARITY),
    ]
    rows, worst, failed = [], 0.0, False
    for cell, label, got, tol in expect:
        wbv = v.get(cell)
        if isinstance(wbv, bool) or not isinstance(wbv, (int, float)):
            rows.append({"cell": cell, "label": label, "workbook": wbv, "explore": got, "diff": None, "tolerance": tol, "ok": False})
            failed = True
            continue
        diff = abs(float(wbv) - float(got))
        ok = diff <= tol
        if cell != "WACC!C22":
            worst = max(worst, diff)
        failed = failed or not ok
        rows.append({"cell": cell, "label": label, "workbook": float(wbv), "explore": round(float(got), 6),
                     "diff": round(diff, 6), "tolerance": tol, "ok": ok})
    return {"status": "fail" if failed else "pass", "workbook": str(wb), "calc_json": str(cj), "engine": calc.get("engine"),
            "recalculatedNow": recalculated_now, "rows": rows, "maxAbsDiff": round(worst, 6),
            "tolerance": TOL_PARITY}


# --------------------------------------------------------------------------- grid & solver
def parse_value(text: str):
    t = text.strip()
    if t.startswith("[") and t.endswith("]"):
        body = t[1:-1].strip()
        if not body:
            raise BadInput("empty [..] path")
        try:
            vals = [float(x.strip()) for x in body.split(",") if x.strip() != ""]
        except ValueError:
            raise BadInput(f"path {t!r} must contain numbers only")
        if len(vals) != FORECAST_YEARS:
            raise BadInput(f"path {t!r} needs exactly {FORECAST_YEARS} values")
        return vals
    try:
        return float(t)
    except ValueError:
        raise BadInput(f"{text!r} is not a number or a [a,b,c,d,e] path")


def parse_grid(specs: list[str]) -> list[tuple[str, list]]:
    out = []
    for spec in specs or []:
        if "=" not in spec:
            raise BadInput(f"--grid expects KEY=V1,V2,..., got {spec!r}")
        key, rest = spec.split("=", 1)
        resolve_key(key)
        rest = rest.strip()
        if "[" in rest:
            # one or more five-year paths: revenueGrowth=[.5,.3,.2,.1,.05];[.6,.3,.2,.1,.05]
            groups = re.findall(r"\[[^\]]*\]", rest)
            if "".join(groups).replace(" ", "") != rest.replace(" ", "").replace(";", ""):
                raise BadInput(f"--grid {key}: mix of paths and scalars is not supported; use paths only or scalars only")
            vals = [parse_value(g) for g in groups]
        else:
            # scalars are comma separated, full paths are semicolon separated: 0.3,0.4,0.5  |  [..];[..]
            parts = [x for x in rest.split(";") if x.strip() != ""] if ";" in rest else [x for x in rest.split(",") if x.strip() != ""]
            vals = [parse_value(x) for x in parts]
        if not vals:
            raise BadInput(f"--grid {spec!r} has no values")
        out.append((key, vals))
    return out


def run_grid(base: Inputs, specs: list[tuple[str, list]]) -> list[dict]:
    keys = [k for k, _ in specs]
    if len({resolve_key(k) for k in keys}) != len(keys):
        raise BadInput("--grid lists the same key more than once")
    rows = []
    for combo in itertools.product(*[vals for _, vals in specs]):
        inp = base.fresh()
        for key, val in zip(keys, combo):
            section, canon = resolve_key(key)
            inp.set(section, canon, val)
        r = valuation(inp)
        rows.append({"set": {k: v for k, v in zip(keys, combo)}, "wacc": r["wacc"], "dcf": r["perShareDcf"],
                     "bear": r["scenarios"]["Bear"]["perShare"], "base": r["scenarios"]["Base"]["perShare"],
                     "bull": r["scenarios"]["Bull"]["perShare"], "target": r["priceTarget"],
                     "upside": r["upside"], "rating": r["rating"]})
    return rows


SOLVE_DOMAINS = {
    # key -> (low, high); the solver expands the bracket if the sign does not change inside.
    "terminal.exitMultiple": (0.0, 100.0),
    "terminal.growthRate": (-0.05, None),  # high = WACC - 1e-4 (must stay below WACC)
    "waccInputs.beta": (0.0, 6.0),
    "drivers.revenueGrowth": (-0.9, 6.0),
    "drivers.grossMargin": (-0.5, 0.99),
    "drivers.sgaPctRev": (0.0, 0.9),
    "drivers.rndPctRev": (0.0, 0.9),
    "drivers.otherOpexPctRev": (0.0, 0.9),
    "drivers.taxRate": (0.0, 0.95),
    "drivers.capexPctRev": (0.0, 0.9),
    "drivers.daPctRev": (0.0, 0.9),
    "drivers.dso": (0.0, 400.0),
    "drivers.dio": (0.0, 600.0),
    "drivers.dpo": (0.0, 600.0),
    "waccInputs.riskFree": (0.0, 0.25),
    "waccInputs.erp": (0.0, 0.25),
    "waccInputs.costOfDebtPreTax": (0.0, 0.5),
}


def _solve_one(base: Inputs, key: str, target_value: float, mode: str) -> dict:
    section, canon = resolve_key(key)
    skey = f"{section}.{canon}"
    if skey in ("terminal.exitWeight", "terminal.gordonWeight", "waccInputs.sharePrice", "waccInputs.dilutedShares"):
        raise BadInput(f"--solve does not support {key!r} (the target value is linear or degenerate in it)")

    def value_at(x: float) -> float:
        inp = base.fresh()
        inp.set(section, canon, x)
        r = valuation(inp, with_scenarios=(mode == "target"))
        return r["priceTarget"] if mode == "target" else r["perShareDcf"]

    def base_value() -> float:
        r = valuation(base, with_scenarios=(mode == "target"))
        return r["priceTarget"] if mode == "target" else r["perShareDcf"]

    def valid(x: float) -> bool:
        try:
            v = value_at(x)
            return v == v and abs(v) != float("inf")
        except (BadInput, ZeroDivisionError, ValueError, OverflowError):
            return False

    v0 = base_value()
    res = {"key": key, "canonical": skey, "mode": mode, "targetValue": target_value, "baseValue": v0,
           "baseDifference": target_value - v0, "status": "no_solution"}
    if abs(v0 - target_value) <= 1e-9:
        inp = base.fresh()
        sol = inp.drivers[canon] if section == "drivers" else (inp.terminal[canon] if section == "terminal" else inp.wacc_inputs[canon])
        res.update({"status": "solved", "solution": sol, "checkValue": v0, "residual": 0.0})
        if mode == "base":
            res.update({"weightedTargetAtSolution": valuation(base)["priceTarget"], "upsideAtSolution": valuation(base)["upside"],
                        "ratingAtSolution": valuation(base)["rating"]})
        return res

    if skey in SOLVE_DOMAINS:
        lo0, hi0 = SOLVE_DOMAINS[skey]
    else:
        lo0, hi0 = 0.0, 1.0
    if hi0 is None:  # terminal growth: must stay below the base WACC
        hi0 = base.terminal["growthRate"] + (valuation(base)["wacc"] - base.terminal["growthRate"]) - 1e-4
        hi0 = max(hi0, lo0 + 1e-4)
    # find a bracket where f(x) = value_at(x) - target changes sign
    cands = [lo0, hi0]
    lo = hi = None
    def f(x: float) -> float | None:
        if not valid(x):
            return None
        return value_at(x) - target_value
    # Scan a ladder of points between lo0 and hi0 to locate a sign change (the value can be non-monotone in beta/growth via WACC).
    steps = 80
    xs = [lo0 + (hi0 - lo0) * i / steps for i in range(steps + 1)]
    prev_x, prev_f = None, None
    bracket = None
    for x in xs:
        fx = f(x)
        if fx is None:
            continue
        if fx == 0:
            bracket = (x, x)
            break
        if prev_f is not None and (prev_f < 0) != (fx < 0):
            bracket = (prev_x, x)
            break
        prev_x, prev_f = x, fx
    if bracket is None:
        # expand beyond the nominal domain where a larger value is still meaningful
        if skey in ("terminal.exitMultiple", "waccInputs.beta", "drivers.revenueGrowth"):
            probe = [hi0 * 2, hi0 * 4, hi0 * 8] if skey != "drivers.revenueGrowth" else [10.0, 20.0]
            last_x, last_f = prev_x, prev_f
            for x in probe:
                fx = f(x)
                if fx is None:
                    continue
                if fx == 0:
                    bracket = (x, x)
                    break
                if last_f is not None and (last_f < 0) != (fx < 0):
                    bracket = (last_x, x)
                    break
                last_x, last_f = x, fx
    if bracket is None:
        vals_at = [(x, value_at(x)) for x in (xs[0], xs[-1]) if valid(x)]
        res["note"] = "value never crosses the target on the explored domain"
        if vals_at:
            res["note"] += f" ({vals_at[0][0]:g} -> {vals_at[0][1]:.2f}; {vals_at[-1][0]:g} -> {vals_at[-1][1]:.2f})"
        return res
    a, b = bracket
    if a == b:
        sol = a
    else:
        fa = value_at(a) - target_value
        for _ in range(200):
            mid = (a + b) / 2.0
            fm = value_at(mid) - target_value
            if abs(fm) < 1e-10 or abs(b - a) < 1e-12:
                a = b = mid
                break
            if (fa < 0) != (fm < 0):
                b = mid
            else:
                a, fa = mid, fm
        sol = (a + b) / 2.0
    # verify
    chk = base.fresh()
    chk.set(section, canon, sol)
    rc = valuation(chk, with_scenarios=True)
    chk_val = rc["priceTarget"] if mode == "target" else rc["perShareDcf"]
    res.update({"status": "solved", "solution": sol, "checkValue": chk_val,
                "residual": chk_val - target_value})
    if section == "drivers":
        res["appliedAs"] = "uniform across all five forecast years"
    if mode == "base":
        res["weightedTargetAtSolution"] = rc["priceTarget"]
        res["upsideAtSolution"] = rc["upside"]
        res["ratingAtSolution"] = rc["rating"]
    return res


# --------------------------------------------------------------------------- reporting
def _fmt(x, nd=2, pct=False) -> str:
    if x is None:
        return "n/a"
    if isinstance(x, str):
        return x
    if pct:
        return f"{x * 100:.1f}%"
    return f"{x:,.{nd}f}"


def _table(headers: list[str], rows: list[list[str]]) -> str:
    widths = [len(h) for h in headers]
    for r in rows:
        for i, c in enumerate(r):
            widths[i] = max(widths[i], len(c))
    line = "  ".join(h.ljust(widths[i]) for i, h in enumerate(headers))
    sep = "  ".join("-" * widths[i] for i in range(len(headers)))
    body = "\n".join("  ".join(str(c).ljust(widths[i]) for i, c in enumerate(r)) for r in rows)
    return line + "\n" + sep + "\n" + body


def _short(key: str) -> str:
    return {"growthRate": "g", "terminalGrowth": "g", "exitMultiple": "exit x", "beta": "beta"}.get(key, key)


def main(argv: list[str] | None = None) -> int:
    t0 = time.time()
    ap = argparse.ArgumentParser(
        description="Replicate the workbook DCF, sweep assumption grids and solve for the assumption that equals the price. "
                    "Every assumption is read from analysis.json; parity with the recalculated workbook is gated at 0.01 per share.")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--run", help="run folder with analysis.json (and the model workbook for the parity gate)")
    src.add_argument("--analysis", help="path to analysis.json directly (parity only if a workbook sits next to it)")
    ap.add_argument("--workbook", default=None, help="model .xlsx for the parity gate (default: Lorn_<T>_Model_*.xlsx in the run folder)")
    ap.add_argument("--calc", default=None, help="recalculated values .calc.json to compare against (default: next to the workbook)")
    ap.add_argument("--no-parity", action="store_true", help="skip the parity gate (pure sweep / solver runs)")
    ap.add_argument("--grid", action="append", default=[], metavar="KEY=V1,V2",
                    help="sweep values for one assumption; repeat for a cartesian product")
    ap.add_argument("--solve", default=None, metavar="KEY", help="find the KEY value that makes the Base-case DCF equal --solve-value")
    ap.add_argument("--solve-target", choices=["base", "target"], default="base",
                    help="what the solver sets equal to --solve-value: 'base' = Base-case DCF per share (default), 'target' = probability-weighted target")
    ap.add_argument("--solve-value", type=float, default=None, help="value to solve for (default: the current share price in analysis.json)")
    ap.add_argument("--json-out", default=None, help="write the full result (parity, grid rows, solver) to this JSON file")
    ap.add_argument("--quiet", action="store_true", help="suppress the table on stderr (marker and --json-out still written)")
    args = ap.parse_args(argv)

    try:
        if args.run:
            run_dir = Path(args.run)
            if not run_dir.is_dir():
                raise BadInput(f"run folder not found: {run_dir}")
            analysis_path = run_dir / "analysis.json"
        else:
            analysis_path = Path(args.analysis)
            run_dir = analysis_path.parent
        if not analysis_path.is_file():
            raise BadInput(f"analysis.json not found: {analysis_path}")
        try:
            analysis = json.loads(analysis_path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise BadInput(f"analysis.json is not valid JSON: {exc}")
        base = Inputs(analysis)
        specs = parse_grid(args.grid)
        grid_keys = [k for k, _ in specs]
        if len({resolve_key(k) for k in grid_keys}) != len(grid_keys):
            raise BadInput("--grid lists the same key more than once")
        if len(specs) > 6 or (specs and __import__("math").prod(len(v) for _, v in specs) > 2000):
            raise BadInput("grid too large: at most 6 axes and 2000 combinations per call")
        if args.solve:
            resolve_key(args.solve)
        if args.solve_value is not None and not (args.solve_value > 0):
            raise BadInput("--solve-value must be positive")
    except BadInput as exc:
        _step.log(SCRIPT, f"ERROR: {exc}")
        return _step.emit(SCRIPT, "failed", {}, [str(exc)], [], time.time() - t0, exit_code=2)

    result: dict = {"script": SCRIPT, "run": str(run_dir), "ticker": base.ticker, "tolerance": TOL_PARITY}
    warnings: list[str] = []
    counts: dict = {}

    # ---- the case itself (always evaluated; doubles as parity truth)
    current = valuation(base)
    result["current"] = {
        "wacc": current["wacc"], "dcfPerShare": current["perShareDcf"],
        "bear": current["scenarios"]["Bear"]["perShare"], "base": current["scenarios"]["Base"]["perShare"],
        "bull": current["scenarios"]["Bull"]["perShare"], "priceTarget": current["priceTarget"],
        "upside": current["upside"], "rating": current["rating"], "currentPrice": current["currentPrice"],
    }
    # what analysis.json declares (warn only; the workbook is the parity truth)
    declared = (analysis.get("valuation") or {}).get("perShare", {}).get("dcf")
    if isinstance(declared, (int, float)) and not isinstance(declared, bool):
        dd = abs(declared - current["perShareDcf"])
        result["declaredDcfDiff"] = round(dd, 6)
        if dd > TOL_PARITY:
            warnings.append(f"analysis.json declares DCF {declared} but the replicated chain gives {current['perShareDcf']:.4f} (diff {dd:.4f})")

    # ---- parity gate
    parity_failed = False
    if not args.no_parity:
        wb = Path(args.workbook) if args.workbook else _find_workbook(run_dir, base.ticker)
        if wb is None and args.analysis and not args.workbook:
            msg = f"no workbook next to {analysis_path} (pass --no-parity for a pure sweep)"
            _step.log(SCRIPT, f"ERROR: {msg}")
            return _step.emit(SCRIPT, "failed", {}, [msg], [], time.time() - t0, exit_code=2)
        if args.workbook and not wb.exists():
            msg = f"workbook not found: {wb}"
            _step.log(SCRIPT, f"ERROR: {msg}")
            return _step.emit(SCRIPT, "failed", {}, [msg], [], time.time() - t0, exit_code=2)
        if wb is None:
            warnings.append("no workbook found for the parity gate; chain not tied to the model")
            result["parity"] = {"status": "skipped"}
        else:
            par = parity(base, run_dir, wb, Path(args.calc) if args.calc else None)
            result["parity"] = par
            parity_failed = par.get("status") != "pass"
            if "error" in par:
                _step.log(SCRIPT, f"ERROR: {par['error']}")
                return _step.emit(SCRIPT, "failed", {"parity": "error"}, [par["error"]], [], time.time() - t0, exit_code=2)
            counts["parity_max_diff"] = par["maxAbsDiff"]
            counts["parity_checks"] = len(par["rows"])
            if not args.quiet:
                _step.log(SCRIPT, f"{base.ticker}: workbook parity ({Path(par['workbook']).name}, engine {par.get('engine')})")
                _step.log(SCRIPT, "cell           meaning                      workbook  explore   diff      ok")
                for r in par["rows"]:
                    _step.log(SCRIPT, f"{r['cell']:<14} {r['label']:<28} {_fmt(r['workbook'], 4):>8}  {_fmt(r['explore'], 4):>8}  {_fmt(r['diff'], 4):>8}  {'yes' if r['ok'] else 'NO'}")
                _step.log(SCRIPT, f"largest per-share difference {par['maxAbsDiff']:.4f} vs tolerance {TOL_PARITY:.2f} -> {'PASS' if not parity_failed else 'FAIL'}")
    else:
        result["parity"] = {"status": "skipped"}

    # ---- grid
    if specs:
        try:
            rows = run_grid(base, specs)
        except BadInput as exc:
            _step.log(SCRIPT, f"ERROR: {exc}")
            return _step.emit(SCRIPT, "failed", counts, [str(exc)], [], time.time() - t0, exit_code=2)
        result["grid"] = rows
        counts["grid_points"] = len(rows)
        if not args.quiet:
            headers = [_short(k) for k, _ in specs] + ["WACC", "Bear", "Base DCF", "Target", "Upside", "Rating"]
            body = []
            for r in rows:
                cells = []
                for k, _ in specs:
                    v = r["set"][k]
                    cells.append(v if isinstance(v, list) else (f"{v:.4f}".rstrip("0").rstrip(".") if abs(v) < 1 else f"{v:g}"))
                body.append(cells + [f"{r['wacc'] * 100:.2f}%", _fmt(r["bear"]), _fmt(r["dcf"]), _fmt(r["target"]),
                                     _fmt(r["upside"], pct=True), r["rating"] or "n/a"])
            _step.log(SCRIPT, f"{base.ticker}: grid ({len(rows)} rows; price {current['currentPrice']:.2f}; driver values apply to all five forecast years)")
            _step.log(SCRIPT, _table(headers, body))
            if len({k for k, _ in specs}) > 1:
                result["grid_note"] = "grid columns are a cartesian product"
    else:
        result["grid"] = []

    # ---- solver
    if args.solve:
        try:
            canon = ".".join(resolve_key(args.solve))
            tv = args.solve_value if args.solve_value is not None else base.wacc_inputs["sharePrice"]
            if args.solve_target == "target":
                tv = args.solve_value if args.solve_value is not None else current["priceTarget"]
            sol = _solve_one(base, args.solve, tv, args.solve_target)
        except BadInput as exc:
            _step.log(SCRIPT, f"ERROR: {exc}")
            return _step.emit(SCRIPT, "failed", counts, [str(exc)], [], time.time() - t0, exit_code=2)
        result["solve"] = sol
        counts["solve_status"] = sol["status"]
        if sol["status"] == "solved":
            counts["solve_solution"] = round(sol["solution"], 6)
            if not args.quiet:
                what = "Base-case DCF per share" if args.solve_target == "base" else "probability-weighted target"
                _step.log(SCRIPT, f"{base.ticker}: solve {args.solve} so {what} = {tv:.2f} (now {sol['baseValue']:.4f} at base inputs)")
                if canon in ("terminal.exitMultiple",):
                    _step.log(SCRIPT, f"  {args.solve} = {sol['solution']:.4f}x  -> value {sol['checkValue']:.4f} (residual {sol['residual']:+.2e})")
                elif canon in ("drivers.revenueGrowth", "drivers.grossMargin", "drivers.sgaPctRev", "drivers.rndPctRev",
                               "drivers.otherOpexPctRev", "drivers.taxRate", "drivers.capexPctRev", "drivers.daPctRev",
                               "drivers.dso", "drivers.dio", "drivers.dpo"):
                    unit = " days" if canon in ("drivers.dso", "drivers.dio", "drivers.dpo") else " (uniform across all five forecast years)"
                    _step.log(SCRIPT, f"  {args.solve} = {sol['solution']:.6f}{unit}  -> value {sol['checkValue']:.4f} (residual {sol['residual']:+.2e})")
                else:
                    _step.log(SCRIPT, f"  {args.solve} = {sol['solution']:.6f}  -> value {sol['checkValue']:.4f} (residual {sol['residual']:+.2e})")
                if "weightedTargetAtSolution" in sol:
                    _step.log(SCRIPT, f"  weighted target at solution {sol['weightedTargetAtSolution']:.2f}, upside {sol['upsideAtSolution'] * 100:+.1f}%, rating {sol['ratingAtSolution'] or 'n/a'}")
        elif not args.quiet:
            _step.log(SCRIPT, f"{base.ticker}: solve {args.solve} -> no solution ({sol.get('note', 'value never crosses the target')})")

    if parity_failed:
        # A failed gate never writes outputs (docs/pipeline-contract.md section 5): no --json-out artifact.
        _step.log(SCRIPT, "GATE FAILED: explore.py does not reproduce the workbook within the tolerance; stop and treat the formula chain as suspect")
        return _step.emit(SCRIPT, "failed", counts, warnings + ["parity gate failed"], [], time.time() - t0)

    if args.json_out:
        outp = Path(args.json_out)
        _step.write_json(outp, result)
        artifacts = [str(outp)]
    else:
        artifacts = []

    if not args.quiet and not specs and not args.solve:
        c = result["current"]
        _step.log(SCRIPT, f"{base.ticker}: WACC {c['wacc'] * 100:.2f}% | DCF {c['dcfPerShare']:.2f} | Bear/Base/Bull {c['bear']:.2f}/{c['base']:.2f}/{c['bull']:.2f} | target {c['priceTarget']:.2f} | price {c['currentPrice']:.2f} | upside {c['upside'] * 100:+.1f}% | {c['rating'] or 'n/a'}")
    if args.solve and result.get("solve", {}).get("status") == "no_solution":
        sol = result["solve"]
        warnings.append(f"solver: no {args.solve} value in the explored domain makes the value equal {sol['targetValue']:.4f} "
                        f"(base {sol['baseValue']:.4f}); status no_solution")
    for w in warnings:
        _step.log(SCRIPT, f"WARN: {w}")

    return _step.emit(SCRIPT, "ok", counts, warnings, artifacts, time.time() - t0)


if __name__ == "__main__":
    raise SystemExit(main())
