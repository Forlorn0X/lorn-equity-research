#!/usr/bin/env python3
"""Render Lorn Equity Research Markdown reports to print-ready PDF.

Pipeline: Markdown -> styled HTML (python-markdown) -> PDF via headless
Chromium (Chrome or Edge). Relative image paths resolve against the Markdown
file's folder, so chart packs embed cleanly.

Usage:
    python render_pdf.py report.md [more.md ...] [--out-dir DIR] [--json]
    python render_pdf.py --all DIR        # every .md in DIR (non-recursive)
Exit codes: 0 ok, 2 render failure.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

BRAND = "Lorn Equity Research"
DISCLAIMER = ("Lorn Equity Research produces research and educational analysis, not investment, legal, tax or accounting advice. "
              "Figures may be estimates; verify against primary filings before acting. Past performance does not predict future results.")

CSS = r"""
@page { size: A4; margin: 17mm 15mm 18mm 15mm; }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font-family: "Georgia", "Cambria", "Times New Roman", serif; color: #1b1f24; font-size: 10.3pt; line-height: 1.48; margin: 0; }
.band { background: #1F4E79; color: #ffffff; padding: 16px 20px 14px 20px; border-radius: 2px; margin-bottom: 18px; }
.band .kicker { font-family: "Segoe UI", Arial, sans-serif; font-size: 8.2pt; letter-spacing: 1.8px; text-transform: uppercase; opacity: .82; }
.band h1 { font-family: "Segoe UI", Arial, sans-serif; font-size: 21pt; line-height: 1.18; margin: 7px 0 6px 0; font-weight: 650; color: #fff; border: 0; padding: 0; }
.band .meta { font-family: "Segoe UI", Arial, sans-serif; font-size: 8.8pt; opacity: .9; }
h1, h2, h3, h4 { font-family: "Segoe UI", Arial, sans-serif; color: #1F4E79; line-height: 1.25; }
h1 { font-size: 17pt; margin: 22px 0 8px 0; border-bottom: 2px solid #1F4E79; padding-bottom: 4px; }
h2 { font-size: 13pt; margin: 20px 0 7px 0; border-bottom: 1px solid #D9E1F2; padding-bottom: 3px; page-break-after: avoid; }
h3 { font-size: 11pt; margin: 14px 0 5px 0; page-break-after: avoid; }
h4 { font-size: 10pt; margin: 11px 0 4px 0; page-break-after: avoid; }
p { margin: 0 0 8px 0; orphans: 3; widows: 3; }
ul, ol { margin: 4px 0 9px 0; padding-left: 20px; }
li { margin-bottom: 3px; }
strong { color: #12263f; }
a { color: #1F4E79; text-decoration: none; }
table { width: 100%; border-collapse: collapse; margin: 9px 0 12px 0; font-family: "Segoe UI", Arial, sans-serif; font-size: 8.6pt; line-height: 1.35; page-break-inside: avoid; break-inside: avoid; }
thead { display: table-header-group; }
tr { page-break-inside: avoid; }
th { background: #1F4E79; color: #fff; text-align: left; padding: 5px 7px; font-weight: 600; border: 1px solid #1F4E79; }
td { padding: 4px 7px; border: 1px solid #C9D3E0; vertical-align: top; }
tbody tr:nth-child(even) td { background: #F4F7FB; }
blockquote { margin: 11px 0; padding: 9px 13px; background: #F2F6FA; border-left: 4px solid #1F4E79; font-size: 9.8pt; page-break-inside: avoid; }
blockquote p:last-child { margin-bottom: 0; }
code { font-family: Consolas, "Courier New", monospace; font-size: 8.8pt; background: #EEF2F7; padding: 1px 4px; border-radius: 2px; }
pre { background: #F4F6F9; border: 1px solid #D9E1F2; padding: 8px 10px; font-size: 8.3pt; white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: transparent; padding: 0; }
hr { border: 0; border-top: 1px solid #C9D3E0; margin: 16px 0; }
img { max-width: 100%; height: auto; display: block; margin: 8px auto 4px auto; page-break-inside: avoid; }
figure { margin: 10px 0; }
figcaption, .caption { font-family: "Segoe UI", Arial, sans-serif; font-size: 8pt; color: #6b7480; text-align: center; }
.pagebreak { page-break-before: always; }
.cover-note { font-family: "Segoe UI", Arial, sans-serif; font-size: 8.5pt; color: #5b6472; border-top: 1px solid #C9D3E0; margin-top: 22px; padding-top: 7px; }
@media print { a { color: #1F4E79; } }
"""


def _md_to_html(md_text: str) -> tuple[str, str, str]:
    import markdown as mdlib
    # Pull the leading H1 as the cover title; optional following italic/bold meta line.
    lines = md_text.replace("\r\n", "\n").split("\n")
    title, meta = "", ""
    body_lines = list(lines)
    for i, ln in enumerate(lines):
        if ln.startswith("# "):
            title = ln[2:].strip()
            meta = ""
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and (lines[j].strip().startswith("*") or lines[j].strip().startswith("**")):
                cand = lines[j].strip()
                if not cand.startswith("**") or cand.count("**") >= 2:
                    meta = cand.strip("*").strip()
                    body_lines = lines[:i] + lines[j + 1:]
                else:
                    body_lines = lines[:i] + lines[j:]
            else:
                body_lines = lines[:i] + lines[j:]
            break
    body_md = "\n".join(body_lines)
    md = mdlib.Markdown(extensions=["tables", "sane_lists", "attr_list", "md_in_html", "fenced_code"], output_format="html5")
    body_html = md.convert(body_md)
    return title, meta, body_html


def _template(title: str, meta: str, body_html: str, ticker_or_file: str) -> str:
    kicker = f"{html.escape(BRAND)} &nbsp;·&nbsp; Equity research"
    meta_html = f'<div class="meta">{html.escape(meta)}</div>' if meta else ""
    title_html = f"<h1>{html.escape(title)}</h1>" if title else html.escape(ticker_or_file)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(title or BRAND)}</title>
<style>{CSS}</style></head>
<body>
<div class="band"><div class="kicker">{kicker}</div>{title_html}{meta_html}</div>
{body_html}
<div class="cover-note">{html.escape(DISCLAIMER)}</div>
</body></html>"""


def _browsers() -> list[Path]:
    cands: list[str] = []
    env = os.environ.get("LORN_BROWSER")
    if env:
        cands.append(env)
    if os.name == "nt":
        for base in (os.environ.get("PROGRAMFILES", r"C:\Program Files"), os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"), os.environ.get("LOCALAPPDATA", "")):
            if not base:
                continue
            cands += [os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"), os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")]
        cands += [r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]
    elif sys.platform == "darwin":
        cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "/Applications/Chromium.app/Contents/MacOS/Chromium"]
    for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "msedge"):
        w = shutil.which(n)
        if w:
            cands.append(w)
    out, seen = [], set()
    for c in cands:
        if c and Path(c).exists() and str(Path(c).resolve()) not in seen:
            seen.add(str(Path(c).resolve()))
            out.append(Path(c))
    return out


def render(md_path: Path, out_dir: Path | None = None, timeout: int = 90, browser: Path | None = None) -> dict:
    md_path = md_path.resolve()
    text = md_path.read_text(encoding="utf-8")
    title, meta, body_html = _md_to_html(text)
    ticker = md_path.stem
    m = re.search(r"Lorn_([A-Z0-9.\-]+)_", md_path.name)
    if m:
        ticker = m.group(1)
    page = _template(title, meta, body_html, ticker)
    out_pdf = (out_dir or md_path.parent).resolve() / (md_path.stem + ".pdf")
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    # Never let an older PDF at the output path pass as this run's result.
    if out_pdf.exists():
        out_pdf.unlink()
    tmp = Path(tempfile.mkdtemp(prefix="lorn_pdf_"))
    html_path = tmp / "document.html"
    # <base> makes relative image paths resolve against the markdown folder
    base_uri = md_path.parent.as_uri() + "/"
    page = page.replace("<head>", f'<head><base href="{base_uri}">', 1)
    html_path.write_text(page, encoding="utf-8")
    exe = browser or next(iter(_browsers()), None)
    if exe is None:
        shutil.rmtree(tmp, ignore_errors=True)
        return {"md": str(md_path), "pdf": None, "status": "error", "error": "No Chromium-based browser (Chrome/Edge) found; set LORN_BROWSER."}
    profile = tmp / "profile"
    cmd = [str(exe), "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
           "--allow-file-access-from-files", f"--user-data-dir={profile}", "--no-pdf-header-footer", "--print-to-pdf-no-header",
           "--run-all-compositor-stages-before-draw", "--virtual-time-budget=4000", f"--print-to-pdf={out_pdf}", html_path.as_uri()]
    err = ""
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
        if not out_pdf.exists() or out_pdf.stat().st_size < 500 or out_pdf.read_bytes()[:5] != b"%PDF-":
            # older Chromium may not know --no-pdf-header-footer; retry with the legacy flag only
            cmd2 = [c for c in cmd if c not in ("--no-pdf-header-footer",)]
            cmd2.insert(1, "--print-to-pdf-no-header")
            proc = subprocess.run(cmd2, capture_output=True, text=True, timeout=timeout, errors="replace")
            err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[-400:]
    except subprocess.TimeoutExpired:
        err = f"browser timed out after {timeout}s"
    ok = out_pdf.exists() and out_pdf.stat().st_size > 500 and out_pdf.read_bytes()[:5] == b"%PDF-"
    shutil.rmtree(tmp, ignore_errors=True)
    if not ok:
        return {"md": str(md_path), "pdf": None, "status": "error", "error": err or "PDF was not produced", "browser": str(exe)}
    return {"md": str(md_path), "pdf": str(out_pdf), "status": "ok", "bytes": out_pdf.stat().st_size, "engine": "chromium", "browser": str(exe), "title": title}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Render Lorn Equity Research Markdown reports to PDF.")
    ap.add_argument("md", nargs="*", help="Markdown files")
    ap.add_argument("--all", default=None, help="render every .md file in this folder")
    ap.add_argument("--out-dir", default=None, help="output directory (default: next to each Markdown file)")
    ap.add_argument("--timeout", type=int, default=90)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    files = [Path(p) for p in args.md]
    if args.all:
        files += sorted(p for p in Path(args.all).glob("*.md"))
    if not files:
        ap.error("no Markdown files given (pass paths or --all DIR)")
    out_dir = Path(args.out_dir) if args.out_dir else None
    results, failed = [], 0
    for f in files:
        if not f.exists():
            results.append({"md": str(f), "pdf": None, "status": "error", "error": "file not found"}); failed += 1; continue
        r = render(f, out_dir, args.timeout)
        results.append(r)
        if r["status"] != "ok":
            failed += 1
    if args.json:
        print(json.dumps({"results": results, "failed": failed}, ensure_ascii=False, indent=1))
    else:
        for r in results:
            if r["status"] == "ok":
                print(f"[render] {Path(r['md']).name} -> {Path(r['pdf']).name} ({r['bytes']:,} bytes, {r['engine']})")
            else:
                print(f"[render] FAILED {Path(r['md']).name}: {r.get('error')}", file=sys.stderr)
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
