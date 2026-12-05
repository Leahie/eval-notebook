# DoubleRead: minimal eval loop plan

For: a teammate picking this up. Written Dec 5 2026 (hackathon day).
Goal for today: the **whole pipeline exists and runs end to end**: generate traces, review them by hand,
measure the grader against the human labels, share what we learned, repeat. Polish and diversity come later.

## The loop (from the AI Evals FAQ we're following)

1. Spend about 30 minutes reviewing 25 to 50 outputs by hand.
2. Review traces and analyze them in our custom annotation tool (`eval-notebook`).
3. Write down and share the learnings from each experiment.
4. Change one thing and repeat.

## What exists already

| Piece | Where | Status |
|---|---|---|
| Generator: Claude composes a DoubleRead poster, then render, pivot ablation, blind decode, grade | `doubleread-dev/generate.py` (logic in `drlib.py`) | Built. Has not made real API calls yet. |
| Review tool: FastAPI + React, hotkeys, notes, failure tags, image pin notes, grader-vs-human stats | `eval-notebook/` (`README.md` explains how to run it) | Built and checked locally |
| Binary criteria per output (metaphor clear, aesthetic; keys Z X) with a "pass all" rate | `eval-notebook/frontend/src/criteria.ts` | Built |
| Groups: the N outputs for one prompt shown side by side, graded on a group rubric (variety, all on brief, one shippable) plus a best pick | `eval-notebook/` (traces / groups toggle) | Built |
| Session goal (30 traces) + 30-minute timer, must-pass / must-fail marks (golden set, key G), Experiments page with learnings + Markdown summary | `eval-notebook/` | Built |
| Sampler that orders traces so the first 30 are varied | `eval-notebook/adapters/sample.py` | Built |

Both folders live next to each other in `frontier-hackathon/`.

## Phase 1: first pass (do this first, about 1 hour of work)

Keep it simple: repeat the **initial design** (brief B01, "Poster for a play about a family secret", the same brief as sample K1)
about 100 times. We are testing the pipeline, not diversity.

```powershell
# one-time setup (see each folder's README)
cd frontier-hackathon\doubleread-dev
python -m venv .venv; .venv\Scripts\Activate.ps1; pip install -r requirements.txt; npm install
$env:ANTHROPIC_API_KEY = "..."

# generate ~100 traces (dry run first: estimate is about $9.70, capped at $12)
python generate.py --briefs B01 --samples 100 --dry
python generate.py --briefs B01 --samples 100 --run b01-x100 --review-app ..\eval-notebook --max-usd 12

# review tool, single port
cd ..\eval-notebook
python -m venv .venv; .venv\Scripts\Activate.ps1; pip install -r requirements.txt
cd frontend; npm install; npm run build; cd ..
python backend.py          # open http://localhost:8000, choose "doubleread-b01-x100"
```

**Done when:**
- [ ] About 100 traces show up in the tool under `doubleread-b01-x100`.
- [ ] One 30-minute session: at least 30 traces labeled pass/fail, with a note on every fail.
- [ ] 4 to 6 failure modes written as tags (have Claude group your notes), then the 30 traces re-tagged.
- [ ] Clear must-pass and must-fail examples marked with **G** (download them from the "Golden set" link).
- [ ] Learnings written on the Experiments page, and the summary copied to the team.
- [ ] The Stats page shows agreement and kappa between our grader and the human labels.

## Phase 2: create and validate evaluators (not built yet)

Target: 100 to 200 labeled examples per failure mode, plus must-pass and must-fail examples.

1. **Code-based evaluators first** (cheap and deterministic). One function per failure mode we can check in code,
   for example "spec doesn't parse", "pivot layer missing", "ablation doesn't change the decode".
   Put them in `drlib.py` and write them into each trace as `grader.checks` (one pass/fail per check).
2. **LLM judge** only for failure modes code can't see, for example "reads as one subject only" or "cliché".
   One binary judge prompt per failure mode. Use Haiku as the decoder/judge to keep cost low.
3. **Validate each evaluator against the human labels:**
   - Split the labeled traces into dev and test sets (for example 60/40). Tune the judge prompt on dev only.
   - Report the true positive rate and true negative rate on test, not only accuracy.
   - The review tool's Stats page does this today for one grader. **To build:** let a trace carry several evaluators
     (`grader: {name: {pass, detail}}`) and show one agreement row per evaluator and failure mode.
4. **Must-pass / must-fail regression check.** The tool exports the golden set (`/api/golden/<eval>` gives JSONL with `expected`).
   **To build:** a small script that runs every evaluator on the golden set and fails loudly if any verdict flips.

## Phase 3: repeatable eval set

- Collect the important workflows plus every confirmed failure into one frozen set of 100 or more examples
  (`doubleread-dev/fixtures/` for the briefs, golden-set JSONL for the expected verdicts).
- Run it against several models with the same command, so the results separate models (a judging criterion).
- Re-run after every prompt or grader change, then log the learnings per experiment.

## Conventions

- Trace format: one JSON object per line in `eval-notebook/data/<eval>/traces.jsonl`. The fields are listed in `eval-notebook/PLAN.md` section 4.1.
  Each trace carries `experiment` (the run name), and ids look like `<experiment>:<id>`.
- Several outputs for one prompt: give them the same `group` (the adapter uses the brief). The tool then shows a groups view.
- Experiments log is `data/<eval>/experiments.json` (commit it: it is the shared record). Labels and golden marks stay in sqlite.
- Labels live in `data/<eval>/labels.sqlite`, keyed by trace id, so re-running generation never wipes labels.
- Don't commit `data/*/media` or `labels.sqlite` (they are in `.gitignore`).
- Keep the review tool minimal. Add a feature only when the review itself is slowed down without it.
