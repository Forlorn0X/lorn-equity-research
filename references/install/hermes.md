# Install — Hermes

**Fastest route:** paste this into Hermes:

```text
Clone this skill into your Hermes skills folder as lorn-equity-research, then read its SKILL.md and get it ready to use: https://github.com/Forlorn0X/lorn-equity-research.git
```

Or install by hand:

1. Clone or copy the whole `lorn-equity-research` folder into the skills directory your Hermes runtime reads (often `~/.hermes/skills/lorn-equity-research/`; if your build uses a different folder, use its skills path; the entry point is `SKILL.md` at the folder root). Clone: `git clone https://github.com/Forlorn0X/lorn-equity-research.git ~/.hermes/skills/lorn-equity-research`.
2. The skill uses only portable YAML frontmatter (`name`, `description`, `license`) and plain Python scripts. No slash commands, no MCP dependency, no Office JS.
3. Install dependencies: `pip install -r requirements.txt` (Chrome or Edge is needed for PDF output; LibreOffice is optional for recalculation).
4. Run: `python scripts/extract_pdf.py filing.pdf --out sources/extract/filing` and the other scripts listed in `SKILL.md`. If Hermes runs in a container without a browser, the Markdown deliverables are complete; render PDFs on a machine with Chromium or Edge installed.
5. Verify with `python scripts/lint_skill.py --root <installed folder>`. Keep the folder name `lorn-equity-research`.
