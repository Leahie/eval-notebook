# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A minimal human-annotation and review tool for a hackathon LLM eval, built to the AI Evals FAQ (hamel.dev):
render each output in its native form, label Pass / Fail / Defer with hotkeys, write notes, tag failure modes,
and measure how often the auto-grader agrees with the human. `EVAL_PLAN.md` is the eval loop we follow;
`PLAN.md` is the tool's design doc. Keep the tool minimal: add a feature only when review itself is slower without it.

## Commands

```powershell
# backend (FastAPI + stdlib sqlite3), port 8000; prints the LAN address teammates use
python -m venv .venv; .venv\Scripts\Activate.ps1; pip install -r requirements.txt   # once
python backend.py

# frontend dev server (Vite proxies /api and /media to :8000), port 5173
cd frontend; npm install; npm run dev

# single-port build: backend serves frontend/dist when it exists
cd frontend; npm run build
```

- No test suite and no linter are configured. `npm run build` is the only frontend check; `typescript` is not a
  dev dependency, so there is no `tsc` type check (the build uses esbuild, which strips types without checking).
- Backend smoke tests: `fastapi.testclient` needs `httpx`, which is not installed. Call the route functions directly
  (`import backend; backend.DATA = <tmp dir>; backend.list_traces("voice")`) against a temp copy of `data/`.
- The backend does not hot-reload. Restart `python backend.py` after editing it.
- Load data with adapters: `python adapters/doubleread.py --samples <v2_samples.json>`,
  `python adapters/voice.py --src ... --items ...`, or with the index page's **Upload traces** button
  (`POST /api/upload?filename=&name=`, raw zip or .jsonl body, no multipart dependency; merges by trace id). Reorder for a varied first 30: `python adapters/sample.py data/<eval>/traces.jsonl`.

## Architecture

**Data flow.** Each folder under `data/` is a *dataset* (home page list; created by **Import zip** → `POST /api/upload`, deleted by `DELETE /api/datasets/<name>`; `dataset.json` records its imports; `data/*` is git-ignored). Model-readable export: `/api/export-model/<name>?format=json|csv` (`model_record()` in backend.py). `data/<eval>/traces.jsonl` (one JSON trace per line, written by an adapter or by the generator in the
`doubleread/` subfolder) is the read-only input. Human work goes to `data/<eval>/labels.sqlite` (tables `labels`
and `group_labels`, keyed by trace/group id **and annotator**). `tags.json` and `experiments.json` in the same folder are
shared, committed, last-write-wins files. Media is served from `data/<eval>/` at `/media/<eval>/...`. Re-running an
adapter never touches labels.

**Trace format** (PLAN.md 4.1): `id`, `eval` (picks the renderer), `model`, `condition`, `experiment` (generation run;
ids look like `<experiment>:<id>`), `summary`, free-form `input` and `output` that only the renderer reads,
`grader {pass, score, detail}`, `meta`. Group membership comes from `group_of()` in backend.py: explicit `group`, else
`meta.group`, `meta.item`, `input.brief`, `input.prompt`.

**Backend** is one file, `backend.py`. Every read endpoint takes `?annotator=`; every write body carries `annotator`.
Stats (`/api/stats`), inter-annotator agreement (`/api/agreement?a=&b=`), Markdown summary (`/api/summary`), golden
set JSONL (`/api/golden`) and CSV exports are all derived from the same `labels_by_id` / `group_labels_by_id` maps.
SQLite runs in WAL mode so several annotators can write at once. New label fields need: the pydantic `Label` model,
an `ALTER TABLE` migration in `get_db`, `labels_by_id`, `EMPTY_LABEL`, the upsert in `save_label`, and the CSV export.

**Frontend** (Vite + React 19 + TypeScript + Mantine 8 + TanStack Router, code-based routes in
`frontend/src/routeTree.gen.ts`, not generated despite the name). `api.ts` holds all types and fetch helpers; it
appends the annotator from `annotator.ts` (localStorage) to every call. Pages: `Evals.tsx` (index with traces | groups
toggle, filters, best/worst sort), `EvalDetails.tsx` (one trace), `GroupDetails.tsx` (all outputs for one prompt),
`Stats.tsx`, `Experiments.tsx`. `TextNotes.tsx` is the highlight-and-comment panel under the renderer: it stores
`{anchor, quote, note}` per selection (anchor = nearest `data-anchor` element, e.g. `step:12` on agent steps, else
`trace`) and paints the quotes with the CSS Custom Highlight API, so renderers need no changes beyond optional
`data-anchor` attributes. Index search params are `{ eval, view }`; every `navigate({ to: "/" })` must pass both.

**Renderer plug-in.** `frontend/src/renderers/index.ts` maps `trace.eval` to a full `Renderer` (with extra hotkeys in a
`.keys` static) and a compact `Preview` for the group page; unknown evals fall back to JSON. `DoubleReadRenderer`
raymarches the spec in the browser with `lib/v2_render.js` (a copy from the DoubleRead sandbox; keep in sync by
copying, not editing) and caches rendered pixels per spec JSON. `DoubleReadAgentRenderer` (eval `doubleread-agent`,
schema `agent-trace/1`: `steps[]` of message / tool_call / eval) reuses those helpers for the submitted poster and
draws each step's `scene_after` / `scenes`; `input.reference` stays behind a reveal button.

**Binary rubrics** live in `frontend/src/criteria.ts`: `CRITERIA` per output (stored as `visual_annotations`,
a `{key: bool|null}` map) and `GROUP_CRITERIA` per group. The backend stores whatever keys it receives, so adding a
criterion is one line there. Hotkey convention everywhere: press once = yes, again = no, again = clear. The FAQ asks
for binary judgments, not Likert scales; do not reintroduce scales.

**Annotation state pattern** (both detail pages): local state + 600 ms debounced auto-save for text fields, immediate
`persist(next, prev)` for clicks and hotkeys, a module-level undo stack of `[id, previous annotation]`, and `savedX`
refs to avoid re-saving unchanged values. Mantine `useHotkeys` is disabled while typing in inputs.

## Conventions

- Hotkeys are documented in three places that must stay in sync: the `?` modal in each detail page, the README table,
  and `.keys` on renderers.
- Reserved keys on the trace page: arrows, J, 1/2/D, G, U, N, Q W E R T Y (tags), Z X (criteria), Ctrl+Enter, ?, plus
  renderer keys (M for DoubleRead, M/S for DoubleRead agent, A/B/F/Space for voice). On the group page 1–9 pick the best output and Z X C are the
  group rubric.
- Windows is the teammates' platform (PowerShell commands in README); keep paths and scripts cross-platform.
- `fixtures/briefs.json` is the DoubleRead test set (id, brief, two concepts, six distractors, difficulty); keep
  concepts and distractors disjoint and ids unique.
