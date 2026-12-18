"""Builds synthetic filing PDFs used by the tests. No real company data."""
from __future__ import annotations

import sys
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE / "fixtures" / "filings"


def _font(size: int = 30):
    for name in ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def build_sample_pdf(path: Path) -> None:
    doc = fitz.open()
    # Page 1: text layer, Indonesian narrative with figures
    p = doc.new_page(width=595, height=842)
    lines = [
        "PT CONTOH SEJAHTERA Tbk",
        "Laporan Keuangan Konsolidasian - 31 Desember 2024",
        "Pendapatan usaha naik 12,5% menjadi Rp 1.250.000 juta dari Rp 1.111.111 juta.",
        "Laba bersih tahun berjalan sebesar Rp 185.400 juta (2023: Rp 162.000 juta).",
        "Total aset Rp 3.100.000 juta; total liabilitas Rp 1.750.000 juta; ekuitas Rp 1.350.000 juta.",
        "Arus kas dari aktivitas operasi Rp 240.000 juta. Belanja modal Rp 95.000 juta.",
    ]
    y = 72
    for ln in lines:
        p.insert_text((56, y), ln, fontsize=11)
        y += 22

    # Page 2: table drawn with lines, so find_tables can detect it
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((56, 60), "Laba Rugi dan Posisi Keuangan (dalam juta Rupiah)", fontsize=12)
    x0, y0, cw, rh = 56, 90, 120, 24
    rows = [["Pos", "2024", "2023"], ["Pendapatan", "1.250.000", "1.111.111"],
            ["Beban pokok", "(875.000)", "(780.000)"], ["Laba bruto", "375.000", "331.111"],
            ["Laba bersih", "185.400", "162.000"]]
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            rect = fitz.Rect(x0 + c * cw, y0 + r * rh, x0 + (c + 1) * cw, y0 + (r + 1) * rh)
            p2.draw_rect(rect, color=(0, 0, 0), width=0.8)
            p2.insert_text((rect.x0 + 4, rect.y0 + 16), val, fontsize=9)

    # Page 3: image only (scanned-looking page) for OCR fallback
    p3 = doc.new_page(width=595, height=842)
    img = Image.new("RGB", (1200, 500), "white")
    d = ImageDraw.Draw(img)
    d.text((30, 30), "SCANNED PAGE - LAPORAN TAHUNAN 2024", fill="black", font=_font(36))
    d.text((30, 110), "Laba bersih Rp 185.400 juta", fill="black", font=_font(36))
    d.text((30, 190), "Total ekuitas Rp 1.350.000 juta", fill="black", font=_font(36))
    tmp = path.with_suffix(".page3.png")
    img.save(tmp)
    p3.insert_image(fitz.Rect(40, 60, 555, 280), filename=str(tmp))
    tmp.unlink(missing_ok=True)

    # Page 4: deliberately blank
    doc.new_page(width=595, height=842)

    doc.set_metadata({"title": "PT Contoh Sejahtera Tbk Laporan Keuangan 2024", "author": "PT Contoh", "producer": "Lorn test fixture"})
    doc.set_toc([[1, "Laporan Keuangan", 1], [1, "Tabel", 2], [1, "Lampiran", 3]])
    doc.save(str(path), garbage=3, deflate=True)
    doc.close()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / "sample_idx_filing.pdf"
    build_sample_pdf(target)
    print("wrote", target, target.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
