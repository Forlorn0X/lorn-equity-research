# Core sub-skills: index and triggers

The router (`SKILL.md`) stays the only always-loaded file. A sub-skill loads only when the task matches its trigger; the full pipeline never loads any of them by default. Each built sub-skill lives in two identical copies: as a sibling folder (`../lorn-<name>/`) and inside this skill (`subskills/lorn-<name>/`).

| ID | Sub-skill | One job | Load when | Do not load when | Status and location |
|---|---|---|---|---|---|
| A | `lorn-factor-eval` | Judge a proposed factor or signal: IC, RankIC, ICIR, decay, backtest config hygiene, append-only experiment log | Someone asks whether a factor or signal works, needs factor statistics or decay, wants a backtest config checked for lookahead/costs, or is recording factor experiments | Building or changing the DCF workbook, reports or rating; peer screening; live trading, sizing or advice; derivatives pricing | Built (Phase 2). Read [lorn-factor-eval SKILL.md](../subskills/lorn-factor-eval/SKILL.md); sibling copy at `../lorn-factor-eval/` |
| B | `lorn-risk-analytics` | Day counts, Black-Scholes Greeks and a simple scenario stress grid for a name with derivatives or rate exposure | The company has material derivatives, embedded options or rate-sensitive liabilities and a valuation question needs Greeks or day-count conventions | Plain equity research without derivatives or rate exposure; current universe has no such name | Stub, not built (Phase 4, conditional). Build and load only when the trigger matches; folder `subskills/lorn-risk-analytics/` is absent until then |
| C | `lorn-data-versioning` | Content-addressed SHA-256 snapshot ids of inputs and a run manifest linking a snapshot to outputs, with `--verify` tamper checks | Runs repeat on the same inputs, a prior run must be reproduced from its inputs, or inputs/outputs need tamper-evident linkage | One-off analysis of a single new filing; anything needing a database or ArcticDB install | Built (Phase 3). Read [lorn-data-versioning SKILL.md](../subskills/lorn-data-versioning/SKILL.md); sibling copy at `../lorn-data-versioning/` |
| D | Peer screening (`references/peer-screen.md` + `scripts/peer_screen.py`) | Rank peers on aligned, same-currency, same-period metrics with a tier and reason per peer | Screening peers from a tidy metric table or checking a peer set for mixed currencies, mixed period ends, missing metrics or duplicates | Factor IC/ICIR evaluation (use A); building the workbook's comps tab directly | Built (Phase 1) inside this skill: [peer-screen.md](peer-screen.md), `../scripts/peer_screen.py` |

## Loading rule

1. Read this index only after the router identifies that the task is not the standard modelling pipeline.
2. Load at most the one sub-skill whose trigger matches, starting with its `SKILL.md`; then read only the reference that file points to for the current step.
3. If no trigger matches, do not load a sub-skill. If a request spans two, finish the pipeline part with the main skill and hand the factor evidence or snapshot question to its sub-skill separately.
4. Sub-skills never edit the DCF workbook, `analysis.json`, rating thresholds or reports. If a request belongs to another teammate role, say so instead of stretching a sub-skill.
