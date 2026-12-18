#!/usr/bin/env python3
"""Recalculate an .xlsx model and dump cached values to JSON.

Openpyxl writes formulas without cached results. This script computes them:

  1. LibreOffice headless (preferred, full Excel compatibility). Writes
     <stem>.recalc.xlsx and <stem>.calc.json next to the workbook.
  2. Pure-Python `formulas` package fallback when LibreOffice is absent.
     Writes <stem>.calc.json only; the original xlsx is left untouched.
  3. If neither engine is available the result is an explicit skipped status
     (never silently passed off as recalculated).

Usage:
    python recalc.py model.xlsx [--calc-json PATH] [--timeout 240] [--json]
Exit codes: 0 recalculated or explicitly skipped, 2 recalc failed.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ERROR_PREFIXES = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!")


def _soffice_candidates() -> list[str]:
    names = ["soffice", "libreoffice"]
    if os.name == "nt":
        names += [r"C:\Program Files\LibreOffice\program\soffice.exe",
                  r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"]
    elif sys.platform == "darwin":
        names += ["/Applications/LibreOffice.app/Contents/MacOS/soffice"]
    found = []
    for n in names:
        p = shutil.which(n) if not (os.sep in n or (os.name == "nt" and ":" in n)) else (n if Path(n).exists() else None)
        if p and p not in found:
            found.append(p)
    return found


def _clean_value(v):
    while isinstance(v, (list, tuple)) and len(v) == 1:
        v = v[0]
    if hasattr(v, "tolist") and not isinstance(v, (str, bytes)):
        try:
            v = v.tolist()
            while isinstance(v, (list, tuple)) and len(v) == 1:
                v = v[0]
        except Exception:
            pass
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            v = v.item()
        except Exception:
            pass
    if isinstance(v, bool):
        return bool(v)
    if isinstance(v, (int, float)):
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return "#NUM!"
        return f
    if v is None:
        return None
    s = str(v)
    if s.startswith("="):
        return s
    return s


def _read_xlsx_values(path: Path) -> tuple[dict, list[str]]:
    """Read cached values from an xlsx that Excel/LibreOffice already calculated."""
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    values: dict[str, object] = {}
    errors: list[str] = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if c.value is None:
                    continue
                v = _clean_value(c.value)
                key = f"{ws.title}!{c.coordinate}"
                values[key] = v
                if isinstance(v, str) and any(v.startswith(p) for p in ERROR_PREFIXES):
                    errors.append(key)
    return values, errors


def _recalc_libreoffice(xlsx: Path, profile_timeout: int) -> dict | None:
    exe = next(iter(_soffice_candidates()), None)
    if not exe:
        return None
    start = time.time()
    tmp = Path(tempfile.mkdtemp(prefix="lorn_lo_"))
    outdir = tmp / "out"
    outdir.mkdir()
    src = tmp / xlsx.name
    shutil.copy2(xlsx, src)
    last_err = ""
    try:
        # Two attempts: default profile, then a private user profile inside the temp dir.
        for attempt in range(2):
            cmd = [exe, "--headless", "--norestore", "--convert-to", "xlsx", "--outdir", str(outdir), str(src)]
            if attempt == 1:
                prof = tmp / "profile"
                cmd.insert(1, f"-env:UserInstallation=file:///{prof.as_posix()}")
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=profile_timeout)
            except subprocess.TimeoutExpired:
                last_err = f"LibreOffice timed out after {profile_timeout}s"
                continue
            converted = outdir / xlsx.name
            if proc.returncode == 0 and converted.exists() and converted.stat().st_size > 0:
                values, errors = _read_xlsx_values(converted)
                if values:
                    recalc_path = xlsx.with_name(xlsx.stem + ".recalc.xlsx")
                    shutil.copy2(converted, recalc_path)
                    return {"engine": "libreoffice", "engine_path": exe, "recalculated": True, "status": "ok",
                            "recalc_xlsx": recalc_path.name, "values": values, "error_cells": errors,
                            "cell_count": len(values), "elapsed_seconds": round(time.time() - start, 1),
                            "note": "LibreOffice headless conversion; cached values copied from .recalc.xlsx."}
            last_err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[:500]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"engine": "libreoffice", "engine_path": exe, "recalculated": False, "status": "error",
            "error": last_err or "LibreOffice produced no output", "values": {}, "error_cells": [],
            "elapsed_seconds": round(time.time() - start, 1)}


def _recalc_formulas(xlsx: Path) -> dict:
    start = time.time()
    try:
        import formulas  # type: ignore
    except Exception as exc:
        return {"engine": "none", "recalculated": False, "status": "skipped",
                "reason": "LibreOffice not found and the optional 'formulas' package is not installed.",
                "detail": f"{type(exc).__name__}: {exc}", "values": {}, "error_cells": [], "elapsed_seconds": 0.0}
    try:
        sink = io.StringIO()
        with contextlib.redirect_stderr(sink), contextlib.redirect_stdout(sink):
            xl = formulas.ExcelModel().loads(str(xlsx)).finish()
            solution = xl.calculate()
        values: dict[str, object] = {}
        errors: list[str] = []
        pat = re.compile(r"^'\[(?P<book>[^\]]+)\](?P<sheet>[^']+)'!(?P<cell>[A-Z]{1,3}[0-9]+)$")
        for k, v in solution.items():
            m = pat.match(str(k))
            if not m:
                continue
            sheet = m.group("sheet").upper()
            # formulas upper-cases sheet names; restore workbook casing
            if sheet in ("IS", "BS", "CF", "DCF", "WACC", "WACC" if False else "WACC"):
                pass
            key_sheet = _SHEET_CANON.get(sheet, sheet.title())
            val = _clean_value(v.value)
            key = f"{key_sheet}!{m.group('cell')}"
            values[key] = val
            if isinstance(val, str) and any(val.startswith(p) for p in ERROR_PREFIXES):
                errors.append(key)
        return {"engine": "formulas", "engine_version": getattr(formulas, "__version__", "unknown"),
                "recalculated": True, "status": "ok", "values": values, "error_cells": errors,
                "cell_count": len(values), "elapsed_seconds": round(time.time() - start, 1),
                "warning": "Pure-Python engine. Excel/LibreOffice may differ on edge formulas; cross-check critical outputs."}
    except Exception as exc:
        return {"engine": "formulas", "recalculated": False, "status": "error",
                "error": f"{type(exc).__name__}: {exc}", "values": {}, "error_cells": [],
                "elapsed_seconds": round(time.time() - start, 1)}


_SHEET_CANON = {n.upper(): n for n in ["Cover", "Assumptions", "Revenue", "IS", "BS", "CF", "WACC", "DCF", "Comps", "Scenarios", "Checks", "Charts"]}


def recalc(xlsx: Path, calc_json: Path | None = None, timeout: int = 240, json_mode: bool = False) -> dict:
    xlsx = xlsx.resolve()
    calc_path = calc_json or xlsx.with_name(xlsx.stem + ".calc.json")
    result: dict
    lo = _recalc_libreoffice(xlsx, timeout)
    if lo is not None and lo.get("recalculated"):
        result = lo
    else:
        py = _recalc_formulas(xlsx)
        if py.get("recalculated"):
            if lo is not None and lo.get("error"):
                py["libreoffice_error"] = lo.get("error")
            result = py
        elif py.get("status") == "skipped" and (lo is None or lo.get("engine") is None):
            result = py
        elif lo is not None and lo.get("status") == "error":
            result = {"engine": "libreoffice", "recalculated": False, "status": "error", "error": lo.get("error"), "values": {}, "error_cells": []}
        else:
            result = py if py.get("status") == "error" else {
                "engine": "none", "recalculated": False, "status": "skipped",
                "reason": "No recalculation engine available.", "values": {}, "error_cells": []}
    result["xlsx"] = xlsx.name
    result["calc_json"] = calc_path.name
    result["recalculated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    calc_path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    result["calc_json"] = str(calc_path)
    return result


def load_calc(calc_json: Path) -> dict | None:
    try:
        return json.loads(Path(calc_json).read_text(encoding="utf-8"))
    except Exception:
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Recalculate a Lorn Equity Research model workbook.")
    ap.add_argument("xlsx", help="path to the .xlsx model")
    ap.add_argument("--calc-json", default=None, help="output path for calculation values (default: next to workbook)")
    ap.add_argument("--timeout", type=int, default=240, help="LibreOffice timeout in seconds")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    xlsx = Path(args.xlsx)
    if not xlsx.exists():
        print(f"recalc: workbook not found: {xlsx}", file=sys.stderr)
        return 2
    res = recalc(xlsx, Path(args.calc_json) if args.calc_json else None, args.timeout)
    summary = {k: res.get(k) for k in ("status", "engine", "recalculated", "cell_count", "error_cells", "elapsed_seconds", "reason", "error", "calc_json", "recalc_xlsx")}
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    else:
        if res.get("recalculated"):
            print(f"[recalc] {xlsx.name}: recalculated with {res.get('engine')} ({res.get('cell_count')} cells, {res.get('elapsed_seconds')}s, error cells: {len(res.get('error_cells', []))}) -> {res.get('calc_json')}")
        elif res.get("status") == "skipped":
            print(f"[recalc] {xlsx.name}: SKIPPED — {res.get('reason')}")
        else:
            print(f"[recalc] {xlsx.name}: FAILED — {res.get('error')}", file=sys.stderr)
    if res.get("status") == "error":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
