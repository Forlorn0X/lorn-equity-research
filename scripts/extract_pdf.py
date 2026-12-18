#!/usr/bin/env python3
"""Lorn Equity Research: full-fidelity PDF evidence extractor (US + IDX).

Turns a filing PDF (SEC exhibit, US annual report, or an Indonesian/IDX annual
report and financial statements) into a page-addressable evidence pack:

    <out>/<stem>/
        manifest.json             coverage accounting, gaps, engine log
        document.md               reading-order text, OCR, tables, image markers
        document.txt              plain text with page markers
        pages/page_0001.json      structured per-page record (text, blocks, OCR,
                                  layout text, tables, images, drawings, flags)
        pages_png/page_0001.png   rendered page image for visual verification
        tables/page_0001_t1.csv   each detected table as CSV
        layout/page_0001.txt      fixed-width layout text (pdfplumber)

Why a cascade instead of one extractor
--------------------------------------
IDX filings are PDF-only, often bilingual or Bahasa, and mix digital text,
vector-drawn financial statement tables, embedded scans and charts in one
document. No single library reads all four well, so every page goes through
independent engines and the results are merged and accounted for:

  1. PyMuPDF text layer (sorted reading order) + positioned blocks.
  2. pdfplumber layout text (column/indent aware) and table detection
     (ruling-line and whitespace tables).
  3. PyMuPDF find_tables (fast table structure on vector-drawn tables).
  4. RapidOCR on a page render for pages with no usable text layer AND for
     image-heavy pages (hybrid mode) where text is often trapped in pictures.
  5. Page renders for every visual page so a reviewer or agent can look at it.

"100% capture" is a claim about accounting, not magic: a page counts as
accounted when its text layer, its OCR output, or its deliberate blankness is
recorded. If any page with visual content still has no readable text, it is
listed in `unaccounted_pages` and the script exits with code 3. Nothing is
silently dropped.

Deps: pymupdf (required). Optional but recommended: pdfplumber (layout +
tables), rapidocr_onnxruntime + Pillow (OCR), pymupdf4llm (not required).
No network access.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import tempfile
import time
from pathlib import Path

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover - older PyMuPDF
    import fitz  # type: ignore

SCHEMA = "lorn.pdf-extract/2.0"
ID_WORDS = (
    " yang ", " dan ", " dengan ", " perseroan ", " laporan ", " keuangan ",
    " saham ", " rupiah ", " juta ", " miliar ", " pendapatan ", " laba ",
    " aset ", " liabilitas ", " ekuitas ", " tahun ", " pada ", " beban ",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_pages(spec: str | None, total: int) -> list[int]:
    """'1-5,8,12-' -> zero-based page indices."""
    if not spec:
        return list(range(total))
    out: list[int] = []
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
        out.extend(range(start - 1, end))
    return sorted(set(out))


def guess_language(text_sample: str) -> str:
    low = " " + re.sub(r"\s+", " ", text_sample.lower()) + " "
    hits = sum(1 for w in ID_WORDS if w in low)
    return "id" if hits >= 4 else "en"


def _clean_cell(c) -> str:
    return ("" if c is None else str(c)).replace("\n", " ").replace("|", "\\|").strip()


def rows_to_markdown(rows: list[list]) -> str:
    if not rows:
        return ""
    ncol = max(len(r) for r in rows)
    norm = [[_clean_cell(c) for c in (list(r) + [None] * (ncol - len(r)))] for r in rows]
    lines = ["| " + " | ".join(norm[0]) + " |", "|" + "|".join(["---"] * ncol) + "|"]
    lines += ["| " + " | ".join(r) + " |" for r in norm[1:]]
    return "\n".join(lines)


def _table_fingerprint(rows: list[list]) -> str:
    flat = "|".join(re.sub(r"\s+", "", _clean_cell(c)).lower() for r in rows for c in r)
    return hashlib.md5(flat.encode("utf-8")).hexdigest()


def _useful_table(rows: list[list]) -> bool:
    if not rows or len(rows) < 2:
        return False
    ncol = max(len(r) for r in rows)
    if ncol < 2:
        return False
    nonempty = sum(1 for r in rows for c in r if _clean_cell(c))
    # Require a real grid, not a stray border or single text run
    return nonempty >= 4 and nonempty >= len(rows)


class OcrEngine:
    """Lazy RapidOCR wrapper. available=False (and error set) when unusable."""

    def __init__(self) -> None:
        self.engine = None
        self.available = False
        self.error = ""
        try:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore

            self.engine = RapidOCR()
            self.available = True
        except Exception as exc:  # missing package, broken opencv, download failure
            self.error = f"{type(exc).__name__}: {exc}"

    def read(self, image_path: str) -> list[dict]:
        if not self.available or self.engine is None:
            return []
        try:
            result, _elapse = self.engine(image_path)
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            return []
        blocks: list[dict] = []
        for item in (result or []):
            try:
                box, text, score = item[0], item[1], item[2]
            except Exception:
                continue
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            blocks.append({
                "bbox": [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)],
                "text": str(text),
                "confidence": round(float(score), 3),
                "source": "ocr",
            })
        return blocks


class PdfPlumberSession:
    """One open pdfplumber document reused per page; disabled gracefully."""

    def __init__(self, pdf_path: Path, enabled: bool) -> None:
        self.doc = None
        self.available = False
        self.error = ""
        if not enabled:
            return
        try:
            import pdfplumber  # type: ignore

            self.doc = pdfplumber.open(str(pdf_path))
            self.available = True
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"

    def page(self, pno: int) -> dict:
        out: dict = {"layout_text": "", "tables": [], "error": ""}
        if not self.available or self.doc is None:
            return out
        try:
            pg = self.doc.pages[pno]
            try:
                out["layout_text"] = pg.extract_text(layout=True, x_tolerance=1.5) or ""
            except Exception:
                out["layout_text"] = pg.extract_text() or ""
            try:
                for tbl in (pg.extract_tables() or []):
                    rows = [[("" if c is None else str(c)) for c in r] for r in tbl]
                    if _useful_table(rows):
                        out["tables"].append(rows)
            except Exception as exc:
                out["error"] = f"table error {type(exc).__name__}: {exc}"
        except Exception as exc:
            out["error"] = f"page error {type(exc).__name__}: {exc}"
        return out

    def close(self) -> None:
        try:
            if self.doc is not None:
                self.doc.close()
        except Exception:
            pass


def extract_one(pdf_path: Path, out_root: Path, args: argparse.Namespace, ocr: OcrEngine) -> dict:
    t0 = time.time()
    stem = pdf_path.stem
    out_dir = out_root / stem
    for sub in ("pages", "pages_png", "tables", "layout"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    manifest: dict = {
        "schema": SCHEMA,
        "source": str(pdf_path),
        "file_name": pdf_path.name,
        "sha256": sha256_file(pdf_path),
        "bytes": pdf_path.stat().st_size,
        "extracted_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "profile": args.profile,
        "engines": {"pymupdf": getattr(fitz, "__version__", "unknown")},
        "gaps": [],
        "unaccounted_pages": [],
    }

    plumber = PdfPlumberSession(pdf_path, enabled=not args.no_pdfplumber)
    manifest["engines"]["pdfplumber"] = "available" if plumber.available else ("disabled" if args.no_pdfplumber else f"unavailable ({plumber.error})")
    manifest["engines"]["ocr"] = "rapidocr_onnxruntime" if ocr.available else f"unavailable ({ocr.error})"
    if plumber.error:
        manifest["gaps"].append(f"pdfplumber unavailable: {plumber.error}")

    try:
        doc = fitz.open(str(pdf_path))
    except Exception as exc:
        manifest.update({"error": f"cannot open PDF: {exc}", "pages": 0, "pages_extracted": 0,
                         "accounted_pages": 0, "coverage_pct": 0.0, "gaps": manifest["gaps"] + [f"open failed: {exc}"]})
        (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        plumber.close()
        return manifest

    if doc.needs_pass and not doc.authenticate(""):
        manifest.update({"error": "encrypted PDF: password required", "pages": doc.page_count,
                         "pages_extracted": 0, "accounted_pages": 0, "coverage_pct": 0.0,
                         "gaps": manifest["gaps"] + ["password-protected PDF; ask the user for an unlocked copy"]})
        (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        plumber.close()
        return manifest
    if doc.needs_pass:
        manifest["gaps"].append("encrypted PDF with empty password opened")

    total = doc.page_count
    page_indices = parse_pages(args.pages, total)
    meta = doc.metadata or {}
    try:
        toc = doc.get_toc(simple=True)
    except Exception:
        toc = []
    manifest["pages_total_in_file"] = total
    manifest["pages_extracted"] = len(page_indices)
    manifest["metadata"] = {k: meta.get(k) for k in ("title", "author", "subject", "keywords", "creator", "producer", "creationDate", "modDate")}
    manifest["bookmarks"] = [{"level": lvl, "title": title, "page": pg} for lvl, title, pg in toc]
    try:
        manifest["embedded_files"] = doc.embfile_names()
    except Exception:
        manifest["embedded_files"] = []

    page_records: list[dict] = []
    md_parts: list[str] = []
    txt_parts: list[str] = []
    ocr_used_count = 0
    render_count = 0
    ocr_budget = args.max_ocr_pages
    language_sample = ""
    engine_counts = {"pymupdf_tables": 0, "pdfplumber_tables": 0, "tables_deduped": 0}

    for pno in page_indices:
        page = doc[pno]
        rec: dict = {"page": pno + 1, "width": round(page.rect.width, 1), "height": round(page.rect.height, 1),
                     "rotation": page.rotation, "flags": []}
        flags: list[str] = rec["flags"]

        # ---- 1. PyMuPDF text layer ------------------------------------------------
        try:
            text = page.get_text("text", sort=True) or ""
        except Exception:
            text = page.get_text("text") or ""
        text = text.replace("\r", "")
        rec["text"] = text
        rec["text_chars"] = len(text.strip())
        alnum = sum(1 for ch in text if ch.isalnum())
        rec["alnum_chars"] = alnum
        if len(language_sample) < 6000:
            language_sample += " " + text[:2000]

        blocks: list[dict] = []
        try:
            d = page.get_text("dict")
            for b in d.get("blocks", []):
                if b.get("type") == 0:
                    btxt = "".join(s.get("text", "") for ln in b.get("lines", []) for s in ln.get("spans", []))
                    if btxt.strip():
                        blocks.append({"bbox": [round(v, 1) for v in b["bbox"]], "text": btxt, "source": "text_layer"})
                elif b.get("type") == 1:
                    blocks.append({"bbox": [round(v, 1) for v in b["bbox"]], "type": "image", "source": "text_layer"})
        except Exception as exc:
            flags.append("block_extract_error")
            manifest["gaps"].append(f"page {pno + 1}: block extraction error {exc}")

        # ---- images / drawings / links -------------------------------------------
        images: list[dict] = []
        image_area = 0.0
        try:
            for img in page.get_images(full=True):
                xref = img[0]
                try:
                    rects = page.get_image_rects(xref)
                except Exception:
                    rects = []
                for r in rects:
                    area = abs(r.width * r.height)
                    image_area += area
                    images.append({"xref": xref, "width_px": img[2], "height_px": img[3],
                                   "bbox": [round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1)],
                                   "area_ratio": round(area / max(1.0, page.rect.width * page.rect.height), 3)})
        except Exception:
            pass
        page_area = max(1.0, page.rect.width * page.rect.height)
        rec["images"] = images
        rec["image_count"] = len(images)
        rec["image_area_ratio"] = round(min(1.0, image_area / page_area), 3)
        try:
            rec["drawings"] = len(page.get_drawings())
        except Exception:
            rec["drawings"] = 0
        try:
            rec["links"] = [{"uri": l.get("uri"), "page": l.get("page")} for l in (page.get_links() or [])]
        except Exception:
            rec["links"] = []
        try:
            rec["annotations"] = len(list(page.annots() or []))
        except Exception:
            rec["annotations"] = 0

        # ---- 2/3. tables: PyMuPDF find_tables + pdfplumber tables ----------------
        tables: list[dict] = []
        seen: set[str] = set()

        def add_table(rows: list[list], engine: str, bbox: list[float] | None) -> None:
            if not _useful_table(rows):
                return
            fp = _table_fingerprint(rows)
            if fp in seen:
                engine_counts["tables_deduped"] += 1
                return
            seen.add(fp)
            ti = len(tables) + 1
            csv_name = f"page_{pno + 1:04d}_t{ti}.csv"
            with (out_dir / "tables" / csv_name).open("w", newline="", encoding="utf-8") as fh:
                csv.writer(fh).writerows([[_clean_cell(c) for c in r] for r in rows])
            tables.append({"index": ti, "engine": engine, "bbox": bbox or [],
                           "rows": len(rows), "cols": max(len(r) for r in rows),
                           "csv": f"tables/{csv_name}",
                           "markdown": rows_to_markdown(rows),
                           "text": "\n".join(" | ".join(_clean_cell(c) for c in r) for r in rows)})

        if not args.no_pymupdf_tables:
            try:
                found = page.find_tables()
                for tbl in (getattr(found, "tables", []) or []):
                    rows = tbl.extract() or []
                    add_table(rows, "pymupdf", [round(float(v), 1) for v in tbl.bbox])
                engine_counts["pymupdf_tables"] = len(tables)
            except Exception as exc:
                manifest["gaps"].append(f"page {pno + 1}: PyMuPDF table detection skipped ({type(exc).__name__})")

        pl = plumber.page(pno)
        if pl.get("error"):
            manifest["gaps"].append(f"page {pno + 1}: {pl['error']}")
        before_pl = len(tables)
        for rows in pl.get("tables", []):
            add_table(rows, "pdfplumber", None)
        engine_counts["pdfplumber_tables"] += max(0, len(tables) - before_pl)
        if pl.get("layout_text"):
            (out_dir / "layout" / f"page_{pno + 1:04d}.txt").write_text(pl["layout_text"], encoding="utf-8")
            rec["layout_text_path"] = f"layout/page_{pno + 1:04d}.txt"
        rec["tables"] = tables
        rec["table_count"] = len(tables)
        if tables:
            flags.append("tables")

        # ---- 4. OCR decision ------------------------------------------------------
        has_visual = rec["image_count"] > 0 or rec["drawings"] > 25 or bool(tables)
        needs_ocr = alnum < args.ocr_min_chars and (has_visual or rec["drawings"] > 0)
        image_heavy = rec["image_area_ratio"] >= args.image_heavy_ratio and rec["image_count"] > 0
        want_ocr = False
        if args.ocr == "always":
            want_ocr = True
        elif args.ocr == "hybrid":
            want_ocr = needs_ocr or image_heavy
        elif args.ocr == "auto":
            want_ocr = needs_ocr
        # 'never' keeps want_ocr False
        ocr_blocks: list[dict] = []
        ocr_error = ""
        ocr_mode = ""
        if needs_ocr:
            flags.append("no_text_layer")
        if image_heavy:
            flags.append("image_heavy")
        if want_ocr and not ocr.available:
            flags.append("ocr_unavailable")
            if needs_ocr:
                manifest["gaps"].append(f"page {pno + 1}: no text layer and OCR unavailable ({ocr.error})")
        elif want_ocr and ocr_budget is not None and ocr_budget <= 0:
            flags.append("ocr_skipped_limit")
            if needs_ocr:
                manifest["gaps"].append(f"page {pno + 1}: OCR skipped by --max-ocr-pages")
        elif want_ocr:
            try:
                with tempfile.TemporaryDirectory() as td:
                    img_path = str(Path(td) / "p.png")
                    page.get_pixmap(dpi=args.ocr_dpi, alpha=False).save(img_path)
                    ocr_blocks = ocr.read(img_path)
                    ocr_mode = "full_page"
            except Exception as exc:
                ocr_error = f"{type(exc).__name__}: {exc}"
            if ocr_budget is not None:
                ocr_budget -= 1
            if ocr_blocks:
                ocr_used_count += 1
                flags.append("ocr")
                # keep OCR reading order top-to-bottom, then left-to-right
                ocr_blocks.sort(key=lambda b: (round(b["bbox"][1] / 8), b["bbox"][0]))
            else:
                flags.append("ocr_empty")
                if ocr_error:
                    manifest["gaps"].append(f"page {pno + 1}: OCR error {ocr_error}")
                if needs_ocr:
                    manifest["gaps"].append(f"page {pno + 1}: OCR returned no text")

        rec["ocr_blocks"] = ocr_blocks
        rec["ocr_text"] = "\n".join(b["text"] for b in ocr_blocks)
        rec["ocr_used"] = bool(ocr_blocks)
        rec["ocr_mode"] = ocr_mode

        # ---- 5. status / accounting ----------------------------------------------
        if rec["text_chars"] >= args.ocr_min_chars and ocr_blocks:
            status = "text_layer+ocr"
        elif rec["text_chars"] >= args.ocr_min_chars:
            status = "text_layer"
        elif ocr_blocks:
            status = "ocr"
        elif rec["text_chars"] > 0:
            status = "sparse_text"
            flags.append("sparse_text")
        elif not has_visual and not images and not text.strip():
            status = "blank"
        else:
            status = "unaccounted"
        rec["status"] = status
        if status == "unaccounted":
            manifest["unaccounted_pages"].append(pno + 1)

        # ---- page render for visual verification ---------------------------------
        want_png = args.render == "all" or (args.render == "auto" and (has_visual or status in ("ocr", "text_layer+ocr", "unaccounted")))
        if want_png:
            png_path = out_dir / "pages_png" / f"page_{pno + 1:04d}.png"
            try:
                page.get_pixmap(dpi=args.render_dpi, alpha=False).save(str(png_path))
                rec["png"] = f"pages_png/{png_path.name}"
                render_count += 1
            except Exception as exc:
                manifest["gaps"].append(f"page {pno + 1}: render failed {exc}")

        # ---- per-page structured record ------------------------------------------
        (out_dir / "pages" / f"page_{pno + 1:04d}.json").write_text(
            json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")

        # ---- document.md / document.txt ------------------------------------------
        md = [f"## Page {pno + 1}"]
        body_text = text.strip()
        if body_text:
            md.append(body_text)
        if ocr_blocks:
            label = "OCR text (page had no usable text layer)" if needs_ocr else "OCR text (image-heavy page, reading order)"
            md.append(f"**{label}:**\n" + "\n".join(b["text"] for b in ocr_blocks))
        for tbl in tables:
            md.append(f"**Table p{pno + 1}-{tbl['index']}** ({tbl['engine']}; CSV: `{tbl['csv']}`)\n\n{tbl['markdown']}")
        if rec.get("png"):
            md.append(f"![page {pno + 1} render]({rec['png']})")
        md_parts.append("\n\n".join(md))
        txt = f"===== PAGE {pno + 1} =====\n{body_text}"
        if ocr_blocks:
            txt += "\n[OCR]\n" + rec["ocr_text"]
        txt_parts.append(txt)

        rec["blocks"] = blocks
        page_records.append({k: v for k, v in rec.items()
                             if k not in ("text", "blocks", "tables", "ocr_blocks", "ocr_text", "images", "links", "layout_text")})

    (out_dir / "document.md").write_text("\n\n---\n\n".join(md_parts) + "\n", encoding="utf-8")
    (out_dir / "document.txt").write_text("\n\n".join(txt_parts) + "\n", encoding="utf-8")

    accounted = sum(1 for r in page_records if r["status"] != "unaccounted")
    unacc = manifest["unaccounted_pages"]
    manifest.update({
        "language_guess": guess_language(language_sample),
        "pages_extracted": len(page_indices),
        "accounted_pages": accounted,
        "unaccounted_pages": unacc,
        "coverage_pct": round(100.0 * accounted / max(1, len(page_indices)), 2),
        "pages_with_tables": sum(1 for r in page_records if r["table_count"]),
        "tables_total": sum(r["table_count"] for r in page_records),
        "pages_ocr": ocr_used_count,
        "pages_rendered": render_count,
        "page_status_counts": {s: sum(1 for r in page_records if r["status"] == s)
                               for s in sorted({r["status"] for r in page_records})},
        "engine_table_counts": engine_counts,
        "pages": page_records,
        "outputs": {"manifest": "manifest.json", "markdown": "document.md", "text": "document.txt",
                    "pages_dir": "pages", "renders_dir": "pages_png", "tables_dir": "tables", "layout_dir": "layout"},
        "elapsed_seconds": round(time.time() - t0, 1),
    })
    if unacc:
        manifest["gaps"].append(
            f"{len(unacc)} page(s) have visual content but no readable text and were not OCR-processed: "
            f"{unacc[:25]}. Renders are in pages_png; re-run with --ocr always, raise --max-ocr-pages, "
            f"or supply a text-based copy. Do not treat the digest as complete until these pages are reviewed.")
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    doc.close()
    plumber.close()
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Full-fidelity PDF extractor for filing documents (US and IDX).")
    ap.add_argument("inputs", nargs="+", help="PDF file(s)")
    ap.add_argument("--out", default="lorn-output/_sources", help="output root directory")
    ap.add_argument("--profile", choices=["auto", "idx", "us"], default="auto")
    ap.add_argument("--ocr", choices=["hybrid", "auto", "always", "never"], default="hybrid",
                    help="hybrid (default): OCR no-text and image-heavy pages; auto: only no-text pages; always: every page; never: off")
    ap.add_argument("--max-ocr-pages", type=int, default=60, help="cap OCR pages per file (0 = unlimited)")
    ap.add_argument("--ocr-min-chars", type=int, default=15, help="fewer alphanumerics than this counts as no usable text")
    ap.add_argument("--image-heavy-ratio", type=float, default=0.35, help="image area share that triggers hybrid OCR")
    ap.add_argument("--ocr-dpi", type=int, default=150)
    ap.add_argument("--render", choices=["auto", "all", "none"], default="auto")
    ap.add_argument("--render-dpi", type=int, default=110)
    ap.add_argument("--pages", default=None, help="1-based range, e.g. 1-20,45")
    ap.add_argument("--no-pdfplumber", action="store_true", help="disable pdfplumber layout text and table fallback")
    ap.add_argument("--no-pymupdf-tables", action="store_true", help="disable PyMuPDF table detection")
    ap.add_argument("--json", action="store_true", help="print the summary as JSON")
    args = ap.parse_args(argv)
    if args.max_ocr_pages == 0:
        args.max_ocr_pages = None

    out_root = Path(args.out)
    out_root.mkdir(parents=True, exist_ok=True)
    ocr = OcrEngine()
    worst = 0
    summaries = []
    for raw in args.inputs:
        p = Path(raw)
        if not p.exists():
            print(f"[extract_pdf] missing file: {p}", file=sys.stderr)
            worst = max(worst, 2)
            continue
        m = extract_one(p, out_root, args, ocr)
        summaries.append(m)
        if m.get("error") or m.get("unaccounted_pages"):
            worst = max(worst, 3 if m.get("unaccounted_pages") else 2)
        elif (m.get("coverage_pct") or 0) < 100:
            worst = max(worst, 3)
        if not args.json:
            print(f"[extract_pdf] {p.name}: pages={m.get('pages_extracted')} accounted={m.get('accounted_pages')} "
                  f"coverage={m.get('coverage_pct')}% tables={m.get('tables_total')} ocr_pages={m.get('pages_ocr')} "
                  f"rendered={m.get('pages_rendered')} language={m.get('language_guess')} -> {out_root / p.stem}")
            for g in (m.get("gaps") or [])[:5]:
                print(f"[extract_pdf]   gap: {g}", file=sys.stderr)
    if args.json:
        print(json.dumps([{k: m.get(k) for k in ("file_name", "pages_extracted", "accounted_pages", "coverage_pct",
                                                  "tables_total", "pages_ocr", "pages_rendered", "language_guess",
                                                  "unaccounted_pages", "gaps", "error")} for m in summaries], ensure_ascii=False, indent=1))
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
