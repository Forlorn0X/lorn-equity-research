# Install — Codex

**Fastest route:** paste this into Codex:

```text
Clone this skill into your Codex skills folder as lorn-equity-research, then read its SKILL.md and get it ready to use: https://github.com/Forlorn0X/lorn-equity-research.git
```

Or install by hand:

1. Clone or copy the whole `lorn-equity-research` folder into the skills directory your Codex / ChatGPT-agent runtime reads (commonly `~/.codex/skills/lorn-equity-research/`; some builds use a project-level `.codex/skills/` folder; if your build uses a different path, point it at the folder containing `SKILL.md`). Clone: `git clone https://github.com/Forlorn0X/lorn-equity-research.git ~/.codex/skills/lorn-equity-research`.
2. The skill is plain Markdown, JSON and Python; there is no Codex-specific plugin, no MCP server and no slash command.
3. Install the Python packages: `pip install -r requirements.txt` (Chrome or Edge is needed for PDF rendering; LibreOffice is optional for recalculation).
4. Run the scripts from the skill folder or with paths relative to it: `python scripts/extract_pdf.py ...`, `python scripts/build_model.py ...`.
5. Verify with `python scripts/lint_skill.py --root <installed folder>` and a prompt such as "Use Lorn Equity Research to start coverage of ACME from examples/acme/Lorn_ACME_20261218/analysis.json".

The skill works with the shell tool in a sandbox that allows running local Python on the working directory. The classic scripts make no network calls themselves; the opt-in batch script `fetch_sources.py` is the one exception.
