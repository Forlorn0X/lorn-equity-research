#!/usr/bin/env python3
"""Check a Lorn Equity Research output bundle for completeness and consistency.

The bundle seal (``bundle_manifest.json``) is the freshness gate: it records a
source fingerprint (analysis.json + recalculated values + generator files) and
the SHA-256 of every deliverable. A missing seal, a changed source, a changed or
extra file is a Critical finding. ``pipeline.py docs RUN_DIR`` writes the seal;
standalone chart/PDF scripts do not, so an unsealed bundle fails.
Standalone drafting is still possible: build the charts and PDFs by hand, then
seal the finished bundle with ``pipeline.py docs`` before checking it.

Usage:
    python check_outputs.py RUN_DIR [--analysis PATH] [--json]
Exit codes: 0 pass (warnings allowed), 1 critical failure.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _step  # noqa: E402

REPAIR = "python scripts/pipeline.py docs <RUN_DIR>"

BANNED = [
    "robust", "seamless", "unlock", "game-changer", "game changer", "skyrocket", "guaranteed", "guarantee",
    "explosive", "deep dive", "holistic", "synergy", "cutting-edge", "world-class", "best-in-class", "paradigm",
    "transformative", "revolutionary", "disruptive", "dominant", "unprecedented", "torrid", "blistering",
    "crushing", "soar", "plummet", "meltdown", "euphoria", "frenzy", "must-own", "no-brainer", "hidden gem",
    "tenbagger", "multibagger", "moonshot", "runaway", "can't miss", "sure thing", "easy money", "pound the table",
    "shoot the lights out", "to the moon",
]
PLACEHOLDERS = ["{{", "}}", "TODO", "TBD", "lorem ipsum", "[insert", "XXX", "<placeholder>"]
REQUIRED_SECTIONS = {
    "detailed": ["executive summary", "investment thesis", "valuation", "risks", "sources", "not investment advice"],
    "brief": ["one-paragraph", "why", "scenario", "what could go wrong", "not investment advice"],
    "digest": ["filing identity", "financial statements", "accounting policies", "red flags", "gap"],
    "update": ["what changed", "valuation bridge", "sources and gaps", "not investment advice"],
}


def _kind(name: str) -> str | None:
    low = name.lower()
    if "detailed_report" in low:
        return "detailed"
    if "plain_brief" in low:
        return "brief"
    if "filing_digest" in low:
        return "digest"
    if "_update_" in low:
        return "update"
    return None


def check(run_dir: Path, analysis_path: Path | None = None) -> dict:
    findings: list[dict] = []

    def add(sev, area, msg, path=""):
        findings.append({"severity": sev, "area": area, "message": msg, "path": str(path)})

    run_dir = run_dir.resolve()
    if not run_dir.is_dir():
        add("Critical", "files", f"Run directory not found: {run_dir}")
        return _finish(findings, None)
    apath = Path(analysis_path) if analysis_path else run_dir / "analysis.json"
    analysis = None
    if not apath.exists():
        add("Critical", "files", "analysis.json is missing", apath)
    else:
        try:
            analysis = json.loads(apath.read_text(encoding="utf-8"))
        except Exception as exc:
            add("Critical", "analysis", f"analysis.json is not valid JSON: {exc}", apath)
    if analysis:
        for field, label in ((("company", "ticker"), "company.ticker"), (("company", "name"), "company.name"),
                             (("company", "exchange"), "company.exchange"), (("run", "date"), "run.date"),
                             (("valuation", "priceTarget"), "valuation.priceTarget"), (("valuation", "rating"), "valuation.rating"),
                             (("valuation", "scenarios"), "valuation.scenarios"), (("history", "periods"), "history.periods"),
                             (("sources",), "sources"), (("gaps",), "gaps")):
            cur = analysis
            ok = True
            for key in field:
                if not isinstance(cur, dict) or key not in cur or cur[key] in (None, "", []):
                    ok = False
                    break
                cur = cur[key]
            if not ok:
                add("Critical", "analysis", f"analysis.json is missing {label}", apath)
        if analysis.get("run", {}).get("language") not in ("en", None):
            add("Warning", "analysis", f"run.language is {analysis['run'].get('language')!r}; deliverables must be in English")
        if len((analysis.get("valuation") or {}).get("scenarios") or []) != 3:
            add("Warning", "analysis", "valuation.scenarios should contain Bear, Base and Bull")
        src_ids = [s.get("id") for s in (analysis.get("sources") or []) if isinstance(s, dict)]
        if len(src_ids) != len(set(src_ids)):
            add("Warning", "analysis", "source ids are not unique")
        ticker = analysis.get("company", {}).get("ticker", "")
        date = analysis.get("run", {}).get("date", "")
        if ticker and not re.fullmatch(r"[A-Z0-9.\-]{1,12}", str(ticker)):
            add("Warning", "analysis", f"ticker {ticker!r} is not a clean exchange ticker")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(date or "")):
            add("Critical", "analysis", f"run.date must be YYYY-MM-DD, found {date!r}")
    else:
        ticker = date = ""

    required = {
        "analysis.json": "analysis",
        "detailed": f"Lorn_{ticker}_Detailed_Report_{date}.md",
        "brief": f"Lorn_{ticker}_Plain_Brief_{date}.md",
        "digest": f"Lorn_{ticker}_Filing_Digest_{date}.md",
    }
    # Match by pattern so a date override in the filename does not fail the run.
    files = list(run_dir.iterdir())
    def find(pattern: str) -> Path | None:
        return next((p for p in files if p.is_file() and re.fullmatch(pattern, p.name)), None)

    model = find(rf"Lorn_{re.escape(ticker)}_Model_\d{{8}}\.xlsx")
    detailed_md = find(rf"Lorn_{re.escape(ticker)}_Detailed_Report_\d{{4}}-\d{{2}}-\d{{2}}\.md")
    brief_md = find(rf"Lorn_{re.escape(ticker)}_Plain_Brief_\d{{4}}-\d{{2}}-\d{{2}}\.md")
    digest_md = find(rf"Lorn_{re.escape(ticker)}_Filing_Digest_\d{{4}}-\d{{2}}-\d{{2}}\.md")
    update_md = find(rf"Lorn_{re.escape(ticker)}_Update_\d{{4}}-\d{{2}}-\d{{2}}\.md")
    for label, p in (("model workbook", model), ("detailed report Markdown", detailed_md), ("plain brief Markdown", brief_md), ("filing digest Markdown", digest_md)):
        if p is None:
            add("Critical", "files", f"Required {label} not found (pattern Lorn_{ticker}_...)")
    calc = None
    if model:
        calc_path = model.with_name(model.stem + ".calc.json")
        if not calc_path.exists():
            add("Critical", "model", "No .calc.json next to the workbook; run scripts/recalc.py and scripts/validate_model.py")
        else:
            try:
                calc = json.loads(calc_path.read_text(encoding="utf-8"))
                if calc.get("status") != "ok" or not calc.get("recalculated") or not calc.get("values"):
                    add("Critical", "model", f"Workbook was not recalculated (status {calc.get('status')!r}); values are unverified")
                if calc.get("error_cells"):
                    add("Critical", "model", f"Recalculated workbook has {len(calc['error_cells'])} error cells")
            except Exception as exc:
                calc = None
                add("Critical", "model", f"calc JSON unreadable: {exc}")
    docs = [("detailed", detailed_md), ("brief", brief_md), ("digest", digest_md), ("update", update_md)]
    texts: dict[str, str] = {}
    for kind, p in docs:
        if p is None:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        texts[kind] = text
        low = text.lower()
        for section in REQUIRED_SECTIONS[kind]:
            if section not in low:
                add("Critical", "content", f"{p.name}: required section/content {section!r} is missing", p)
        for token in PLACEHOLDERS:
            if token.lower() in low:
                add("Critical", "content", f"{p.name}: placeholder {token!r} left in the document", p)
        if len(text) < (700 if kind == "brief" else 1500):
            add("Warning", "content", f"{p.name}: document looks short ({len(text)} characters)", p)
        for phrase in BANNED:
            for m in re.finditer(rf"\b{re.escape(phrase)}\b", low):
                ctx = low[max(0, m.start() - 40):m.end() + 40].replace("\n", " ")
                if phrase == "leverage" and "operating leverage" in ctx:
                    continue
                add("Warning", "tone", f"{p.name}: promotional phrase {phrase!r} found: …{ctx}…", p)
                break
        pdf = p.with_suffix(".pdf")
        if not pdf.exists():
            add("Critical", "files", f"PDF missing for {p.name}", pdf)
        else:
            head = pdf.read_bytes()[:5]
            if head != b"%PDF-":
                add("Critical", "files", f"{pdf.name} is not a valid PDF (magic bytes {head!r})", pdf)
            elif pdf.stat().st_size < 5000:
                add("Warning", "files", f"{pdf.name} is unusually small ({pdf.stat().st_size} bytes)", pdf)
    # Valuation traceability in the detailed report and brief
    if analysis:
        v = analysis.get("valuation") or {}
        if not isinstance(v, dict):
            add("Critical", "analysis", f"valuation must be an object, found {type(v).__name__}", run_dir)
            v = {}
        target = v.get("priceTarget")
        rating = str(v.get("rating", ""))
        price = v.get("currentPrice")
        dcf = (v.get("perShare") or {}).get("dcf")
        for kind in ("detailed", "brief"):
            text = texts.get(kind, "")
            if not text:
                continue
            if target is not None and f"{target:,.2f}" not in text:
                add("Critical", "traceability", f"{kind}: price target {target:,.2f} does not appear", run_dir)
            if rating and re.search(rf"(?<![A-Za-z]){re.escape(rating)}(?![A-Za-z])", text, flags=re.I) is None:
                # whole word only: "buyback" must not satisfy a BUY rating traceability check
                add("Critical", "traceability", f"{kind}: rating {rating!r} does not appear", run_dir)
            if price is not None and f"{price:,.2f}" not in text:
                add("Warning", "traceability", f"{kind}: current price {price:,.2f} does not appear verbatim", run_dir)
            if dcf is not None and f"{dcf:,.2f}" not in text:
                add("Warning", "traceability", f"{kind}: DCF value {dcf:,.2f} does not appear verbatim", run_dir)
    # charts and sources
    charts_dir = run_dir / "charts"
    if not charts_dir.is_dir():
        add("Critical", "charts", "charts/ folder is missing")
    else:
        pngs = sorted(charts_dir.glob("*.png"))
        for name in _step.EXPECTED_CHARTS:
            if not (charts_dir / name).exists():
                add("Critical", "charts", f"expected chart {name} is missing", charts_dir / name)
        for p in pngs:
            if p.stat().st_size < 4000:
                add("Warning", "charts", f"{p.name} is suspiciously small ({p.stat().st_size} bytes)", p)
        idx = charts_dir / "index.json"
        if not idx.exists():
            add("Critical", "charts", "charts/index.json manifest is missing", charts_dir)
        else:
            try:
                iman = json.loads(idx.read_text(encoding="utf-8"))
                if iman.get("usesCalculatedWorkbook") is not True:
                    add("Critical", "charts", "charts/index.json says calculations were unavailable (usesCalculatedWorkbook is not true); run recalc.py, then pipeline.py docs", idx)
            except Exception as exc:
                add("Critical", "charts", f"charts/index.json is unreadable: {exc}", idx)
    sources_dir = run_dir / "sources"
    if not sources_dir.is_dir() or not any(sources_dir.iterdir()):
        add("Warning", "sources", "sources/ folder is missing or empty; provenance copies are expected")
    if analysis:
        missing_cites = [s.get("id") for s in (analysis.get("sources") or []) if not s.get("locator")]
        if missing_cites:
            add("Warning", "sources", f"sources without a locator: {', '.join(map(str, missing_cites))}")
    _check_seal(run_dir, analysis, calc, add)
    return _finish(findings, analysis)


def _check_seal(run_dir: Path, analysis: dict | None, calc: dict | None, add) -> None:
    """Verify the bundle seal and every deliverable it lists (Critical on any mismatch)."""
    seal, err = _step.load_manifest(run_dir)
    if seal is None:
        add("Critical", "seal", f"{err}; the bundle is unsealed. Repair: {REPAIR}", run_dir / _step.SEAL_NAME)
        return
    if analysis:
        current = _step.source_fingerprint(analysis, calc)
        if current != seal.get("sourceFingerprint"):
            add("Critical", "seal", f"the source fingerprint changed since the bundle was sealed (analysis.json, recalculated values or a generator script changed); the outputs are stale. Repair: {REPAIR}", run_dir / _step.SEAL_NAME)
    files = seal.get("files") or {}
    for rel, meta in sorted(files.items()):
        p = run_dir / rel
        if not p.is_file():
            add("Critical", "seal", f"sealed file {rel} is missing. Repair: {REPAIR}", p)
            continue
        digest = _step.sha256_sealed(p)
        if digest != (meta or {}).get("sha256"):
            add("Critical", "seal", f"{rel} changed after sealing (SHA-256 mismatch: stale or edited). Repair: {REPAIR}", p)
    sealed = set(files)
    for rel in _step.seal_files(run_dir):
        if rel.as_posix() not in sealed:
            add("Critical", "seal", f"unsealed deliverable {rel.as_posix()} exists; it is not covered by the seal. Repair: {REPAIR}", run_dir / rel)


def _finish(findings, analysis) -> dict:
    counts = {"Critical": 0, "Warning": 0, "Info": 0}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    return {"status": "pass" if counts["Critical"] == 0 else "fail", **{k.lower(): v for k, v in counts.items()},
            "findings": findings, "ticker": (analysis or {}).get("company", {}).get("ticker")}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check a Lorn Equity Research output bundle.")
    ap.add_argument("run_dir")
    ap.add_argument("--analysis", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    res = check(Path(args.run_dir), Path(args.analysis) if args.analysis else None)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"[check] {res['status'].upper()}: {res['critical']} critical, {res['warning']} warnings, {res['info']} info")
        for f in res["findings"]:
            print(f"  [{f['severity']}] {f['area']}: {f['message']}")
    return 0 if res["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
