#!/usr/bin/env python3
"""Render Lorn Equity Research Markdown reports to print-ready PDF.

Pipeline: Markdown -> styled HTML (python-markdown) -> PDF via headless
Chromium (Chrome or Edge). Relative image paths resolve against the Markdown
file's folder, so chart packs embed cleanly. The layout is black and white.

Fenced ```mermaid blocks are drawn as inline SVG before rendering, so the
diagram is part of the PDF and needs no extra fonts, JavaScript or network
access from the browser.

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
body { font-family: "Georgia", "Cambria", "Times New Roman", serif; color: #111111; font-size: 10.3pt; line-height: 1.48; margin: 0; }
.band { background: #111111; color: #ffffff; padding: 16px 20px 14px 20px; border-radius: 2px; margin-bottom: 18px; }
.band .kicker { font-family: "Segoe UI", Arial, sans-serif; font-size: 8.2pt; letter-spacing: 1.8px; text-transform: uppercase; opacity: .78; }
.band h1 { font-family: "Segoe UI", Arial, sans-serif; font-size: 21pt; line-height: 1.18; margin: 7px 0 6px 0; font-weight: 650; color: #ffffff; border: 0; padding: 0; }
.band .meta { font-family: "Segoe UI", Arial, sans-serif; font-size: 8.8pt; opacity: .88; }
h1, h2, h3, h4 { font-family: "Segoe UI", Arial, sans-serif; color: #111111; line-height: 1.25; }
h1 { font-size: 17pt; margin: 22px 0 8px 0; border-bottom: 2px solid #111111; padding-bottom: 4px; }
h2 { font-size: 13pt; margin: 20px 0 7px 0; border-bottom: 1px solid #D5D5D5; padding-bottom: 3px; page-break-after: avoid; }
h3 { font-size: 11pt; margin: 14px 0 5px 0; page-break-after: avoid; }
h4 { font-size: 10pt; margin: 11px 0 4px 0; page-break-after: avoid; }
p { margin: 0 0 8px 0; orphans: 3; widows: 3; }
ul, ol { margin: 4px 0 9px 0; padding-left: 20px; }
li { margin-bottom: 3px; }
strong { color: #000000; }
a { color: #111111; text-decoration: underline; text-decoration-color: #999999; }
table { width: 100%; border-collapse: collapse; margin: 9px 0 12px 0; font-family: "Segoe UI", Arial, sans-serif; font-size: 8.6pt; line-height: 1.35; page-break-inside: avoid; break-inside: avoid; }
thead { display: table-header-group; }
tr { page-break-inside: avoid; }
th { background: #111111; color: #ffffff; text-align: left; padding: 5px 7px; font-weight: 600; border: 1px solid #111111; }
td { padding: 4px 7px; border: 1px solid #C9C9C9; vertical-align: top; }
tbody tr:nth-child(even) td { background: #F4F4F4; }
blockquote { margin: 11px 0; padding: 9px 13px; background: #F4F4F4; border-left: 4px solid #111111; font-size: 9.8pt; page-break-inside: avoid; }
blockquote p:last-child { margin-bottom: 0; }
code { font-family: Consolas, "Courier New", monospace; font-size: 8.8pt; background: #EFEFEF; padding: 1px 4px; border-radius: 2px; }
pre { background: #F5F5F5; border: 1px solid #DCDCDC; padding: 8px 10px; font-size: 8.3pt; white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: transparent; padding: 0; }
hr { border: 0; border-top: 1px solid #C9C9C9; margin: 16px 0; }
img { max-width: 100%; height: auto; display: block; margin: 8px auto 4px auto; page-break-inside: avoid; filter: grayscale(1) contrast(1.06); }
figure { margin: 10px 0; }
figcaption, .caption { font-family: "Segoe UI", Arial, sans-serif; font-size: 8pt; color: #555555; text-align: center; }
.diagram { margin: 10px 0 12px 0; page-break-inside: avoid; border: 1px solid #DCDCDC; padding: 8px; }
.diagram svg { display: block; width: 100%; height: auto; margin: 0 auto; }
.pagebreak { page-break-before: always; }
.cover-note { font-family: "Segoe UI", Arial, sans-serif; font-size: 8.5pt; color: #4A4A4A; border-top: 1px solid #C9C9C9; margin-top: 22px; padding-top: 7px; }
@media print { a { color: #111111; } }
"""


MERMAID_RE = re.compile(r"^```mermaid[ \t]*\r?\n(.*?)^```[ \t]*$", re.S | re.M)


def _mm_escape(text: str) -> str:
    return html.escape(text, quote=False)


def _mm_label(text: str) -> list[str]:
    """Split a Mermaid label on <br/> and strip Markdown/quotes."""
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1]
    text = text.replace("**", "").replace("<b>", "").replace("</b>", "")
    parts = re.split(r"<br\s*/?>", text, flags=re.I)
    return [p.strip() for p in parts if p.strip()] or [""]


def _mm_node(token: str, nodes: dict) -> str | None:
    tok = token.strip()
    m = re.match(r"^([A-Za-z0-9_.\-]+)", tok)
    if not m:
        return None
    nid, rest = m.group(1), tok[m.end():].strip()
    shape, label = "rect", nid
    if rest:
        if rest.startswith("((") and rest.endswith("))"):
            shape, label = "circle", rest[2:-2]
        elif rest.startswith("[") and rest.endswith("]"):
            shape, label = "rect", rest[1:-1]
        elif rest.startswith("(") and rest.endswith(")"):
            shape, label = "stadium", rest[1:-1]
        elif rest.startswith("{") and rest.endswith("}"):
            shape, label = "diamond", rest[1:-1]
        elif rest.startswith(">") and rest.endswith("]"):
            shape, label = "rect", rest[1:-1]
    entry = nodes.setdefault(nid, {"label": nid, "shape": shape})
    if rest:
        entry["label"], entry["shape"] = label, shape
    return nid


def _mm_edges(line: str) -> list[tuple[str, str, str]]:
    """Parse one Mermaid statement into (from, to, label) edges."""
    line = re.sub(r"--\s*([^-|>][^-]*?)\s*-->", r"-->|\1|", line)
    parts = re.split(r"\s*(-->|---|-\.->|==>)\s*", line.strip())
    out: list[tuple[str, str, str]] = []
    cur = parts[0]
    for i in range(1, len(parts) - 1, 2):
        nxt = parts[i + 1]
        label = ""
        m = re.match(r"^\|([^|]*)\|\s*(.*)$", nxt, re.S)
        if m:
            label, nxt = m.group(1).strip(), m.group(2)
        out.append((cur, nxt, label))
        cur = nxt
    return out


def _mm_svg(src: str, prefix: str) -> str | None:
    """Draw a Mermaid flowchart as inline SVG. Returns None for unsupported types."""
    lines = [ln.strip() for ln in src.replace("\r\n", "\n").split("\n")]
    lines = [ln for ln in lines if ln and not ln.startswith("%%")]
    if not lines or not re.match(r"^(flowchart|graph)\b", lines[0], re.I):
        return None
    direction = (lines[0].split() + ["TD"])[1].upper()
    vertical = direction in ("TD", "TB", "BT")

    nodes: dict[str, dict] = {}
    edges: list[tuple[str, str, str]] = []
    for ln in lines[1:]:
        if re.match(r"^(subgraph|end|direction|classDef|class |style |linkStyle|click |accTitle|accDescr)\b", ln):
            continue
        for src_id, dst_id, label in _mm_edges(ln):
            a, b = _mm_node(src_id, nodes), _mm_node(dst_id, nodes)
            if a and b:
                edges.append((a, b, label))
        if "-->" not in ln and "---" not in ln and "-.->" not in ln and "==>" not in ln:
            _mm_node(ln, nodes)
    if not nodes:
        return None

    # Rank = longest path from a source, capped so cycles still lay out.
    rank = {n: 0 for n in nodes}
    for _ in range(len(nodes)):
        changed = False
        for a, b, _ in edges:
            if rank[b] < rank[a] + 1 and rank[a] + 1 < len(nodes):
                rank[b], changed = rank[a] + 1, True
        if not changed:
            break
    order = list(nodes)
    ranks: dict[int, list[str]] = {}
    for n in order:
        ranks.setdefault(rank[n], []).append(n)

    font, pad = 12.0, 22.0
    dims = {}
    for nid, node in nodes.items():
        lines_n = _mm_label(node["label"])
        w = max(64.0, min(250.0, max(len(t) for t in lines_n) * 6.9 + 20))
        h = 30.0 + (len(lines_n) - 1) * 14.0
        if node["shape"] == "diamond":
            w, h = w + 22, h + 12
        elif node["shape"] == "circle":
            w = h = max(w, h) + 6
        dims[nid] = (w, h, lines_n)

    pos = {}
    if vertical:
        row_gap, col_gap = 46.0, 20.0
        max_row_w = max(sum(dims[n][0] for n in row) + col_gap * (len(row) - 1) for row in ranks.values())
        width = max(360.0, max_row_w + 2 * pad)
        y = pad
        for r in sorted(ranks):
            row = ranks[r]
            row_w = sum(dims[n][0] for n in row) + col_gap * (len(row) - 1)
            x = (width - row_w) / 2
            row_h = max(dims[n][1] for n in row)
            for n in row:
                w, h, _ = dims[n]
                pos[n] = (x, y + (row_h - h) / 2, w, h)
                x += w + col_gap
            y += row_h + row_gap
        height = y - row_gap + pad
    else:
        col_gap, row_gap = 56.0, 16.0
        col_w = {r: max(dims[n][0] for n in row) for r, row in ranks.items()}
        max_col_h = max(sum(dims[n][1] for n in row) + row_gap * (len(row) - 1) for row in ranks.values())
        height = max(180.0, max_col_h + 2 * pad)
        x = pad
        for r in sorted(ranks):
            row = ranks[r]
            col_h = sum(dims[n][1] for n in row) + row_gap * (len(row) - 1)
            y = (height - col_h) / 2
            for n in row:
                w, h, _ = dims[n]
                pos[n] = (x + (col_w[r] - w) / 2, y, w, h)
                y += h + row_gap
            x += col_w[r] + col_gap
        width = x - col_gap + pad

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" style="width:{width:.0f}px;max-width:100%" role="img" aria-label="Workflow diagram">',
           f'<defs><marker id="{prefix}-arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto">'
           '<path d="M0,0 L7,3.5 L0,7 z" fill="#111111"/></marker></defs>',
           f'<rect x="0" y="0" width="{width:.0f}" height="{height:.0f}" fill="#FFFFFF"/>']
    for a, b, label in edges:
        ax, ay, aw, ah = pos[a]
        bx, by, bw, bh = pos[b]
        if vertical and by > ay:
            x1, y1 = ax + aw / 2, ay + ah
            x2, y2 = bx + bw / 2, by
            dy = max(18.0, (y2 - y1) * 0.5)
            d = f"M {x1:.1f} {y1:.1f} C {x1:.1f} {y1 + dy:.1f}, {x2:.1f} {y2 - dy:.1f}, {x2:.1f} {y2:.1f}"
        elif vertical:
            x1, y1 = ax + aw, ay + ah / 2
            x2, y2 = bx, by + bh / 2
            d = f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}"
        elif bx > ax:
            x1, y1 = ax + aw, ay + ah / 2
            x2, y2 = bx, by + bh / 2
            dx = max(18.0, (x2 - x1) * 0.5)
            d = f"M {x1:.1f} {y1:.1f} C {x1 + dx:.1f} {y1:.1f}, {x2 - dx:.1f} {y2:.1f}, {x2:.1f} {y2:.1f}"
        else:
            x1, y1 = ax + aw / 2, ay + ah
            x2, y2 = bx + bw / 2, by
            d = f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}"
        out.append(f'<path d="{d}" fill="none" stroke="#111111" stroke-width="1.2" marker-end="url(#{prefix}-arrow)"/>')
        if label:
            if vertical and by > ay:
                mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            elif not vertical and bx > ax:
                mx, my = (x1 + x2) / 2, (y1 + y2) / 2 - 5
            else:
                mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            lw = len(label) * 5.6 + 8
            out.append(f'<rect x="{mx - lw / 2:.1f}" y="{my - 7:.1f}" width="{lw:.1f}" height="13" fill="#FFFFFF" stroke="none"/>')
            out.append(f'<text x="{mx:.1f}" y="{my + 3:.1f}" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="9" fill="#333333">{_mm_escape(label)}</text>')

    for nid in order:
        x, y, w, h = pos[nid]
        node = nodes[nid]
        if node["shape"] == "diamond":
            pts = f"{x + w / 2:.1f},{y:.1f} {x + w:.1f},{y + h / 2:.1f} {x + w / 2:.1f},{y + h:.1f} {x:.1f},{y + h / 2:.1f}"
            out.append(f'<polygon points="{pts}" fill="#FFFFFF" stroke="#111111" stroke-width="1.4"/>')
        elif node["shape"] == "circle":
            out.append(f'<ellipse cx="{x + w / 2:.1f}" cy="{y + h / 2:.1f}" rx="{w / 2:.1f}" ry="{h / 2:.1f}" fill="#FFFFFF" stroke="#111111" stroke-width="1.4"/>')
        else:
            rx = h / 2 if node["shape"] == "stadium" else 4
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:.1f}" fill="#FFFFFF" stroke="#111111" stroke-width="1.4"/>')
        lines_n = dims[nid][2]
        first = y + h / 2 - (len(lines_n) - 1) * 7 + 3.6
        for i, text in enumerate(lines_n):
            out.append(f'<text x="{x + w / 2:.1f}" y="{first + i * 14:.1f}" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="{font:.0f}" fill="#111111">{_mm_escape(text)}</text>')
    out.append("</svg>")
    return "\n".join(out)


def _extract_mermaid(md_text: str) -> tuple[str, list[str]]:
    """Replace fenced mermaid blocks with placeholders; draw the supported ones."""
    diagrams: list[str] = []

    def repl(m: re.Match) -> str:
        svg = _mm_svg(m.group(1), f"mm{len(diagrams)}")
        if svg is None:
            return m.group(0)  # unsupported type: keep the source text
        diagrams.append(svg)
        return f"@@MERMAID{len(diagrams) - 1}@@"

    return MERMAID_RE.sub(repl, md_text), diagrams


def _md_to_html(md_text: str) -> tuple[str, str, str]:
    import markdown as mdlib
    md_text, diagrams = _extract_mermaid(md_text)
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
    # Put the drawn diagrams back. The placeholder sits alone on its paragraph.
    for i, svg in enumerate(diagrams):
        marker = f"@@MERMAID{i}@@"
        body_html = re.sub(rf"<p>\s*{re.escape(marker)}\s*</p>", f'<div class="diagram">{svg}</div>', body_html)
        body_html = body_html.replace(marker, f'<div class="diagram">{svg}</div>')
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
