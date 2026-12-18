# Install — Codex

1. Copy the whole `lorn-equity-research` folder into the skills directory your Codex / ChatGPT-agent runtime reads (commonly `~/.codex/skills/lorn-equity-research/`; some builds use a project-level `.codex/skills/` folder — if your build uses a different path, point it at the folder containing `SKILL.md`).
2. The skill is plain Markdown, JSON and Python; there is no Codex-specific plugin, no MCP server and no slash command.
3. Install the Python packages: `pip install openpyxl pdfplumber pymupdf matplotlib markdown` (add `formulas` for the pure-Python recalculation fallback, `rapidocr_onnxruntime` for OCR of scanned IDX PDFs, `pymupdf4llm` optionally). Chrome or Edge for PDF rendering.
4. Run the scripts from the skill folder or with paths relative to it: `python scripts/extract_pdf.py ...`, `python scripts/build_model.py ...`.
5. Verify with `python scripts/lint_skill.py --root <installed folder>` and a prompt such as "Use Lorn Equity Research to start coverage of ACME from examples/acme/Lorn_ACME_20261218/analysis.json".

The skill works with the shell tool in a sandbox that allows running local Python on the working directory. It makes no network calls itself.
