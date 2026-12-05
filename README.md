# eval-notebook

Minimal annotation and review tool for our hackathon eval, following the AI Evals FAQ (pp. 41-46):
see each output in its native form, label Pass / Fail / Defer with hotkeys, write notes, tag failure
modes, and measure how often the auto-grader agrees with you.

Started from Isaac Flath's FastAPI + React template:
https://github.com/ai-evals-course/isaac-fasthtml-workshop/tree/main/fastapi_react_app
(commit 3256f6a; its original README is kept as `TEMPLATE_README.md`). See `PLAN.md` for the design.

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

## Load data

Each eval lives in `data/<eval>/traces.jsonl` (one JSON trace per line; see PLAN.md 4.1). Adapters make them:

```powershell
python adapters/voice.py --src ../voice-eval/el_full --items ../voice-eval/items.json
python adapters/doubleread.py --samples path/to/v2_samples.json
```

Re-running an adapter is safe: labels are stored separately by trace id in `data/<eval>/labels.sqlite`.

## Minimal eval loop

1. Generate traces. For DoubleRead, `doubleread-dev/generate.py` writes them straight into `data/`. For voice, run `adapters/voice.py`.
2. Optional: `python adapters/sample.py --eval voice --n 100` reorders traces round-robin over item x condition x model, so the first 30 are as varied as possible.
3. Review: press **Start reviewing**. The header shows the session goal (30 labeled) and a 30-minute timer, and **new session** resets both.
   Label pass/fail, write notes, and once failure modes are clear, add them as tags.
   Mark traces that must always pass or must always fail with **G**. They form the golden set (**Golden set** link downloads `<eval>_golden.jsonl`).
4. **Experiments** page: each run gets its counts, top failure modes, and a learnings box. **Copy summary** gives Markdown to share.
5. **Stats** page: auto-grader vs your labels (agreement, kappa, confusion matrix, disagreements).
6. Change the prompt, model or grader, then re-run with a new experiment name and repeat.

## Hotkeys (press ? on a trace)

| Key | Action |
|---|---|
| ← / → | previous / next trace |
| J | next unlabeled |
| 1 / 2 / D | pass / fail / defer (press again to clear) |
| U | undo |
| G | cycle must pass / must fail / none (golden set) |
| Q W E R T Y | toggle failure-mode tags |
| N | focus notes (Esc leaves) · Ctrl+Enter = next |
| Voice: A / B / F / Space | play clip A / clip B / flat take / pause |
| DoubleRead: M | thumbnail size |

## Where things are

- `backend.py`: FastAPI. Traces, labels (SQLite), tags (`data/<eval>/tags.json`), `/api/stats`, CSV export at `/api/export/<eval>`.
- `frontend/src/pages/`: `Evals.tsx` (trace list + filters), `EvalDetails.tsx` (review screen), `Stats.tsx` (grader agreement).
- `frontend/src/renderers/`: one component per eval. Add a new eval by writing a component and registering it in `index.ts`.
- `frontend/src/lib/v2_render.js`: DoubleRead renderer, copied from the sandbox.
