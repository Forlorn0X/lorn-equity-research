#!/usr/bin/env python3
"""Build the PNG chart pack for a Lorn Equity Research run.

Reads analysis.json plus the recalculated workbook values (<model>.calc.json) so
charts always match the model. Env var LORN_CALC_JSON overrides the calc path.

Usage:
    python build_charts.py analysis.json --out DIR [--calc-json PATH] [--currency USD]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

NAVY = "#1F4E79"
TEAL = "#2E86AB"
AMBER = "#E1A100"
RED = "#B23A48"
GREY = "#8A94A6"
LIGHT = "#D9E1F2"
INK = "#1B1F24"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": "#C9CED6", "axes.labelcolor": INK,
    "axes.titlesize": 13, "axes.titleweight": "bold", "axes.titlecolor": NAVY, "xtick.color": INK, "ytick.color": INK,
    "axes.spines.top": False, "axes.spines.right": False, "figure.facecolor": "white", "axes.facecolor": "white",
    "axes.grid": True, "grid.color": "#E6E9EF", "grid.linewidth": 0.8, "axes.axisbelow": True, "savefig.dpi": 160,
})


def _fmt_money(v, _pos=None):
    av = abs(v)
    if av >= 1000:
        return f"{v / 1000:,.1f}k"
    if av >= 10:
        return f"{v:,.0f}"
    return f"{v:,.1f}"


def _money(ax):
    ax.yaxis.set_major_formatter(FuncFormatter(_fmt_money))


def _pct(ax):
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, p: f"{v * 100:.0f}%"))


def _clean_labels(labels):
    return [str(x).replace("FY", "") for x in labels]


def _save(fig, path: Path, meta: dict):
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight", metadata={"Title": meta.get("title", ""), "Software": "Lorn Equity Research"})
    plt.close(fig)
    return {"file": path.name, "title": meta.get("title", ""), "description": meta.get("description", "")}


def _source_note(fig, text: str):
    fig.text(0.01, -0.02, text, fontsize=7.5, color=GREY, ha="left", va="top")


def build_charts(analysis: dict, out_dir: Path, calc: dict | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    co, h, val, run = analysis["company"], analysis["history"], analysis["valuation"], analysis["run"]
    cur = co["currency"]
    unit = co["units"]
    v = (calc or {}).get("values", {})
    periods, fy = h["periods"], h["forecastYears"]
    labels = _clean_labels(periods + fy)

    def cval(key, default=None):
        x = v.get(key)
        return x if isinstance(x, (int, float)) and not isinstance(x, bool) else default

    hist_inc = h["incomeStatement"]
    rev_h = hist_inc["revenue"]
    rev_f = [cval(f"IS!{c}6") for c in "FGHIJ"]
    have_calc = all(x is not None for x in rev_f)
    if not have_calc:
        rev_f = [None] * 5
    # fallback projection for labels only when workbook wasn't recalculated
    charts: list[dict] = []
    src = f"Source: Lorn model ({analysis['company']['ticker']}), run {run['date']}. {cur} {unit}. Synthetic or historical figures per analysis.json sources."

    # ---- 1 revenue trend ----
    fig, ax = plt.subplots(figsize=(7.6, 4.0))
    vals = rev_h + rev_f
    xs = range(len(vals))
    colors = [NAVY] * 3 + [TEAL] * 5
    bars = ax.bar([x for x in xs if vals[x] is not None], [x for x in vals if x is not None], color=[colors[i] for i, x in enumerate(vals) if x is not None], width=0.62)
    for i, b in enumerate(bars):
        val_i = [x for x in vals if x is not None][i]
        ax.annotate(_fmt_money(val_i), (b.get_x() + b.get_width() / 2, val_i), ha="center", va="bottom", fontsize=8.3, color=INK, xytext=(0, 2), textcoords="offset points")
    ax.set_xticks(list(xs))
    ax.set_xticklabels(labels)
    _money(ax)
    ax.set_title(f"Revenue trend — {co['ticker']}")
    ax.set_ylabel(f"{cur} {unit}")
    ax.legend(handles=[Patch(color=NAVY, label="Actual"), Patch(color=TEAL, label="Forecast (Base)")], loc="upper left", frameon=False)
    ax.set_ylim(0, max(x for x in vals if x is not None) * 1.18)
    _source_note(fig, src)
    charts.append(_save(fig, out_dir / "01_revenue_trend.png", {"title": "Revenue trend", "description": "Actual and Base-case forecast revenue by year."}))

    # ---- 2 margins ----
    def pct_hist(num): return [num[i] / rev_h[i] for i in range(3)]
    gm_h = [1 - h["incomeStatement"]["costOfRevenue"][i] / rev_h[i] for i in range(3)]
    gm_f = [cval(f"Revenue!{c}17") for c in "FGHIJ"]
    ebit_series, net_series = [], []
    for i in range(3):
        inc = hist_inc
        ebit = rev_h[i] - inc["costOfRevenue"][i] - inc["sga"][i] - inc["rnd"][i] - inc["otherOpex"][i]
        ebit_series.append(ebit)
        ni = ebit - inc["interestExpense"][i] + inc["interestIncome"][i] + inc["otherIncome"][i] - inc["tax"][i]
        net_series.append(ni)
    ebit_f = [(cval(f"IS!{c}13") / cval(f"IS!{c}6")) if cval(f"IS!{c}13") is not None and cval(f"IS!{c}6") else None for c in "FGHIJ"]
    net_f = [cval(f"IS!{c}20") for c in "FGHIJ"]
    fig, ax = plt.subplots(figsize=(7.6, 4.0))
    series = [("Gross margin", gm_h + gm_f, NAVY), ("EBIT margin", pct_hist(ebit_series) + ebit_f, TEAL), ("Net income margin", pct_hist(net_series) + net_f, AMBER)]
    xs = list(range(8))
    for name, s, col in series:
        pts = [(x, y) for x, y in zip(xs, s) if y is not None]
        ax.plot([p[0] for p in pts], [p[1] for p in pts], marker="o", markersize=4, linewidth=2, color=col, label=name)
    ax.axvline(2.5, color=GREY, linestyle="--", linewidth=1)
    ax.text(2.45, ax.get_ylim()[1], " forecast →", va="top", ha="right", fontsize=8, color=GREY)
    ax.set_xticks(xs)
    ax.set_xticklabels(labels)
    _pct(ax)
    ax.set_title(f"Margin trend — {co['ticker']}")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda x, p: f"{x * 100:.0f}%"))
    ax.legend(loc="lower left", frameon=False, ncol=3, fontsize=8.5)
    _source_note(fig, src)
    charts.append(_save(fig, out_dir / "02_margin_trend.png", {"title": "Margin trend", "description": "Gross, EBIT and net income margins, actual and forecast."}))

    # ---- 3 unlevered FCF ----
    fcf = [cval(f"DCF!{c}11") for c in "FGHIJ"]
    fig, ax = plt.subplots(figsize=(7.6, 4.0))
    if all(x is not None for x in fcf):
        cols = [TEAL if x >= 0 else RED for x in fcf]
        bars = ax.bar(range(5), fcf, color=cols, width=0.58)
        for b, x in zip(bars, fcf):
            ax.annotate(_fmt_money(x), (b.get_x() + b.get_width() / 2, x), ha="center", va="bottom" if x >= 0 else "top", fontsize=8.3, color=INK, xytext=(0, 2 if x >= 0 else -2), textcoords="offset points")
        ax.set_xticks(range(5)); ax.set_xticklabels(_clean_labels(fy)); _money(ax)
        ax.axhline(0, color=INK, linewidth=0.8)
        ax.set_title(f"Unlevered free cash flow — {co['ticker']}")
        ax.set_ylabel(f"{cur} {unit}")
        ax.margins(y=0.18)
    else:
        ax.text(0.5, 0.5, "Recalculated model values unavailable.\nRun recalc.py to populate this chart.", ha="center", va="center", color=GREY, transform=ax.transAxes)
        ax.set_axis_off()
    _source_note(fig, src)
    charts.append(_save(fig, out_dir / "03_unlevered_fcf.png", {"title": "Unlevered free cash flow", "description": "Base-case unlevered FCF over the forecast horizon."}))

    # ---- 4 scenario valuation ----
    sc = val.get("scenarios") or []
    names = [s["name"] for s in sc]
    svals = [cval(f"Scenarios!C{r}", s.get("value")) for r, s in zip((68, 69, 70), sc)]
    target = cval("Scenarios!B72", val.get("priceTarget"))
    price = cval("WACC!C13", val.get("currentPrice"))
    fig, ax = plt.subplots(figsize=(7.6, 4.0))
    sc_cols = [RED, NAVY, TEAL]
    bars = ax.bar(names, svals, color=sc_cols, width=0.55)
    for b, x in zip(bars, svals):
        ax.annotate(f"{cur} {x:,.2f}", (b.get_x() + b.get_width() / 2, x), ha="center", va="bottom", fontsize=9.5, color=INK, xytext=(0, 3), textcoords="offset points", fontweight="bold")
    # Current and target are named in a legend under the axes, never inside the
    # bars: a label placed in the plotting area can collide with a bar label
    # whenever the values are close (the NVDA Bear bar is near the current price).
    handles = []
    if target is not None:
        ax.axhline(target, color=AMBER, linewidth=2, linestyle="-")
        handles.append(Line2D([0], [0], color=AMBER, linewidth=2, label=f"Target {cur} {target:,.2f}"))
    if price is not None:
        ax.axhline(price, color=GREY, linewidth=1.3, linestyle="--")
        handles.append(Line2D([0], [0], color=GREY, linewidth=1.3, linestyle="--", label=f"Current {cur} {price:,.2f}"))
    ax.set_ylim(0, max(svals + [target or 0, price or 0]) * 1.18)
    ax.set_ylabel(f"{cur} per share")
    ax.set_title(f"Scenario value per share — {co['ticker']} ({val.get('rating', '')})")
    if handles:
        ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.10), ncol=len(handles), frameon=False, fontsize=9)
    _source_note(fig, src + " Scenario probabilities: " + ", ".join(f"{s['name']} {s['probability']:.0%}" for s in sc))
    charts.append(_save(fig, out_dir / "04_scenario_valuation.png", {"title": "Scenario valuation", "description": "Bear / Base / Bull per-share values, probability-weighted target and current price."}))

    # ---- 5 comps EV/EBITDA ----
    peers = analysis.get("peers") or []
    comp_names = [f"{co['ticker']} (target)"] + [p["ticker"] for p in peers]
    target_mult = cval("Comps!P6")
    if target_mult is None:
        inc0, bs0 = hist_inc, h["balanceSheet"]
        ebitda = rev_h[-1] - inc0["costOfRevenue"][-1] - inc0["sga"][-1] - inc0["rnd"][-1] - inc0["otherOpex"][-1] + h["cashFlow"]["dna"][-1]
        target_ev = (cval("WACC!C15") or 0) + (cval("WACC!C18") or 0)
        target_mult = target_ev / ebitda if ebitda and target_ev else None
    peer_mults = []
    for i, p in enumerate(peers):
        pv = cval(f"Comps!P{7 + i}")
        if pv is None:
            pv = (p["price"] * p["shares"] + p["netDebt"]) / p["ebitda"]
        peer_mults.append(pv)
    median = sorted(peer_mults)[len(peer_mults) // 2] if peer_mults else None
    if len(peer_mults) % 2 == 0 and peer_mults:
        ms = sorted(peer_mults); median = (ms[len(ms) // 2 - 1] + ms[len(ms) // 2]) / 2
    fig, ax = plt.subplots(figsize=(7.6, 4.0))
    if target_mult is None:
        ax.text(0.5, 0.5, "Target EV/EBITDA unavailable\n(no recalculated workbook and no EBITDA)", ha="center", va="center", transform=ax.transAxes, fontsize=9.5, color="#5b6472")
        ax.set_axis_off()
    vals = ([target_mult] if target_mult is not None else []) + peer_mults
    cols = [AMBER] + [TEAL] * len(peer_mults)
    bars = ax.bar(comp_names[:len(vals)], vals, color=cols, width=0.58)
    for b, x in zip(bars, vals):
        ax.annotate(f"{x:,.1f}x", (b.get_x() + b.get_width() / 2, x), ha="center", va="bottom", fontsize=8.5, color=INK, xytext=(0, 2), textcoords="offset points")
    if median is not None:
        ax.axhline(median, color=NAVY, linestyle="--", linewidth=1.2)
        ax.text(len(vals) - 0.45, median, f"Peer median {median:,.1f}x", ha="right", va="bottom", fontsize=8.6, color=NAVY, fontweight="bold")
    ax.set_ylim(0, max(vals) * 1.2 if vals else 1)
    ax.set_ylabel("EV / EBITDA (x, latest actual)")
    ax.set_title(f"EV/EBITDA: {co['ticker']} vs peers")
    _source_note(fig, f"Source: analysis.json peers[] (sources: {', '.join(sorted({p.get('source', '') for p in peers}))}); target per workbook Comps tab. Market data as of {run['date']}.")
    charts.append(_save(fig, out_dir / "05_comps_ev_ebitda.png", {"title": "Peer EV/EBITDA", "description": "Target multiple versus peer-set multiples and median."}))

    # ---- 6 DCF sensitivity heatmap (grid 1: WACC x g) ----
    fig, ax = plt.subplots(figsize=(7.6, 4.3))
    g_vals = [[cval(f"DCF!{col}34") for col in "CDEFG"]][0]
    w_vals = [cval(f"DCF!B{r}") or cval(f"DCF!C{r}") for r in range(35, 40)]
    grid = [[cval(f"DCF!{col}{r}") for col in "CDEFG"] for r in range(35, 40)]
    ok = all(x is not None for row in grid for x in row)
    if ok:
        import matplotlib.colors as mcolors
        cmap = mcolors.LinearSegmentedColormap.from_list("lorn", ["#F4D6D9", "#FFF3D6", "#D7E8F4", "#B7D7EE", "#1F4E79"])
        focus = grid[2][2]
        arr = [[(x - min(min(r) for r in grid)) / ((max(max(r) for r in grid) - min(min(r) for r in grid)) or 1) for x in row] for row in grid]
        ax.imshow(arr, cmap=cmap, aspect="auto", origin="upper")
        lo, hi = min(min(r) for r in grid), max(max(r) for r in grid)
        for i in range(5):
            for j in range(5):
                x = (grid[i][j] - lo) / ((hi - lo) or 1)
                color = "white" if x > 0.62 else INK
                heavy = "bold" if (i == 2 and j == 2) else "normal"
                ax.text(j, i, f"{cur} {grid[i][j]:,.2f}", ha="center", va="center", fontsize=9.2, color=color, fontweight=heavy)
        ax.set_xticks(range(5)); ax.set_xticklabels([f"{g * 100:.2f}%" if g is not None else "" for g in g_vals])
        ax.set_yticks(range(5)); ax.set_yticklabels([f"{w * 100:.2f}%" if w is not None else "" for w in w_vals])
        ax.set_xlabel("Terminal growth rate (g)")
        ax.set_ylabel("WACC")
        ax.grid(False)
        ax.set_title(f"DCF sensitivity — value per share ({co['ticker']})")
        _source_note(fig, src + f" Base case centre: WACC {w_vals[2] * 100:.2f}%, g {g_vals[2] * 100:.2f}% → {cur} {focus:,.2f}. Other terminal inputs held at base.")
    else:
        ax.text(0.5, 0.5, "Recalculated sensitivity grid unavailable.\nRun recalc.py.", ha="center", va="center", color=GREY, transform=ax.transAxes)
        ax.set_axis_off()
    charts.append(_save(fig, out_dir / "06_dcf_sensitivity.png", {"title": "DCF sensitivity (WACC x g)", "description": "Implied value per share across WACC and terminal growth, blended terminal value held at base exit multiple."}))

    # ---- 7 valuation football field ----
    comps_ps = cval("Comps!F30", val.get("perShare", {}).get("comps"))
    fig, ax = plt.subplots(figsize=(7.6, 3.6))
    rows = []
    if all(x is not None for x in svals):
        rows.append(("DCF scenarios (Bear–Bull)", min(svals), max(svals), TEAL))
        rows.append(("DCF Base case", svals[1], svals[1], NAVY))
    if comps_ps is not None:
        rows.append(("Peer-multiple cross-check", comps_ps, comps_ps, AMBER))
    if target is not None:
        rows.append(("Probability-weighted target", target, target, INK))
    if rows:
        ylabels = [r[0] for r in rows][::-1]
        for i, (lab, lo, hi, col) in enumerate(rows[::-1]):
            if hi - lo < 1e-9:
                ax.plot([lo], [i], marker="D", markersize=9, color=col, linestyle="none")
            else:
                ax.plot([lo, hi], [i, i], linewidth=8, color=col, solid_capstyle="round", alpha=0.9)
                ax.plot([lo, hi], [i, i], marker="|", markersize=12, color=col, linestyle="none")
            ax.text(hi, i + 0.22, f" {cur} {hi:,.2f}" if hi - lo > 1e-9 else "", fontsize=8.3, color=INK, va="bottom")
            if hi - lo > 1e-9:
                ax.text(lo, i - 0.24, f"{cur} {lo:,.2f} ", fontsize=8.3, color=INK, va="top", ha="right")
        if price is not None:
            ax.axvline(price, color=GREY, linestyle="--", linewidth=1.3)
            ax.annotate(f"Current {cur} {price:,.2f}", xy=(price, -0.55), xycoords=("data", "data"),
                        xytext=(0, -14), textcoords="offset points", ha="center", va="top",
                        color="#5b6472", fontsize=8.4,
                        bbox={"boxstyle": "round,pad=0.25", "fc": "white", "ec": "none", "alpha": 0.9})
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels(ylabels if rows else [])
    ax.set_xlabel(f"{cur} per share")
    ax.set_title(f"Valuation summary — {co['ticker']}")
    ax.grid(axis="y", visible=False)
    _source_note(fig, src)
    charts.append(_save(fig, out_dir / "07_valuation_football_field.png", {"title": "Valuation summary", "description": "Scenario range, Base case, peer cross-check and probability-weighted target against current price."}))

    manifest = {"ticker": co["ticker"], "runDate": run["date"], "currency": cur, "units": unit, "charts": charts,
                "sourceNote": src, "usesCalculatedWorkbook": bool(v)}
    (out_dir / "index.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def _guess_calc(analysis_path: Path) -> Path | None:
    env = os.environ.get("LORN_CALC_JSON")
    if env and Path(env).exists():
        return Path(env)
    stem = analysis_path.stem
    folder = analysis_path.parent
    for cand in sorted(folder.glob("*.calc.json")):
        return cand
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the Lorn Equity Research PNG chart pack.")
    ap.add_argument("analysis", help="path to analysis.json")
    ap.add_argument("--out", default=None, help="chart output directory (default: <analysis dir>/charts)")
    ap.add_argument("--calc-json", default=None, help="path to recalculated values JSON")
    args = ap.parse_args(argv)
    apath = Path(args.analysis)
    analysis = json.loads(apath.read_text(encoding="utf-8"))
    out_dir = Path(args.out) if args.out else apath.parent / "charts"
    cj = Path(args.calc_json) if args.calc_json else _guess_calc(apath)
    calc = None
    if cj and cj.exists():
        calc = json.loads(cj.read_text(encoding="utf-8"))
        if calc.get("status") != "ok" or not calc.get("values"):
            calc = None
    manifest = build_charts(analysis, out_dir, calc)
    print(json.dumps({"chartsDir": str(out_dir), "count": len(manifest["charts"]), "files": [c["file"] for c in manifest["charts"]]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
