"""Tests for scripts/idx_layout.py (IDX word-geometry row rebuilder).

Builds a small synthetic IDX-style statement PDF with borderless, right-aligned
columns (the shape that makes generic table finders merge rows on real filings),
then checks the rebuilt rows and the completeness gate.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import idx_layout  # noqa: E402


def right_text(page, x_right, y, text, size=9):
    w = pymupdf.get_text_length(text, fontname="helv", fontsize=size)
    page.insert_text((x_right - w, y), text, fontname="helv", fontsize=size)


def build_statement(path: Path) -> None:
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    p.insert_text((60, 60), "PT CONTOH SEJAHTERA Tbk", fontname="hebo", fontsize=11)
    p.insert_text((60, 76), "CONSOLIDATED STATEMENTS OF FINANCIAL POSITION", fontname="hebo", fontsize=10)
    p.insert_text((60, 90), "31 December 2025 and 2024", fontname="helv", fontsize=9)
    p.insert_text((60, 104), "(Expressed in millions of Rupiah)", fontname="helv", fontsize=9)
    right_text(p, 380, 126, "Notes", 8)
    right_text(p, 470, 126, "2025", 8)
    right_text(p, 540, 126, "2024", 8)
    notes_x = 340

    def row(y, label, note, v1, v2):
        if label:
            p.insert_text((60 if not label.startswith(" ") else 72, y), label.strip(), fontname="helv", fontsize=9)
        if note:
            p.insert_text((notes_x, y), note, fontname="helv", fontsize=9)
        if v1:
            right_text(p, 470, y, v1)
        if v2:
            right_text(p, 540, y, v2)

    row(150, "Cash", "2b,4", "25,305,031", "29,315,878")
    row(166, "Loans receivable - net of allowance for", "2g,12,37,", None, None)
    row(182, " impairment losses (2024: Rp 1,000)", "42,45", "940,481,200", "868,686,210")
    row(198, "Prepaid expenses", "15", "1,713,699", "969,926")
    row(214, "Net income from transaction at fair value", None, None, None)
    row(227, " through profit or loss", "2af,31", "4,007,144", "2,854,529")
    row(246, "TOTAL ASSETS", None, "1,586,828,536", "1,449,301,328")
    p.insert_text((60, 270), "The accompanying notes form an integral part of these statements.", fontname="helv", fontsize=8)

    # Page 2: image-only "scanned" page, must be flagged, never silently dropped
    p2 = doc.new_page(width=595, height=842)
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 120), False)
    pix.clear_with(230)
    p2.insert_image(pymupdf.Rect(40, 60, 555, 360), pixmap=pix)
    doc.save(str(path), garbage=3, deflate=True)
    doc.close()


class IdxLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.pdf = Path(cls.tmp.name) / "contoh_statement.pdf"
        build_statement(cls.pdf)
        cls.full = idx_layout.extract(cls.pdf)
        cls.page1 = next(pg for pg in cls.full["pages"] if pg["page"] == 1)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def rows_by_label(self, prefix):
        for r in self.page1["rows"]:
            if r["kind"] == "row" and r["label"].startswith(prefix):
                return r
        self.fail(f"row starting {prefix!r} not found in {[r['label'] for r in self.page1['rows']]}")

    def test_two_value_columns_detected(self):
        cols = self.page1["columns"]
        self.assertEqual(len(cols), 2, cols)
        self.assertAlmostEqual(cols[0], 470.0, delta=2.0)
        self.assertAlmostEqual(cols[1], 540.0, delta=2.0)

    def test_cash_row_values_and_note(self):
        r = self.rows_by_label("Cash")
        self.assertEqual(r["values"], ["25,305,031", "29,315,878"])
        self.assertEqual(r["note"], "2b,4")

    def test_wrapped_label_and_wrapped_note_merge(self):
        r = self.rows_by_label("Loans receivable")
        self.assertIn("impairment losses (2024: Rp 1,000)", r["label"])
        self.assertEqual(r["values"], ["940,481,200", "868,686,210"])
        self.assertEqual(r["note"], "2g,12,37, 42,45")
        n = self.rows_by_label("Net income from transaction")
        self.assertIn("through profit or loss", n["label"])
        self.assertEqual(n["values"], ["4,007,144", "2,854,529"])
        self.assertEqual(n["note"], "2af,31")

    def test_small_note_ref_and_totals(self):
        r = self.rows_by_label("Prepaid expenses")
        self.assertEqual(r["values"], ["1,713,699", "969,926"])
        self.assertEqual(r["note"], "15")
        t = self.rows_by_label("TOTAL ASSETS")
        self.assertEqual(t["values"], ["1,586,828,536", "1,449,301,328"])

    def test_gate_passes_on_text_page(self):
        res = idx_layout.extract(self.pdf, "1")
        g = res["gate"]
        self.assertTrue(g["passed"], g)
        self.assertEqual(g["missing_words"], [])
        self.assertEqual(g["scanned_pages"], [])
        self.assertEqual(g["word_coverage_pct"], 100.0)

    def test_gate_flags_scanned_page(self):
        g = self.full["gate"]
        self.assertFalse(g["passed"])
        self.assertEqual(g["scanned_pages"], [2])
        self.assertEqual(g["missing_words"], [])
        self.assertEqual(g["word_coverage_pct"], 100.0)

    def test_cli_writes_json_and_markdown(self):
        out = Path(self.tmp.name) / "out"
        code = idx_layout.main([str(self.pdf), "--out", str(out), "--pages", "1"])
        self.assertEqual(code, 0)
        self.assertTrue((out / "contoh_statement_idx_rows.json").exists())
        md = (out / "contoh_statement_idx_rows.md").read_text(encoding="utf-8")
        self.assertIn("| Cash | 2b,4 | 25,305,031 | 29,315,878 |", md)
        self.assertIn("Completeness gate:** PASS", md)


if __name__ == "__main__":
    unittest.main()
