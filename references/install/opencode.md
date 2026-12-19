# Install — OpenCode

**Fastest route:** paste this into OpenCode:

```text
Clone this skill into your OpenCode skills folder as lorn-equity-research, then read its SKILL.md and get it ready to use: https://github.com/Forlorn0X/lorn-equity-research.git
```

Or install by hand:

1. Clone or copy the whole `lorn-equity-research` folder into an OpenCode skills directory:
   - project: `<project>/.opencode/skills/lorn-equity-research/`
   - global: `~/.config/opencode/skills/lorn-equity-research/`
   - clone: `git clone https://github.com/Forlorn0X/lorn-equity-research.git ~/.config/opencode/skills/lorn-equity-research`
   (If your OpenCode version scans another path, place the folder wherever it discovers `SKILL.md` files; the skill itself is path-independent.)
2. Confirm `SKILL.md` exists at the folder root with `name: lorn-equity-research` in YAML frontmatter. OpenCode reads the same portable `name`/`description` fields.
3. Dependencies: `pip install -r requirements.txt` (Chrome or Edge renders PDFs; LibreOffice is optional for recalculation). Everything runs through the normal bash/powershell tool; no MCP server, slash command or plugin is required.
4. Verify: `python scripts/lint_skill.py --root <installed folder>`; then in OpenCode ask "Run Lorn Equity Research on this filing" and attach or point to the PDF.
5. The three source skills are not needed at runtime; this folder is self-contained.
