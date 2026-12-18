#!/usr/bin/env python3
"""Lorn Equity Research: IDX statement row rebuilder (word-geometry extractor).

Why this exists
---------------
IDX financial statements are native PDFs whose tables have almost no ruling
lines. Generic table finders (PyMuPDF find_tables, pdfplumber, camelot) either
miss those tables or merge two statement rows into one cell on real filings.
This module reads the PDF text layer word by word, keeps the coordinates, and
rebuilds statement rows from alignment:

    label  <-- words left of the numeric columns
    note   <-- BCA-style note refs ("2g,32", "2ad,2aj,28,45") in the note zone
    values <-- money tokens right-aligned to one of the detected value columns

It never replaces the raw text layer: every page keeps its full text, and a
completeness gate proves that every word token from the text layer is present
in the structured rows. Pages with no usable text layer are reported as
`scanned_pages` (OCR needed) instead of being silently dropped.

Pure Python + PyMuPDF. No network, no GPU, no paid service.

Usage
-----
    python idx_layout.py filing.pdf --out out_dir
    python idx_layout.py filing.pdf --pages 7-10 --json

Exit codes: 0 = gate passed, 3 = gate failed (missing words or scanned pages),
2 = bad input / unreadable PDF.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

try:
    import pymupdf
except ImportError:  # older PyMuPDF exposes the same API as fitz
    import fitz as pymupdf  # type: ignore

SCHEMA = "lorn.idx-layout/1.0"

# A money cell: optional "(" or "-", digits with optional thousands groups and
# decimals, optional trailing ")" or footnote marker "*", "%)".
MONEY = re.compile(r"^[(\-]?(?:\d{1,3}(?:[.,]\d{3})+|\d+)(?:[.,]\d+)?[)]?[*)]?$")
THOUS = re.compile(r"\d[.,]\d{3}")
# A note reference such as "15", "20a", "2g,32", "19,37,42,45,49".
NOTE = re.compile(r"^[0-9][0-9a-zA-Z]*(?:[,\-][0-9a-zA-Z]*)*$")
DASHES = ("-", "\u2013", "\u2014")
YEAR = re.compile(r"^(?:19|20)\d{2}[*)]*$")


def is_money(tok: str) -> bool:
    if YEAR.match(tok):
        return False
    return tok in DASHES or bool(MONEY.match(tok))


def is_note(tok: str) -> bool:
    if not NOTE.match(tok) or THOUS.search(tok) or tok.startswith("("):
        return False
    if tok.isdigit() and len(tok) > 3:
        return False
    return True


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_pages(spec: str | None, total: int) -> list[int]:
    """'1-5,8,12-' -> one-based page numbers, clamped to the document."""
    if not spec:
        return list(range(1, total + 1))
    out: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            start = int(a) if a else 1
            end = int(b) if b else total
        else:
            start = end = int(part)
        start = max(1, start)
        end = min(total, end)
        out.update(range(start, end + 1))
    return sorted(out)


def cluster(values: list[float], tol: float = 4.0) -> list[tuple[float, list[float]]]:
    groups: list[list[float]] = []
    for v in sorted(values):
        if groups and v - groups[-1][-1] <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    return [(round(sum(g) / len(g), 1), g) for g in groups]


def group_lines(words: list, ytol: float = 2.5) -> list[dict]:
    """Group PyMuPDF word tuples into visual lines by baseline y0."""
    rows: list[dict] = []
    for x0, y0, x1, y1, w, *_ in words:
        for r in rows[-4:]:
            if abs(r["y"] - y0) <= ytol:
                r["words"].append((x0, x1, w))
                break
        else:
            rows.append({"y": y0, "words": [(x0, x1, w)]})
    for r in rows:
        r["words"].sort()
    return rows


def value_columns(lines: list[dict]) -> list[float]:
    """Find right-aligned money columns.

    Candidates are money tokens with real thousands groups that sit at the right
    end of their line. Excluding a closing ")" that has no matching "(" in the
    same token removes wrapped footnote fragments such as "440,695)".
    """
    rights: list[tuple[float, str]] = []
    for r in lines:
        ws = r["words"]
        for i, (x0, x1, w) in enumerate(ws):
            if not is_money(w) or w in DASHES or not THOUS.search(w):
                continue
            if w.endswith(")") and not w.startswith("("):
                continue
            if all(is_money(t[2]) or re.match(r"^[()\-*\d]", t[2]) for t in ws[i + 1:]):
                rights.append((round(x1, 1), w))
    cols: list[float] = []
    for anchor, _members in cluster([x[0] for x in rights]):
        toks = [w for x, w in rights if abs(x - anchor) <= 4.0]
        if len(toks) < 2:
            continue
        grouped = sum(1 for t in toks if THOUS.search(t) or t.startswith("("))
        if grouped / len(toks) >= 0.8:
            cols.append(anchor)
    return cols


def parse_page(page) -> tuple[list[dict], list[float]]:
    """Return structured rows and detected value-column anchors for one page."""
    words = page.get_text("words")
    lines = group_lines(words)
    cols = value_columns(lines)
    zone = (cols[0] - 150, cols[0] - 45) if cols else None
    rows: list[dict] = []
    pending: list[tuple[float, str]] = []
    for r in lines:
        ws = r["words"]
        vals: list[str | None] = [None] * len(cols)
        used: set[int] = set()
        for i, (x0, x1, w) in enumerate(ws):
            if not is_money(w):
                continue
            for ci, c in enumerate(cols):
                if abs(x1 - c) <= 4.0 and vals[ci] is None:
                    vals[ci] = w
                    used.add(i)
                    break
        label: list[str] = []
        note: list[str] = []
        for i, (x0, x1, w) in enumerate(ws):
            if i in used:
                continue
            trailing_ok = all((j in used) or is_note(ws[j][2]) for j in range(i + 1, len(ws)))
            if zone and zone[0] <= x0 and x1 <= zone[1] and is_note(w) and trailing_ok:
                note.append(w)
            else:
                label.append(w)
        has_vals = any(v is not None for v in vals)
        label_s = " ".join(label).strip()
        note_s = " ".join(note).strip()
        is_section = label_s.endswith(":") or (label_s.upper() == label_s and bool(re.search(r"[A-Z]{3}", label_s)))
        if has_vals or note_s:
            # Only join pending label lines that sit right above this row (a
            # wrapped label). Anything further up is preamble/header text.
            keep = 0
            py = r["y"]
            while keep < len(pending) and py - pending[-1 - keep][0] <= 14.0:
                py = pending[-1 - keep][0]
                keep += 1
            if keep < len(pending):
                early = " ".join(t for _, t in pending[: len(pending) - keep])
                rows.append({"y": 0.0, "kind": "text", "label": early, "note": "", "values": []})
            lines = [t for _, t in pending[len(pending) - keep:]] if keep else []
            full_label = " ".join(lines + ([label_s] if label_s else [])).strip()
            kind = "row" if has_vals else ("heading" if label_s else "note_line")
            rows.append({"y": round(r["y"], 1), "kind": kind, "label": full_label, "note": note_s, "values": vals})
            pending = []
        elif label_s and is_section:
            if pending:
                rows.append({"y": 0.0, "kind": "text", "label": " ".join(t for _, t in pending), "note": "", "values": []})
                pending = []
            rows.append({"y": round(r["y"], 1), "kind": "section", "label": label_s, "note": "", "values": []})
        elif label_s:
            pending.append((r["y"], label_s))
    if pending:
        rows.append({"y": 0.0, "kind": "text", "label": " ".join(t for _, t in pending), "note": "", "values": []})
    return merge_wrapped_notes(rows), cols


def merge_wrapped_notes(rows: list[dict]) -> list[dict]:
    """Attach a note-only line to the value row it belongs to.

    In IDX layouts long note references wrap onto a second text line, and the
    value line can carry the wrapped label fragment "(31 December 2024: ...)".
    """
    out: list[dict] = []
    i = 0
    while i < len(rows):
        r = rows[i]
        if i + 1 < len(rows):
            nxt = rows[i + 1]
            close = nxt["y"] - r["y"] <= 18.0 if nxt["y"] and r["y"] else False
            note_continues = r["note"].rstrip().endswith(",")
            label_continues = bool(re.match(r"^[\(\u2013\-a-z]", nxt["label"] or ""))
            attach = r["kind"] == "note_line" or (
                r["kind"] == "heading" and (note_continues or label_continues)
            )
            if attach and close and nxt["kind"] == "row":
                merged = dict(nxt)
                merged["label"] = (r["label"] + " " + nxt["label"]).strip()
                merged["note"] = (r["note"] + " " + nxt["note"]).strip()
                out.append(merged)
                i += 2
                continue
        out.append(r)
        i += 1
    return out


def render_markdown(res: dict) -> str:
    parts = [f"# IDX layout rows: {res['file_name']}", ""]
    for pg in res["pages"]:
        parts.append(f"## Page {pg['page']}")
        parts.append("")
        ncols = len(pg["columns"])
        rows = pg["rows"]
        value_rows = [r for r in rows if r["kind"] == "row"]
        if value_rows:
            head = ["Label", "Notes"] + [f"Value {i + 1}" for i in range(ncols)]
            parts.append("| " + " | ".join(head) + " |")
            parts.append("|" + "|".join(["---"] * len(head)) + "|")
            for r in rows:
                if r["kind"] == "row":
                    cells = [r["label"], r["note"]] + [v or "" for v in r["values"]]
                    parts.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
                elif r["label"]:
                    prefix = "**" if r["kind"] == "section" else ""
                    parts.append("| " + prefix + r["label"].replace("|", "\\|") + prefix + " | |" + " |" * ncols)
            parts.append("")
        if pg.get("scanned"):
            parts.append("_No usable text layer on this page: OCR required._")
            parts.append("")
        parts.append("<details><summary>Raw text layer (verbatim)</summary>")
        parts.append("")
        parts.append("```text")
        parts.append(pg["text"].strip())
        parts.append("```")
        parts.append("")
        parts.append("</details>")
        parts.append("")
    g = res["gate"]
    parts.append(f"**Completeness gate:** {'PASS' if g['passed'] else 'FAIL'} - "
                 f"{g['words_in_rows']}/{g['text_layer_words']} text-layer words in rows "
                 f"({g['word_coverage_pct']}%), scanned pages: {g['scanned_pages'] or 'none'}.")
    return "\n".join(parts) + "\n"


def extract(pdf_path: Path, pages_spec: str | None = None) -> dict:
    t0 = time.time()
    doc = pymupdf.open(str(pdf_path))
    total = doc.page_count
    wanted = parse_pages(pages_spec, total)
    result: dict = {
        "schema": SCHEMA,
        "file_name": pdf_path.name,
        "sha256": sha256_file(pdf_path),
        "pages_total": total,
        "pages_extracted": len(wanted),
        "pages": [],
        "gate": {},
    }
    raw_total = 0
    in_rows_total = 0
    missing_all: list[dict] = []
    scanned: list[int] = []
    for pno in wanted:
        page = doc[pno - 1]
        raw_words = [t for w in (w[4] for w in page.get_text("words")) for t in w.split()]
        text = page.get_text("text") or ""
        rows, cols = parse_page(page)
        scanned_page = len(raw_words) == 0 or len(text.strip()) < 15
        if scanned_page:
            scanned.append(pno)
        # completeness gate: multiset comparison of raw text-layer words
        row_words: list[str] = []
        for r in rows:
            row_words.extend(r["label"].split())
            row_words.extend(r["note"].split())
            for v in r["values"]:
                if v:
                    row_words.extend(v.split())
        # words inside labels/notes are joined with single spaces; compare as Counter
        raw_c = Counter(raw_words)
        row_c = Counter(row_words)
        missing = raw_c - row_c
        raw_total += sum(raw_c.values())
        in_rows_total += sum((raw_c & row_c).values())
        if missing:
            missing_all.append({"page": pno, "missing": sorted(missing.elements())[:25], "count": sum(missing.values())})
        result["pages"].append({
            "page": pno,
            "width": round(page.rect.width, 1),
            "height": round(page.rect.height, 1),
            "columns": cols,
            "rows": rows,
            "text": text,
            "words": len(raw_words),
            "scanned": scanned_page,
        })
    doc.close()
    coverage = round(100.0 * in_rows_total / raw_total, 4) if raw_total else 0.0
    result["gate"] = {
        "text_layer_words": raw_total,
        "words_in_rows": in_rows_total,
        "word_coverage_pct": coverage,
        "missing_words": missing_all,
        "scanned_pages": scanned,
        "passed": (not missing_all) and (not scanned) and raw_total > 0,
    }
    result["elapsed_seconds"] = round(time.time() - t0, 2)
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Rebuild IDX statement rows from PDF word geometry, with a 100% word-coverage gate.")
    ap.add_argument("inputs", nargs="+", help="PDF file(s)")
    ap.add_argument("--out", default="idx_layout_out", help="output directory")
    ap.add_argument("--pages", default=None, help="1-based page range, e.g. 7-10")
    ap.add_argument("--json", action="store_true", help="print JSON summaries instead of lines")
    args = ap.parse_args(argv)
    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)
    summaries = []
    worst = 0
    for raw in args.inputs:
        p = Path(raw)
        if not p.exists():
            print(f"[idx_layout] missing file: {p}", file=sys.stderr)
            worst = max(worst, 2)
            continue
        try:
            res = extract(p, args.pages)
        except Exception as exc:
            print(f"[idx_layout] cannot read {p.name}: {type(exc).__name__}: {exc}", file=sys.stderr)
            worst = max(worst, 2)
            continue
        json_path = out_root / f"{p.stem}_idx_rows.json"
        md_path = out_root / f"{p.stem}_idx_rows.md"
        json_path.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        md_path.write_text(render_markdown(res), encoding="utf-8")
        g = res["gate"]
        value_rows = sum(1 for pg in res["pages"] for r in pg["rows"] if r["kind"] == "row")
        summary = {
            "file_name": p.stem, "pages_extracted": res["pages_extracted"],
            "columns": [len(pg["columns"]) for pg in res["pages"]],
            "value_rows": value_rows,
            "word_coverage_pct": g["word_coverage_pct"],
            "missing_words": sum(m["count"] for m in g["missing_words"]),
            "scanned_pages": g["scanned_pages"],
            "passed": g["passed"],
            "json": str(json_path), "markdown": str(md_path),
        }
        summaries.append(summary)
        if not g["passed"]:
            worst = max(worst, 3)
        if not args.json:
            print(f"[idx_layout] {p.name}: pages={res['pages_extracted']} value_rows={value_rows} "
                  f"word_coverage={g['word_coverage_pct']}% missing={summary['missing_words']} "
                  f"scanned_pages={g['scanned_pages'] or 'none'} gate={'PASS' if g['passed'] else 'FAIL'} -> {json_path}")
    if args.json:
        print(json.dumps(summaries, ensure_ascii=False, indent=1))
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
