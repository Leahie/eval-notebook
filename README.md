# DoubleRead: can an AI agent invent and draw a replacement visual metaphor?

DoubleRead gives an agent an ad brief ("Ad for a tea that takes you somewhere far away") and a shape-kit drawing API, and
asks for a *replacement* metaphor: one object A drawn in the exact place where another object B belongs, so a stranger
infers B from the empty slot. 44 briefs come from Pitt Image Ads "Object Replacement" labels. The full task and grader are in
[`doubleread/TASK_AND_EVAL.md`](doubleread/TASK_AND_EVAL.md) (headline metric: section 5).

## Rerun the results (one command)

```bash
cp doubleread/.env.example doubleread/.env      # fill in your own keys; never commit .env
cd doubleread && ./script.sh ten v4k_kit qwen && python evals/doubleread_score.py runs/v4k_kit-qwen-dataset-10/agent_traces.jsonl --name qwen3.8-max-vl_d10 --judge --max-usd 3
```

Windows PowerShell: `cd doubleread; .\run.ps1 ten v4k_kit qwen; python evals/doubleread_score.py runs/v4k_kit-qwen-dataset-10/agent_traces.jsonl --name qwen3.8-max-vl_d10 --judge --max-usd 3`

`script.sh` installs dependencies, prints a cost estimate, and runs compose -> render -> code checks -> blind decode under a
spend cap (Qwen 10 tasks: about $13). It writes `runs/<run>/agent_traces.jsonl`, a zip bundle and `trace_viewer.html`.
`doubleread_score.py` then computes the **DoubleRead score**: pass@1 over briefs through 3 gates (produced, decode, judge)
with a 95% bootstrap CI. It writes `doubleread/results/score/<name>.json` and `index.json`.
Other modes: `test` (D01 only), `full` (30 tasks), `dry` (estimate only, spends nothing). Composer: `sonnet` (default), `opus`, or
`qwen` / `kimi` / `glm` via a Modal endpoint (`MODAL_*` in `.env`). Every model call is cached in `runs/cache/`, so re-runs are free.

**On Vals AI Valkyrie instead** (full setup in [`doubleread/valkyrie/README.md`](doubleread/valkyrie/README.md)):

```bash
valk run start --agent doubleread --dataset doubleread/replacement@v1 --model qwen --provider modal --task-range 0:10 --concurrency 5 --follow
```

## Current results

| Model | Tasks | DoubleRead score (95% CI) | Fails at produced / decode | Agreement with human majority |
|---|---|---|---|---|
| Qwen3.8-Max-VL-Thinking | 10 | 0.30 (0.0-0.6) | 4 / 3 | 9/10 |

Gates 1+2 only so far; the judge gate's validation against human labels is pending. Only one model has been run.
Files: [`doubleread/results/score/`](doubleread/results/score/), evaluator validation in
[`doubleread/results/evaluator_validation.md`](doubleread/results/evaluator_validation.md).

## Eval set, validation and showcase

- Eval set v1: [`doubleread/evals/evalset/`](doubleread/evals/evalset/): 183 items (`doubleread_evalset_v1.jsonl`) with 49 golden
  must-pass / must-fail controls (`golden_v1.jsonl`). How it was built and how to rerun it: [`doubleread/evals/README.md`](doubleread/evals/README.md).
- Human annotations from 4 annotators and the agreement analysis: [`doubleread/evals/`](doubleread/evals/).
- Showcase site (one run, task to evaluated poster, plus the benchmark page): [`showcase/`](showcase/).

## Review tool (eval-notebook)

The rest of this README covers the annotation app we used for human review. It follows the AI Evals FAQ (pp. 41-46):
you see each output in its native form, label Pass / Fail / Defer with hotkeys, write notes, tag failure
modes, pin notes to locations in DoubleRead images, and measure how often the auto-grader agrees with you.
It started from Isaac Flath's FastAPI + React template:
https://github.com/ai-evals-course/isaac-fasthtml-workshop/tree/main/fastapi_react_app
(commit 3256f6a; its original README is kept as `TEMPLATE_README.md`). See `PLAN.md` for the design.

### Datasets (import a zip, annotate, export)

The home page lists **datasets**; each one is a folder `data/<name>/` holding an array of traces.
**Import zip** creates a dataset named after the zip (or the name you type). It reads `agent_traces.jsonl`,
`trace_*.json` and `traces.jsonl` (schema `agent-trace/1` from `doubleread/drbundle.py`, or flat traces), keeps
the richest copy of a trace that appears twice, and saves PNG renders to `data/<name>/renders/`. Importing into an
existing name adds or replaces traces by id and never touches labels.

Inside a dataset, **Export JSON** / **Export CSV** (`/api/export-model/<name>?format=json|csv`) give one record per
trace for a model to read: trace id, brief, what the model declared (shown / absent / slot), the hidden reference,
grader verdict and first failing step, and the human label, failure tags, notes, flagged steps and golden mark.
Datasets are local: `data/*` is git-ignored. Delete one from the home page (type its name to confirm).

## Run (Windows, PowerShell, from this folder)

```powershell
# 1. backend (first time: create the venv and install)
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python backend.py                      # http://localhost:8000

# 2. frontend, in a second terminal
cd frontend
npm install                            # first time only
npm run dev                            # open http://localhost:5173
```

Single-port option for the demo: `cd frontend; npm run build`, then just `python backend.py` and open http://localhost:8000.

## Several people at once

Everyone labels on **one** server; each person picks a name on first visit (top-right badge changes it). Labels, notes,
progress, undo and the session timer are kept per name, and Stats has an annotator picker plus an
**inter-annotator agreement** card (percent agreement, Cohen's kappa, per-criterion agreement, the disagreements).

```powershell
# host (one laptop): build once, then run. It prints the address teammates use.
cd frontend; npm run build; cd ..
python backend.py
#   eval-notebook: open http://localhost:8000  ·  teammates on this network: http://192.168.1.23:8000
```

- **Same Wi-Fi:** teammates open the printed `http://<ip>:8000`. On Windows, allow Python through the firewall when asked
  (or `New-NetFirewallRule -DisplayName eval-notebook -Direction Inbound -LocalPort 8000 -Protocol TCP -Action Allow`).
- **Not on the same network:** on the host run `cloudflared tunnel --url http://localhost:8000` (or `ngrok http 8000`) and share the
  URL it prints. Anyone with the link can label, so share it only with the team.
- Writes go to one `labels.sqlite` in WAL mode; concurrent saves are fine at this scale. Tags and the experiments log are shared
  files (last write wins).
- Everyone can label the **same** trace; each person's row is kept separately. The traces table has a **Team** column
  (who else labeled it, coloured by their verdict) and filters **team-disagree** (humans differ) and **nobody-yet**
  (no one has labeled it). On a trace page the **Teammates** card is collapsed until you click it, so their call does not
  anchor yours: label first, then compare.
- Suggested split: everyone labels the same first 20 to 30 traces (for agreement and calibration), then use **nobody-yet**
  to divide the rest.
  `EVAL_HOST` / `EVAL_PORT` override the bind address and port.

## Load data

Each eval lives in `data/<eval>/traces.jsonl` (one JSON trace per line; see PLAN.md 4.1). Adapters make them:

```powershell
python adapters/voice.py --src ../voice-eval/el_full --items ../voice-eval/items.json
python adapters/doubleread.py --samples path/to/v2_samples.json
```

Re-running an adapter is safe: labels are stored separately by trace id in `data/<eval>/labels.sqlite`.

**Upload instead of an adapter:** the index page has an **Upload traces** button. Drop in a zip holding
`agent_traces.jsonl` / `traces.jsonl` or single-trace `*.json` files (the DoubleRead agent bundle, format in
`agent-trace/1`), or a bare `.jsonl`. The backend writes `data/<eval>/traces.jsonl`, naming the eval after the
traces' `eval` field (`doubleread-agent`); traces with the same id are replaced, new ones appended, labels kept.
Traces that share a brief land in one group. The first agent upload seeds `tags.json` with the suggested failure
tags (reading A/B unclear, juxtaposition not replacement, cliché, stage skipped, tool misuse).

Generation runs from `doubleread/generate.py --review-app ..` write straight into `data/<eval>/`
(one eval folder per run, e.g. `doubleread-b01-x100`). Each trace may carry `experiment` (the run name); ids look like
`<experiment>:<id>`. Before the first session, reorder so the first 30 traces are varied:

```powershell
python adapters/sample.py data/doubleread-b01-x100/traces.jsonl --first 30
```

## The loop (what the tool is for)

1. **Start session** on a trace page: 30-minute timer, 30-trace goal, shown in the header.
2. Label pass / fail, write a note on every fail, pin notes on the image, **select any text in the rendered trace
   and click "comment on selection"** to highlight that passage with a comment (saved as `text_notes`, re-found by
   its quote so it survives collapsing and re-rendering), or open **▸ raw trace** and click a line of the JSON to
   comment on it. Press **G** on clear-cut cases to add them to
   the **golden set** (must pass / must fail).
3. After 20 to 30 traces, paste the notes into Claude, get 4 to 6 failure modes, add them as tags, re-tag.
4. **Stats** shows grader vs human agreement and kappa. **Experiments** is where you write what changed and what you learned;
   **Copy Markdown summary** gives one paste (stats + learnings) for the team.
5. Change one thing, re-run generation into a new eval folder, repeat.

Exports: `/api/export/<eval>` (labels CSV), `/api/export-groups/<eval>` (group grades CSV),
`/api/golden/<eval>` (golden set as JSONL with `expected`, for evaluator regression checks), `/api/summary/<eval>` (Markdown).

## Hotkeys (press ? on a trace)

| Key | Action |
|---|---|
| ← / → | previous / next trace |
| J | next unlabeled |
| 1 / 2 / D | pass / fail / defer (press again to clear) |
| G | golden set: must pass → must fail → clear |
| U | undo |
| Q W E R T Y | toggle failure-mode tags |
| Z / X | binary criteria (metaphor clear / aesthetic): yes → no → clear |

## Groups (several outputs for one prompt)

When an agent generates e.g. 3 graphics for the same prompt, those traces form a **group**. The group id is
the trace's `group` field, else `meta.group`, `meta.item`, or `input.brief` / `input.prompt` (so the voice
items and DoubleRead briefs group automatically). The index page gets a **traces | groups** toggle; a group
page shows all outputs side by side with their per-trace labels, and grades the set on a binary rubric
(`GROUP_CRITERIA` in `frontend/src/criteria.ts`: variety, all on brief, one is shippable) plus a
**best output** pick. Group grades live in `group_labels` in the same sqlite file; `/api/export-groups/<eval>` is the CSV.

| Key (group page) | Action |
|---|---|
| ← / → · J | previous / next group · next ungraded |
| 1 … N | pick the best output (again to clear) |
| Z X C | group rubric: yes → no → clear |
| U · N · Ctrl+Enter · ? | undo · notes · save and next · hotkey guide |
| N | focus notes (Esc leaves) · Ctrl+Enter = next |
| Voice: A / B / F / Space | play clip A / clip B / flat take / pause |
| DoubleRead: M | thumbnail size |
| DoubleRead agent: M / S | thumbnail size / open or close all pipeline stages |

On DoubleRead traces, click either image to add a numbered note pin. Pins store normalized image
coordinates (0–1) and remain attached to the same location when the image is resized. The composition
and pivot-removed ablation have separate pins; pinned notes are included in label storage and CSV export.

**Line comments on the raw trace.** "▸ raw trace" on the trace page shows the trace JSON with line numbers. Click a
line number to write a comment on that line (for example on a layer in the spec, the grader's reason, or the model's
intention). Comments are saved as `line_notes` (`[{line, text, note}]`, with the line's text kept so a comment still
reads if the trace is regenerated) in the label and the CSV; traces with comments count as "has notes".

## Where things are

- `backend.py`: FastAPI. Traces, labels (SQLite), tags (`data/<eval>/tags.json`), `/api/stats`, CSV export at `/api/export/<eval>`.
- `frontend/src/pages/`: `Evals.tsx` (trace list + filters), `EvalDetails.tsx` (review screen), `Stats.tsx` (grader agreement).
- `frontend/src/renderers/`: one component per eval. Add a new eval by writing a component and registering it in `index.ts`.
- `frontend/src/lib/v2_render.js`: DoubleRead renderer, copied from the sandbox.
