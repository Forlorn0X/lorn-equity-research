#!/usr/bin/env python3
"""One-call environment and capability check for a Lorn Equity Research run.

Reports what this machine can do before a run starts, so missing libraries are
found once instead of one by one during the run:

  * Python version and the packages pinned in ``requirements.txt`` (presence and
    installed version),
  * LibreOffice (headless recalculation; ``formulas`` is the fallback),
  * a Chromium-based browser for PDF rendering (Chrome, Edge or ``LORN_BROWSER``),
  * OCR support for scanned PDFs (``rapidocr_onnxruntime``).

**Report only by default.**  Nothing is installed and nothing outside the run
folder is written unless ``--install`` is passed.  With ``--install`` the script
runs ``python -m pip install -r requirements.txt`` and then re-checks.

With ``--run DIR`` the folder layout is prepared (``DIR/``, ``DIR/sources/``,
``DIR/.lorn/``) and the report is saved to ``DIR/.lorn/env.json`` (disposable).

Usage:
    python scripts/bootstrap.py [--run DIR] [--install] [--requirements PATH]
        [--env-json PATH] [--no-ocr-import]

Exit codes (docs/pipeline-contract.md):
    0 ok        every required package is importable; optional gaps are warnings
    2 bad input (e.g. --run points at a file, requirements file missing)
    4 partial   at least one required package is missing (gap named; try --install)
                or pip install failed
"""
from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import _step  # noqa: E402

SCRIPT = "bootstrap"
REQUIREMENTS = HERE.parent / "requirements.txt"

#: requirements name (normalised) -> import package used to test presence
IMPORT_NAMES = {
    "openpyxl": "openpyxl",
    "pymupdf": "pymupdf",
    "pdfplumber": "pdfplumber",
    "matplotlib": "matplotlib",
    "markdown": "markdown",
    "pillow": "PIL",
    "formulas": "formulas",
    "rapidocr-onnxruntime": "rapidocr_onnxruntime",
    "rapidocr_onnxruntime": "rapidocr_onnxruntime",
    "pymupdf4llm": "pymupdf4llm",
    "pytest": "pytest",
    "pyyaml": "yaml",
    "requests": "requests",
    "lxml": "lxml",
}


class BadInput(ValueError):
    """Unusable flag or run folder (exit 2)."""


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip()).lower()


def _module_for(dist_name: str) -> str:
    n = _norm(dist_name)
    if n in IMPORT_NAMES:
        return IMPORT_NAMES[n]
    return n.replace("-", "_")


def parse_requirements(path: Path) -> list[dict]:
    """Read ``name[extras]op version`` lines from requirements.txt (comments and blanks skipped)."""
    out: list[dict] = []
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._\-]*)(\[[^\]]+\])?\s*(.*)$", line)
        if not m:
            continue
        out.append({"name": m.group(1), "spec": m.group(3).strip() or "any", "line": line})
    return out


def _version(dist_name: str) -> str | None:
    try:
        return importlib.metadata.version(dist_name)
    except importlib.metadata.PackageNotFoundError:
        return None
    except Exception:
        return None


def _dist_for_module(module: str) -> str:
    """Best-effort distribution name for an import package (differs for Pillow / PyMuPDF)."""
    special = {"PIL": "pillow", "pymupdf": "PyMuPDF", "fitz": "PyMuPDF", "markdown": "Markdown", "yaml": "PyYAML"}
    if module in special:
        return special[module]
    return module


def check_package(req: dict) -> dict:
    """Presence + installed version of one requirement, without importing heavy modules."""
    module = _module_for(req["name"])
    try:
        spec = importlib.util.find_spec(module)
    except (ImportError, ValueError):
        spec = None
    if spec is None and module == "pymupdf":
        # older PyMuPDF installs only expose the ``fitz`` import name
        try:
            spec = importlib.util.find_spec("fitz")
        except (ImportError, ValueError):
            spec = None
    version = _version(req["name"]) or _version(_dist_for_module(module))
    # a dist can be installed without its import succeeding (broken binary); report importable separately
    return {"name": req["name"], "module": module, "spec": req["spec"], "required": True,
            "importable": spec is not None, "installed": version}


def _import_error(module: str) -> str | None:
    """Import ``module`` in a child process and return the error text, or None when it imports.

    A child process is used so a broken optional package (or one that prints on import)
    cannot pollute this process or crash the report.
    """
    code = f"import importlib, sys\ntry:\n    importlib.import_module({module!r})\nexcept BaseException as exc:\n    print(type(exc).__name__ + ': ' + str(exc)[:300])\n    sys.exit(1)\n"
    try:
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"{type(exc).__name__}: {exc}"
    if proc.returncode == 0:
        return None
    return ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines()[-1] if ((proc.stdout or "") + (proc.stderr or "")).strip() else f"import exited {proc.returncode}"


def find_libreoffice() -> str | None:
    """Locate ``soffice`` the same way recalc.py does, plus the usual install folders."""
    for exe in ("soffice", "soffice.exe", "libreoffice"):
        found = shutil.which(exe)
        if found:
            return found
    env = os.environ.get("LORN_SOFFICE") or os.environ.get("SOFFICE")
    if env and Path(env).exists():
        return env
    cands = [
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/usr/bin/soffice", "/usr/local/bin/soffice", "/opt/libreoffice/program/soffice",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    ]
    for c in cands:
        if Path(c).exists():
            return c
    try:  # reuse recalc.py's own candidate list when it is importable (stdlib-only at the top)
        import recalc  # type: ignore

        probe = getattr(recalc, "_soffice_candidates", None)
        if callable(probe):
            found = next(iter(probe()), None)
            if found:
                return str(found)
    except Exception:
        pass
    return None


def find_browsers() -> list[str]:
    """Chromium-based browsers render_pdf can drive (Chrome, Edge, LORN_BROWSER)."""
    try:
        import render_pdf  # stdlib-only module

        return [str(p) for p in render_pdf._browsers()]
    except Exception:
        out: list[str] = []
        env = os.environ.get("LORN_BROWSER")
        if env and Path(env).exists():
            out.append(env)
        for c in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                  r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                  r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                  r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                  "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
                  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"):
            if Path(c).exists():
                out.append(c)
        return out


def check_ocr(deep: bool = False) -> dict:
    """OCR capability: the rapidocr package plus its runtime dependencies."""
    info: dict = {"package": "rapidocr_onnxruntime", "available": False, "version": _version("rapidocr_onnxruntime"),
                  "detail": ""}
    try:
        spec = importlib.util.find_spec("rapidocr_onnxruntime")
    except (ImportError, ValueError):
        spec = None
    if spec is None:
        info["detail"] = "rapidocr_onnxruntime is not installed"
        return info
    if not deep:
        info["available"] = True
        info["detail"] = "package present (models load on first use)"
        return info
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore

        _ = RapidOCR
        info["available"] = True
        info["detail"] = "import ok"
    except Exception as exc:  # broken onnxruntime / missing model files
        info["detail"] = f"import failed: {type(exc).__name__}: {exc}"
    return info


def capability_report(requirements: Path | None = None, deep_ocr: bool = False, extras: list[dict] | None = None) -> dict:
    """Build the capability report (no files written, nothing installed)."""
    req_path = requirements or REQUIREMENTS
    if not req_path.is_file():
        raise BadInput(f"requirements file not found: {req_path}")
    reqs = parse_requirements(req_path)
    if not reqs:
        raise BadInput(f"requirements file has no packages: {req_path}")
    packages = [check_package(r) for r in reqs]
    for p in packages:
        # A dist-info can exist while its import package is empty or broken (e.g. pymupdf4llm 2.0
        # on Python 3.10 installs metadata only).  Verify the import itself for every required package.
        p["import_error"] = _import_error(p["module"]) if p["importable"] else None
        p["importable"] = p["importable"] and p["import_error"] is None
    for extra in extras or []:
        packages.append(extra)
    missing = [p for p in packages if p.get("required", True) and not p["importable"]]
    lo = find_libreoffice()
    browsers = find_browsers()
    ocr = check_ocr(deep=deep_ocr)
    caps = {
        "libreoffice": {"available": bool(lo), "path": lo,
                        "note": "headless recalculation; without it recalc.py falls back to the pure-Python formulas engine"},
        "browser": {"available": bool(browsers), "paths": browsers,
                    "note": "Markdown -> PDF rendering; without it pipeline.py docs stops as partial (exit 4)"},
        "ocr": ocr,
        "formulas": {"available": any(p["name"] == "formulas" and p["importable"] for p in packages)},
    }
    gaps = [f"missing package: {p['name']} (import {p['module']})" for p in missing]
    warnings = []
    if not lo:
        warnings.append("LibreOffice not found: recalculation will use the formulas fallback, which is slower on large models")
    if not browsers:
        warnings.append("no Chromium-based browser found: PDF rendering is unavailable (set LORN_BROWSER or install Chrome/Edge)")
    if not ocr["available"]:
        warnings.append(f"OCR unavailable: {ocr['detail']} (only needed for scanned PDFs)")
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "python": {"version": platform.python_version(), "executable": sys.executable, "platform": platform.platform()},
        "requirements": str(req_path),
        "packages": packages,
        "capabilities": caps,
        "missing": [p["name"] for p in missing],
        "gaps": gaps,
        "warnings": warnings,
        "ready": not missing,
    }


def install_requirements(python: str, requirements: Path, timeout: int = 600, log=None) -> tuple[bool, str]:
    """Run ``python -m pip install -r requirements.txt``.  Only called with --install."""
    cmd = [python, "-m", "pip", "install", "-r", str(requirements), "--disable-pip-version-check"]
    if log:
        log("installing: " + " ".join(cmd))
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"pip could not run: {type(exc).__name__}: {exc}"
    tail = "\n".join((proc.stdout or "").strip().splitlines()[-8:] + (proc.stderr or "").strip().splitlines()[-8:])
    return proc.returncode == 0, tail


def prepare_run(run_dir: Path) -> dict:
    """Create the run folder layout (idempotent): DIR/, DIR/sources/, DIR/.lorn/."""
    if run_dir.exists() and not run_dir.is_dir():
        raise BadInput(f"--run points at a file, not a folder: {run_dir}")
    created: list[str] = []
    try:
        for d in (run_dir, run_dir / "sources", run_dir / ".lorn"):
            if not d.exists():
                d.mkdir(parents=True, exist_ok=True)
                created.append(str(d))
    except OSError as exc:
        raise BadInput(f"cannot create run folder {run_dir}: {exc}")
    return {"run": str(run_dir.resolve()), "created": created, "has_analysis": (run_dir / "analysis.json").is_file()}


def main(argv: list[str] | None = None) -> int:
    t0 = time.time()
    ap = argparse.ArgumentParser(
        prog="bootstrap.py",
        description="Check the machine once before a run: Python, required packages, LibreOffice, browser and OCR. "
                    "Reports only by default; installs packages only with --install. Prints one @@lorn-step marker line on stdout.",
    )
    ap.add_argument("--run", default=None, metavar="DIR",
                    help="run folder to prepare (created if missing, with sources/ and .lorn/) and where .lorn/env.json is written")
    ap.add_argument("--install", action="store_true",
                    help="install the packages pinned in requirements.txt with 'python -m pip install -r requirements.txt', then re-check")
    ap.add_argument("--requirements", default=None, metavar="PATH", help="requirements file (default: requirements.txt at the repo root)")
    ap.add_argument("--env-json", default=None, metavar="PATH", help="also write the capability report JSON to this path")
    ap.add_argument("--deep-ocr", action="store_true", help="actually import the OCR engine instead of only checking that the package is present")
    args = ap.parse_args(argv)

    warnings: list[str] = []
    counts: dict = {}
    artifacts: list[str] = []
    try:
        req_path = Path(args.requirements).expanduser().resolve() if args.requirements else REQUIREMENTS
        if not req_path.is_file():
            raise BadInput(f"requirements file not found: {req_path}")
        run_info = None
        if args.run:
            run_info = prepare_run(Path(args.run).expanduser().resolve())
            _step.log(SCRIPT, f"run folder ready: {run_info['run']}" + (f" (created {len(run_info['created'])} folder(s))" if run_info["created"] else ""))
            if not run_info["has_analysis"]:
                warnings.append("analysis.json not present yet in the run folder; create it before pipeline.py build")
    except BadInput as exc:
        _step.log(SCRIPT, f"ERROR: {exc}")
        return _step.emit(SCRIPT, "failed", {}, [str(exc)], [], time.time() - t0, exit_code=2)

    install_ok = True
    install_detail = ""
    if args.install:
        install_ok, install_detail = install_requirements(sys.executable, req_path, log=lambda m: _step.log(SCRIPT, m))
        counts["pip_exit_ok"] = 1 if install_ok else 0
        if not install_ok:
            _step.log(SCRIPT, "pip install failed:\n" + install_detail)
            warnings.append("pip install failed: " + (install_detail.splitlines()[-1] if install_detail else "unknown error"))

    try:
        report = capability_report(req_path, deep_ocr=args.deep_ocr)
    except BadInput as exc:
        _step.log(SCRIPT, f"ERROR: {exc}")
        return _step.emit(SCRIPT, "failed", {}, [str(exc)], [], time.time() - t0, exit_code=2)

    # ---- human-readable report on stderr
    py = report["python"]
    _step.log(SCRIPT, f"Python {py['version']} ({py['executable']}) on {py['platform']}")
    _step.log(SCRIPT, f"Packages from {Path(report['requirements']).name}:")
    for p in report["packages"]:
        mark = "ok     " if p["importable"] else "MISSING"
        req_flag = "" if p.get("required", True) else " (optional)"
        _step.log(SCRIPT, f"  [{mark}] {p['name']:<24} {p.get('spec', ''):<10} installed: {p.get('installed') or '-'}{req_flag}")
    caps = report["capabilities"]
    _step.log(SCRIPT, f"  [{'ok     ' if caps['libreoffice']['available'] else 'absent '}] LibreOffice: {caps['libreoffice']['path'] or 'not found (formulas fallback will be used)'}")
    _step.log(SCRIPT, f"  [{'ok     ' if caps['browser']['available'] else 'absent '}] Browser: {', '.join(caps['browser']['paths']) or 'not found'}")
    _step.log(SCRIPT, f"  [{'ok     ' if caps['ocr']['available'] else 'absent '}] OCR: {caps['ocr']['detail']}")

    counts.update({
        "packages": len(report["packages"]),
        "packages_ok": sum(1 for p in report["packages"] if p["importable"]),
        "packages_missing": len(report["missing"]),
        "libreoffice": 1 if caps["libreoffice"]["available"] else 0,
        "browsers": len(caps["browser"]["paths"]),
        "ocr": 1 if caps["ocr"]["available"] else 0,
        "gaps": len(report["gaps"]) + (0 if install_ok else 1),
        "warnings": len(report["warnings"]) + len(warnings),
        "ready": 1 if report["ready"] else 0,
    })
    report["warnings"] = warnings + report["warnings"]

    # ---- artifacts (only where asked)
    targets: list[Path] = []
    if run_info:
        targets.append(Path(run_info["run"]) / ".lorn" / "env.json")
        report["run"] = run_info
    if args.env_json:
        targets.append(Path(args.env_json).expanduser().resolve())
    for target in targets:
        try:
            _step.write_json(target, report)
            artifacts.append(str(target))
        except OSError as exc:
            warnings.append(f"could not write {target}: {exc}")

    all_warnings = list(report["warnings"])
    for w in all_warnings:
        _step.log(SCRIPT, f"WARN: {w}")

    if report["ready"] and install_ok:
        _step.log(SCRIPT, f"environment ready: {counts['packages_ok']}/{counts['packages']} packages importable"
                          + ("" if caps["libreoffice"]["available"] else "; optional gaps listed above"))
        return _step.emit(SCRIPT, "ok", counts, all_warnings, artifacts, time.time() - t0)
    # not ready: name every gap; exit 4 (partial), never 3
    gap_msgs = list(report["gaps"])
    if not install_ok:
        gap_msgs.insert(0, "pip install failed; environment still incomplete")
    _step.log(SCRIPT, "PARTIAL: environment is not ready: " + "; ".join(gap_msgs))
    _step.log(SCRIPT, "  fix: re-run with --install (installs requirements.txt into this Python)")
    return _step.emit(SCRIPT, "partial", counts, all_warnings + gap_msgs, artifacts, time.time() - t0, exit_code=4)


if __name__ == "__main__":
    raise SystemExit(main())
