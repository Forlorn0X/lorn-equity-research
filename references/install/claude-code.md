# Install — Claude Code

1. Copy the whole `lorn-equity-research` folder (including `scripts/`, `references/`, `assets/`) into one of Claude Code's skill directories:
   - personal: `~/.claude/skills/lorn-equity-research/`
   - project: `<your project>/.claude/skills/lorn-equity-research/`
2. Confirm the entry point is `SKILL.md` at the folder root and that the frontmatter `name` is `lorn-equity-research`.
3. No slash command, plugin or MCP server is needed; the skill deliberately uses only portable `name`, `description` and `license` frontmatter.
4. Optional: `pip install -r requirements.txt` (or install `openpyxl`, `pdfplumber`, `pymupdf`, `matplotlib`, `markdown`; `formulas`, `rapidocr_onnxruntime`, `pymupdf4llm` add fallbacks/OCR). LibreOffice is optional for recalculation; Chrome or Edge is used for PDF rendering.
5. Verify: `python scripts/lint_skill.py --root <installed folder>` then ask Claude Code a question such as "Run Lorn Equity Research on ACME using the example analysis.json".

If your Claude Code build uses a different skills path, point it at the folder containing `SKILL.md`.
