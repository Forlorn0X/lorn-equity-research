# Batch pipeline (opt-in fast path)

Five idempotent, self-checking scripts collapse the manual steps of a run. Every
script prints one machine-readable `@@lorn-step` marker line on stdout; the human
log goes to stderr. The contract is [docs/pipeline-contract.md](../docs/pipeline-contract.md).

The step-by-step phases in `SKILL.md` stay the default. Use this path when the
user opts in with "batch", "fast path" or "pipeline". Analysis and writing are
still yours: the scripts fetch, extract, compute, render and check, but they
never invent a thesis or edit `analysis.json`.

## Exit codes (every script)

| Exit | Marker `status` | Meaning |
|---|---|---|
| 0 | `ok` | Step passed; warnings may still be present |
| 2 | `failed` | Bad input (missing file, unknown key, bad flag) |
| 3 | `failed` | A gate failed; outputs of that gate were not written |
| 4 | `partial` | Something optional was missing (packages, browser, verified pages) |

Marker line (always the last stdout line):

```
@@lorn-step {"contract":"lorn.step/1","script":"explore","status":"ok","counts":{...},"warnings":[...],"artifacts":[...],"duration_s":0.02}
```

Read `status` first, then `counts` and `warnings`; Critical gate findings are
listed in `warnings`.

## Order of a run

```bash
RUN=lorn-output/NVDA/2026-12-19
python scripts/bootstrap.py --run "$RUN"               # report only; --install to pip install
# write "$RUN/sources.yaml": - id, url, filename (one list item per source)
python scripts/fetch_sources.py --run "$RUN"           # download + text + verified page splits
# read the sources, then write "$RUN/analysis.json" and the Markdown reports
python scripts/extract_facts.py --run "$RUN"           # facts.csv + quotes.json with page citations
python scripts/explore.py --run "$RUN" --grid beta=1.8,2.1,2.36,2.6
python scripts/explore.py --run "$RUN" --solve exitMultiple --solve-value 150
python scripts/pipeline.py build "$RUN"                # build -> recalc -> validate (no auto-patch)
python scripts/pipeline.py docs "$RUN"                 # lint text -> charts -> PDFs -> page counts -> check
python scripts/pipeline.py ship "$RUN"                 # copy to Downloads (or --to DIR) + re-check the copy
```

## bootstrap.py

`bootstrap.py [--run DIR] [--install] [--requirements PATH] [--env-json PATH] [--deep-ocr]`

Reports Python, required packages, LibreOffice, a Chromium browser and OCR. It
installs nothing unless `--install` is given (then `pip install -r requirements.txt`
and re-check). Missing packages → exit 4. With `--run` it creates `sources/` and
`.lorn/` and writes `.lorn/env.json`.

## fetch_sources.py

`fetch_sources.py --run RUN [--config PATH] [--only a,b] [--force] [--no-extract] [--force-extract] [--timeout N]`

Reads `sources.yaml` (a list of `{id, url, filename}`; PDF or HTML). Downloads
concurrently through one polite client: SEC hosts stay at or below 10 requests
per second, every request carries a contact User-Agent (`LORN_USER_AGENT`
overrides the default `LornEquityResearch/1.0 research@lorn.example`), and
429/503 responses are retried with backoff. Re-running downloads nothing while
the URL and SHA-256 still match.

Derived files live under `sources/extract/<id>/`: `<stem>.txt` (HTML converted
to text), `<stem>.pages.json` and `<stem>.pages.text.json` (page splits whose
printed page numbers were verified against the text). If fewer than 80 % of the
pages can be verified the step ends `partial` (exit 4). `sources/index.json` is
written only by this script; it wraps the source records as
`{"extractor_version", "checked_at", "sources": [...]}`.

## extract_facts.py

`extract_facts.py --run RUN [--facts PATH] [--quotes PATH] [--spot-check N] [--no-quotes]`

Builds one row per historical line item per period from the declared values in
`analysis.json`, checks them against XBRL company facts when a filing is present
and attaches a page citation from the page-split text. `facts.csv` columns
include `line_item, period, value, unit, source_id, page, quote, method, gap`.
`quotes.json` holds the verbatim passages found on the cited pages.

`method` is one of `xbrl`, `xbrl-aggregate` (a model aggregate equal to the sum
of separately reported XBRL lines; each component is checked on the cited page),
`analysis` (declared value only), `xbrl-mismatch` (XBRL disagrees with the
declared value — a Warning, `analysis.json` stays the truth) or `unverified`.

Gates: a missing page citation, or a spot-check figure that cannot be found on
its cited page, is Critical → exit 3, and stale `facts.csv` / `quotes.json` are
deleted. The spot-check samples one row per directly reported line item (its
most recent period with page text); zero/nil rows are not sampled. A component
of an aggregate that is not printed on the cited page is an advisory Warning.

## explore.py

`explore.py (--run RUN | --analysis PATH) [--workbook X] [--calc X] [--no-parity] [--grid KEY=V1,V2] [--solve KEY] [--solve-target base|target] [--solve-value V] [--json-out PATH] [--quiet]`

Replicates the workbook DCF formula chain in Python and reads every assumption
from `analysis.json` only — there are no defaults. Parity gate: recomputed WACC,
DCF, the three scenario values, the probability-weighted target and the DCF
sensitivity-grid centre cells are compared with the recalculated workbook; any
difference above one cent (0.01 per share) exits 3, prints the offending cells
and writes no `--json-out`.

- `--grid beta=1.8,2.1,2.36,2.6` sweeps one assumption (repeat `--grid` for a
  cartesian product, up to 6 axes and 2000 points). A driver given as a scalar
  applies to all five forecast years; a path is written `revenueGrowth=[0.08,0.07,0.06,0.05,0.04]`,
  several paths separated by `;`. Each row reports value, upside and rating.
- `--solve exitMultiple --solve-value 150` finds the input that makes the Base
  DCF equal the value; without `--solve-value` the target is the current share
  price. `--solve-target target` solves the probability-weighted target instead.
  Unsupported keys (`exitWeight`, `gordonWeight`, `sharePrice`, `dilutedShares`)
  exit 2. When the value never crosses the target the solver reports
  `no_solution` in `counts.solve_status`, adds a Warning and still exits 0 — the
  grid/parity part of the run was fine; read the solver block, not just the exit code.

## pipeline.py

- `pipeline.py build RUN [--no-rebuild] [--timeout N] [--dry-run]` builds the
  workbook from `analysis.json` (unless `--no-rebuild`), recalculates it and
  validates every declared valuation field. On a mismatch it prints a
  field-level diff (declared vs recalculated, difference, MISMATCH) and exits 3.
  It never edits `analysis.json`; the suggestion table is written to
  `.lorn/build-diff.json` for a human to apply.
- `pipeline.py docs RUN [--lint-only] [--dry-run] [--no-render] [--timeout N] [--browser PATH]`
  lints the Markdown first (banned promotional phrases, placeholders, required
  sections, target/rating/price traceability). A Critical finding exits 3 before
  any chart or PDF is written. Then charts, sequential PDF renders (one browser
  at a time), page-count checks, the bundle seal and `check_outputs.py`. A
  missing browser is exit 4 and leaves existing PDFs untouched.
  The seal is `bundle_manifest.json`: a source fingerprint (SHA-256 over
  `analysis.json`, the recalculated `values`, and `build_charts.py`,
  `render_pdf.py`, `requirements.txt`) plus the SHA-256 and size of every
  deliverable. Only a run with a valid `.calc.json` and a chart manifest built
  from it is sealed. `--lint-only`, `--dry-run` and `--no-render` never seal.
  If the final check fails, the new seal is removed. Editing a generator file
  invalidates old seals, so regenerate the example bundles in the same change.
- `pipeline.py ship RUN [--to DEST] [--force] [--dry-run]` copies the bundle to
  `~/Downloads/<run folder>` or `--to DEST`, then re-runs `check_outputs.py` on
  the copy. Run-local noise (`.lorn/`, temporary files) is not copied. An
  existing non-empty destination needs `--force`; a destination that overlaps
  the run folder is refused (exit 2).

## Cache and data freshness

Derived cache keys include the source URL and the SHA-256 of the downloaded
bytes (plus the extractor version), so a changed file is always reprocessed.
Market data is never cached as "current": the share price and date in
`analysis.json` are the ones the reports and model must use.

## Limits and what is not claimed

- The scripts are stdlib-only at import time; the optional packages they call
  are checked by `bootstrap.py`.
- `extract_facts.py` verifies figures; it does not choose which facts matter.
- Parity is only as good as the recalculated workbook: if the calculation
  engine is unavailable, `build` fails its gate instead of comparing stale cells.
- Speed: the old manual path was timed by the user at about 138 minutes and
  roughly 90 tool calls for one run. The batch path is expected to be faster,
  but no wall-clock target is promised here until it has been measured across
  several real runs.
