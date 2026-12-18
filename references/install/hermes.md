# Install — Hermes

1. Copy the whole `lorn-equity-research` folder into the skills directory your Hermes runtime reads (often `~/.hermes/skills/lorn-equity-research/`; if your build uses a different folder, use its skills path — the entry point is `SKILL.md` at the folder root).
2. The skill uses only portable YAML frontmatter (`name`, `description`, `license`) and plain Python scripts. No slash commands, no MCP dependency, no Office JS.
3. Install dependencies: `pip install openpyxl pdfplumber pymupdf matplotlib markdown` (optional: `formulas`, `rapidocr_onnxruntime`, `pymupdf4llm`). For PDF output, Chrome or Edge must be installed; the renderer uses headless Chrome/Edge and writes the PDF locally. LibreOffice is optional for recalculation.
4. Run: `python scripts/extract_pdf.py filing.pdf --out sources/extract/filing` and the other scripts listed in `SKILL.md`. If Hermes runs in a container without a browser, the Markdown deliverables are complete; render PDFs on a machine with Chromium or Edge installed.
5. Verify with `python scripts/lint_skill.py --root <installed folder>`. Keep the folder name `lorn-equity-research`.
