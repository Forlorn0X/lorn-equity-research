# Install — Antigravity

1. Copy the whole `lorn-equity-research` folder into the skills directory your Antigravity workspace/agent reads (commonly `.agent/skills/lorn-equity-research/` inside the project, or the user-level Antigravity skills folder; if your build uses another path, point it at the folder containing `SKILL.md`).
2. The skill is portable: portable YAML frontmatter only, Markdown + JSON + Python, no Claude-only syntax, no slash commands, no MCP server, no Office JS.
3. Install Python dependencies in the workspace environment: `pip install openpyxl pdfplumber pymupdf matplotlib markdown` (optional `formulas`, `rapidocr_onnxruntime`, `pymupdf4llm`). PDF rendering needs Chrome or Edge on the machine; if only a browserless environment is available, the Markdown deliverables are still complete and PDFs can be rendered later.
4. Run scripts from the skill folder: `python scripts/build_model.py analysis.json --out <run dir>` and the rest of the pipeline in `SKILL.md`. All outputs go to `lorn-output/<TICKER>/<YYYY-MM-DD>/` in the working directory.
5. Verify: `python scripts/lint_skill.py --root <installed folder>`; then ask Antigravity to "Use Lorn Equity Research on <ticker>".
