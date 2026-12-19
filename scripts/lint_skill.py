#!/usr/bin/env python3
"""Lint the Lorn Equity Research skill package for portability and completeness.

Usage:
    python lint_skill.py [--root DIR] [--json]
Exit codes: 0 pass, 1 errors.
"""
from __future__ import annotations

import argparse
import json
import py_compile
import re
import sys
import tempfile
from pathlib import Path

REQUIRED_FILES = [
    "SKILL.md", "README.md", "NOTICE.md", "DECISIONS.md", "requirements.txt",
    "assets/schema/analysis.schema.json",
    "references/data-sourcing.md", "references/data-sourcing-idx.md", "references/glossary-id.md",
    "references/analysis-lenses.md", "references/financial-model-spec.md", "references/valuation-methods.md",
    "references/report-standard.md", "references/brief-standard.md", "references/filing-digest-standard.md",
    "references/update-standard.md", "references/peer-screen.md", "references/risk-and-compliance.md",
    "references/sector-packs/banks.md", "references/sector-packs/insurers.md", "references/sector-packs/reits.md",
    "references/install/claude-code.md", "references/install/codex.md", "references/install/opencode.md",
    "references/install/hermes.md", "references/install/antigravity.md",
    "assets/templates/report.md", "assets/templates/brief.md", "assets/templates/filing-digest.md",
    "assets/templates/update-note.md", "assets/templates/assumptions.example.json",
    "assets/templates/company-idx.example.json",
    "scripts/extract_pdf.py", "scripts/build_model.py", "scripts/recalc.py", "scripts/validate_model.py",
    "scripts/build_charts.py", "scripts/render_pdf.py", "scripts/check_outputs.py", "scripts/update_run.py",
    # Batch fast path (opt-in).  New files since 1.1; add only when present so an older checkout still lints.
    *[p for p in (
        "scripts/_step.py", "scripts/bootstrap.py", "scripts/fetch_sources.py", "scripts/extract_facts.py",
        "scripts/explore.py", "scripts/pipeline.py", "references/batch-pipeline.md",
    ) if (Path(__file__).resolve().parents[1] / p).exists()],
]
FORBIDDEN_SKILL_PATTERNS = [
    (r"allowed-tools\s*:", "Claude-only frontmatter 'allowed-tools'"),
    (r"argument-hint\s*:", "Claude-only frontmatter 'argument-hint'"),
    (r"disable-model-invocation\s*:", "Claude-only frontmatter flag"),
    (r"^\s*/[a-z][a-z0-9-]+\s*$", "slash-command style invocation"),
    (r"Office\.context|Excel\.run|Word\.run|OfficeExtension", "Office JS dependency"),
    (r"<command-name>|/plugin\s|claude\s+--", "Claude-specific runtime syntax"),
    (r"@import\s", "unsupported @import syntax"),
]
SKILL_MAX_LINES = 500


def lint(root: Path) -> dict:
    findings: list[dict] = []

    def add(sev, area, msg, path=""):
        findings.append({"severity": sev, "area": area, "message": msg, "path": str(path)})

    if not (root / "SKILL.md").exists():
        add("Error", "structure", "SKILL.md is missing", root)
        return _finish(findings)
    skill = (root / "SKILL.md").read_text(encoding="utf-8")
    lines = skill.splitlines()
    if len(lines) > SKILL_MAX_LINES:
        add("Error", "budget", f"SKILL.md is {len(lines)} lines; the budget is {SKILL_MAX_LINES}")
    if not skill.startswith("---"):
        add("Error", "frontmatter", "SKILL.md must start with YAML frontmatter")
    else:
        end = skill.find("\n---", 3)
        fm = skill[3:end] if end > 0 else ""
        fields = dict(re.findall(r"^([A-Za-z_-]+):\s*(.*)$", fm, flags=re.MULTILINE))
        if fields.get("name", "").strip() != "lorn-equity-research":
            add("Error", "frontmatter", f"name must be 'lorn-equity-research', found {fields.get('name')!r}")
        desc = fields.get("description", "").strip()
        if len(desc) < 80:
            add("Error", "frontmatter", "description is too short to route reliably (minimum 80 characters)")
        if len(desc) > 1024:
            add("Error", "frontmatter", f"description is {len(desc)} characters; keep it under 1024")
        for trigger in ("equity research", "IDX", "DCF", "Excel"):
            if trigger.lower() not in desc.lower() and trigger.lower() not in skill[:4000].lower():
                add("Warning", "routing", f"trigger term {trigger!r} not visible in frontmatter or opening section")
        for key in fields:
            if key not in ("name", "description", "license", "metadata", "version"):
                add("Warning", "frontmatter", f"non-portable frontmatter key {key!r}")
    for pat, why in FORBIDDEN_SKILL_PATTERNS:
        for m in re.finditer(pat, skill, flags=re.MULTILINE | re.IGNORECASE):
            add("Error", "portability", f"SKILL.md contains {why}: {m.group(0)[:60]!r}")
    for req in REQUIRED_FILES:
        if not (root / req).exists():
            add("Error", "structure", f"required file missing: {req}")
    # Markdown links resolve
    link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    for md in [root / "SKILL.md", root / "README.md", *sorted((root / "references").rglob("*.md")), *sorted((root / "assets" / "templates").glob("*.md"))]:
        if not md.exists():
            continue
        text = md.read_text(encoding="utf-8", errors="replace")
        for target in link_re.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            clean = target.split("#")[0].strip()
            if not clean:
                continue
            if md.parent.name == "templates" and clean.startswith("charts/"):
                continue  # run-relative chart paths in templates, resolved in the run folder
            if not (md.parent / clean).exists():
                add("Warning", "links", f"{md.relative_to(root)}: broken link {target!r}")
    # Python scripts compile
    for py in sorted((root / "scripts").glob("*.py")):
        try:
            with tempfile.TemporaryDirectory() as td:
                py_compile.compile(str(py), cfile=str(Path(td) / "x.pyc"), doraise=True)
        except Exception as exc:
            add("Error", "scripts", f"{py.name} does not compile: {exc}")
    # Schema sanity and example validation (dependency-free core checks)
    schema_path = root / "assets/schema/analysis.schema.json"
    if schema_path.exists():
        try:
            schema = json.loads(schema_path.read_text(encoding="utf-8"))
            if schema.get("$schema") and "2020-12" not in schema.get("$schema", ""):
                add("Warning", "schema", "schema is not JSON Schema 2020-12")
            props = schema.get("properties", {})
            for key in ("company", "run", "sources", "history", "analysis", "assumptions", "peers", "valuation", "gaps"):
                if key not in props:
                    add("Error", "schema", f"schema is missing top-level property {key!r}")
            seg = props.get("history", {}).get("properties", {}).get("segments", {})
            if seg.get("properties", {}).get("names", {}).get("maxItems") != 3:
                add("Warning", "schema", "history.segments.names maxItems should be 3 to match the model layout")
            if "example" in schema and isinstance(schema["example"], dict):
                for key in ("company", "history", "valuation"):
                    if key not in schema["example"]:
                        add("Warning", "schema", f"schema example is missing {key!r}")
        except Exception as exc:
            add("Error", "schema", f"analysis.schema.json is not valid JSON: {exc}")
    ex = root / "examples/acme/Lorn_ACME_20261218/analysis.json"
    if ex.exists():
        try:
            a = json.loads(ex.read_text(encoding="utf-8"))
            for key in ("company", "run", "sources", "history", "analysis", "assumptions", "peers", "valuation", "gaps"):
                if key not in a:
                    add("Error", "example", f"example analysis.json is missing {key!r}")
            if len(a.get("history", {}).get("periods", [])) != 3:
                add("Error", "example", "example history.periods must have 3 entries")
            if len(a.get("history", {}).get("forecastYears", [])) != 5:
                add("Error", "example", "example history.forecastYears must have 5 entries")
        except Exception as exc:
            add("Warning", "example", f"example analysis.json unreadable: {exc}")
    return _finish(findings)


def _finish(findings: list[dict]) -> dict:
    errors = sum(1 for f in findings if f["severity"] == "Error")
    warnings = sum(1 for f in findings if f["severity"] == "Warning")
    return {"status": "pass" if errors == 0 else "fail", "errors": errors, "warnings": warnings, "findings": findings}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Lint the Lorn Equity Research skill package.")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    res = lint(Path(args.root).resolve())
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"[lint] {res['status'].upper()}: {res['errors']} errors, {res['warnings']} warnings")
        for f in res["findings"]:
            print(f"  [{f['severity']}] {f['area']}: {f['message']}")
    return 0 if res["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
