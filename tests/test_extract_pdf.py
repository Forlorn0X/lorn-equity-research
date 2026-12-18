"""Tests for scripts/extract_pdf.py and scripts/idx_layout.py on the synthetic IDX fixture."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from conftest import FIXTURE_PDF, ROOT, SCRIPTS, run_script

sys.path.insert(0, str(SCRIPTS))
import idx_layout  # noqa: E402


def test_fixture_exists_and_has_pages():
    assert FIXTURE_PDF.exists() and FIXTURE_PDF.stat().st_size > 5000


def test_extract_pdf_full_coverage_on_fixture(tmp_path):
    proc = run_script("extract_pdf.py", str(FIXTURE_PDF), "--out", str(tmp_path), "--render", "none", timeout=300)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out_dir = tmp_path / FIXTURE_PDF.stem
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == "lorn.pdf-extract/2.0"
    assert manifest["pages_total_in_file"] >= 3
    assert manifest["accounted_pages"] == manifest["pages_extracted"] == manifest["pages_total_in_file"]
    assert manifest["coverage_pct"] == 100.0
    assert manifest.get("unaccounted_pages") == []
    # A scanned page is handled by OCR in hybrid mode and recorded as such.
    assert manifest.get("pages_ocr", 0) >= 1
    for name in ("document.md", "document.txt", "pages", "tables", "layout", "pages_png"):
        assert (out_dir / name).exists(), name
    # Every extracted page has a JSON record.
    page_files = sorted((out_dir / "pages").glob("page_*.json"))
    assert len(page_files) == manifest["pages_extracted"]
    # Tables were harvested where present (pdfplumber/PyMuPDF) or flagged as none.
    assert "tables_total" in manifest


def test_extract_pdf_missing_file_exits_2(tmp_path):
    proc = run_script("extract_pdf.py", str(tmp_path / "does-not-exist.pdf"), "--out", str(tmp_path / "o"))
    assert proc.returncode == 2


def test_idx_layout_value_rows_and_gate():
    """On the text-layer statement pages every word must land in a structured row."""
    res = idx_layout.extract(FIXTURE_PDF, "1-2")
    assert res["gate"]["passed"] is True, res["gate"]
    assert res["gate"]["word_coverage_pct"] == 100.0
    rows = [r for pg in res["pages"] for r in pg["rows"] if r["kind"] == "row"]
    assert rows, "no value rows rebuilt from the statement pages"
    assert all(r["values"] for r in rows)


def test_idx_layout_cli_reports_scanned_pages(tmp_path):
    """The placeholder/scan-heavy pages must fail the completeness gate loudly (exit 3)."""
    proc = run_script("idx_layout.py", str(FIXTURE_PDF), "--out", str(tmp_path))
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert "gate=FAIL" in proc.stdout
    out = list(tmp_path.glob("*_idx_rows.json"))
    assert out, "structured rows JSON not written"
    data = json.loads(out[0].read_text(encoding="utf-8"))
    assert data["gate"]["passed"] is False
    assert data["gate"]["scanned_pages"], "the fixture should contain scanned pages"
    assert data["gate"]["word_coverage_pct"] == 100.0  # the text-layer pages themselves are fully captured
    scanned = [pg["page"] for pg in data["pages"] if pg.get("scanned")]
    assert scanned == data["gate"]["scanned_pages"]
