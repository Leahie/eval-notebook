# eval-notebook: plan for a minimal annotation and review tool

Status: BUILT (Dec 5, see README.md). Revision 2 (Dec 5 2026): **FastAPI + React**, at lz's request.
Revision 3 (Dec 5 2026, later): added binary criteria instead of 1-5 scales, groups (N outputs per prompt, graded on a
group rubric + best pick), golden-set marks (G), session goal + timer, Experiments page + Markdown summary, and
`adapters/sample.py`. See `EVAL_PLAN.md` for how these fit the loop.

## 1. What we are building (from the AI Evals FAQ, pp. 41-46)

The FAQ calls a custom annotation tool "the single most impactful investment" and says
to keep it minimal. What we take from it:

- Render each output **in its native form**, not as generic JSON. For DoubleRead that is the
  rendered image/SVG. For voice it is an audio player plus the per-word emphasis scores.
- Show the **full trace in context** (prompt, model output, grader scores), with less important
  parts collapsed.
- **Binary Pass / Fail** (plus Defer), a **notes box**, and **failure-mode tags**.
- **Hotkeys** and a **progress bar** ("Trace 12 of 60") to stay in flow.
- Show the **auto-grader verdict next to the human label**, so we can measure grader vs human
  agreement (this is the "trustworthy grader" judging criterion).
- Later, if time allows: filter and group by metadata, and an AI pass that turns free-text
  notes into a failure taxonomy.
- Everything else (multi-user, auth, clustering UI, dashboards) is out of scope.

## 2. Existing code we can scaffold from

| Option | What it is | Fit for us | Verdict |
|---|---|---|---|
| **Isaac Flath's `fastapi_react_app`** ([repo](https://github.com/ai-evals-course/isaac-fasthtml-workshop), folder `fastapi_react_app/`) | The FastAPI + React version of the app the FAQ links. `backend.py` is 95 lines: FastAPI, stdlib `sqlite3`, 4 endpoints (list inputs, get one, save notes, save good/bad). Frontend: Vite 6, React 19, TypeScript, Mantine 8 UI kit, TanStack Router, about 330 lines. Notes auto-save after 750 ms (debounced). | Same stack lz wants, already proven for this use. Missing: hotkeys, progress bar, defer/undo, tags, grader column, pluggable renderers, media. Its data model is RAG-specific (input + documents). | **Base scaffold.** Copy its structure and patterns: Vite proxy, debounced auto-save, Mantine layout. Replace the data model. The repo has **no LICENSE file**, so we rewrite rather than copy files wholesale. |
| **Hamel's `build-review-interface` skill** ([SKILL.md](https://github.com/hamelsmu/evals-skills/blob/main/skills/build-review-interface/SKILL.md)) | A spec, not code: Pass/Fail/Defer + notes, auto-save, hotkeys (arrows, 1/2, D, U), progress counter, jump to ID, 9-step Playwright test. | Exactly the FAQ's feature list. Stack-agnostic. | **Use as the spec and test checklist.** |
| **AlignEval** (Eugene Yan, [align-app](https://github.com/eugeneyan/align-app)) | Next.js + FastAPI + Postgres. Label pass/fail, then measure an LLM judge's precision, recall, and Cohen's kappa against your labels. | Same family of stack, but Next.js + Postgres is more than we need. | **Borrow the agreement-metrics idea and stats layout.** |
| **Haize Annotate** ([repo](https://github.com/haizelabs/annotate)) | Claude Code skill with a Node frontend, built for agent text traces. | Not a fit for audio or images. | Skip. |
| **Potato** ([repo](https://github.com/davidjurgens/potato)) | YAML-configured annotation server with audio and image support. GPLv3. | Zero code, but generic UI and no grader column. | **Fallback only**, if our app breaks on the day. |
| **Inspect `inspect view`** | Inspect's log viewer. | Good for browsing results, no human labels. | Use for results, not for annotation. |

## 3. Recommendation

**FastAPI backend + Vite/React/TypeScript frontend with Mantine, modeled on Isaac's
`fastapi_react_app`, built to Hamel's spec, with a pluggable renderer component per eval.**

- Drop TanStack Router. It is one screen plus a stats tab, so a `?eval=&i=` query string is enough.
- Keep Mantine. It gives `Progress`, `Badge`, `Checkbox`, `Textarea`, and `useHotkeys` for free.
- The DoubleRead renderer can now **import `v2_render.js` directly** in the browser, with no
  copying of renders.

Install notes (checked Dec 5):
- lz's Python in `voice-eval/.venv` is **3.10, x64 build** (its numpy is `cp310-win_amd64`),
  running under emulation on the ARM PC. FastAPI, pydantic-core, and uvicorn all ship
  `cp310 win_amd64` wheels, so `pip install fastapi uvicorn` works in a fresh venv from that Python.
  (Revision 1 warned about a missing ARM wheel. That was wrong, because this Python is x64.)
- **Node.js is installed** on lz's PC (ARM64 build: `npx` reported win32-arm64 earlier today).
  Vite's native pieces (esbuild, rollup) ship `win32-arm64` builds, so Vite + React work there.
- Step 0 on build day: `node -v`, then `npm create vite@latest frontend -- --template react-ts`, then
  `npm i @mantine/core @mantine/hooks`. Plus a FastAPI hello-world. About 5 minutes.

## 4. Design

### 4.1 Data in: one JSONL "trace" format for every eval

Each eval's runner, or an adapter, writes `data/<eval>/traces.jsonl`, one line per item:

```json
{
  "id": "E1_0_tts_ctx",
  "eval": "voice",              // picks the renderer component
  "model": "eleven_multilingual_v2",
  "condition": "tts_ctx",
  "input": {"context": "Student asks: is it x squared or x cubed?", "target": "squared"},
  "output": {"audio": "media/E1_0_tts_ctx.mp3", "words": [["f", 0.22], ["of", -0.84]]},
  "grader": {"pass": false, "delta": 0.21, "detail": "..."},
  "meta": {"item": "E1", "kind": "equation"}
}
```

- `input` and `output` are free-form. Only the renderer reads them.
- `grader` is the auto-score, shown beside the human label.
- Media is served by FastAPI `StaticFiles` at `/media/<eval>/...`.
- Python adapters, `adapters/voice.py` and `adapters/doubleread.py`, convert existing outputs.
  For example, `voice-eval/el_e1/results.json` and its mp3s map onto this format directly.
  Sampling happens in the adapter, not in the app.

### 4.2 Backend (`backend/main.py`, about 150 lines)

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/evals` | list evals found under `data/` |
| GET | `/api/traces?eval=voice&filter=unlabeled` | trace list (id, meta, label status) for nav and progress |
| GET | `/api/traces/{eval}/{id}` | full trace plus the saved label |
| PUT | `/api/labels/{eval}/{id}` | upsert `{label, tags, notes}`, called on every action (auto-save) |
| GET | `/api/tags/{eval}` | failure-mode tags from `tags.json` |
| GET | `/api/stats/{eval}` | label and tag counts, human vs grader agreement, disagreement ids |

Storage: `data/<eval>/labels.sqlite` via stdlib `sqlite3`, the same as Isaac's backend.
One row per (trace id, annotator): `label` (pass / fail / defer), `tags` (JSON list),
`notes`, `updated_at`. `export.py` writes `labels.csv`. In the demo build, FastAPI also serves
the built frontend (`frontend/dist`), so the demo is one command, one port.

### 4.3 Renderer plug-in (the part that changes per eval)

```ts
// frontend/src/renderers/index.ts
export const RENDERERS: Record<string, React.FC<{ trace: Trace }>> = {
  voice: VoiceRenderer,
  doubleread: DoubleReadRenderer,
  default: JsonRenderer,
};
// App picks RENDERERS[trace.eval] ?? RENDERERS.default for the middle panel.
// A renderer may also export extra hotkeys: [["space", playPause], ...]
```

- **VoiceRenderer**: an `<audio>` player for each condition (flat vs with context) side by side,
  the target word highlighted, and a bar per word showing its z-score so you can see which word
  the grader thinks is stressed. `Space` plays and pauses, `A`/`B` switch clips.
- **DoubleReadRenderer**: the composition drawn by `v2_render.js` (or a PNG), the ablated
  version beside it, the two intended subjects, the blind decoder's answer per subject, and the
  rarity tier. `T` toggles a thumbnail-size view, since reading the image small is part of the test.
- **JsonRenderer**: pretty-printed input and output, for any other eval.

### 4.4 Screen layout (one page plus a Stats tab)

```
[ eval: voice ▾ ] [ filter: unlabeled ▾ ]  [Review | Stats]   Trace 12 / 60  ███░░ 20%
┌───────────────────────────────┬─────────────────────────────┐
│ INPUT (context, target)       │ AUTO-GRADER                 │
│ ───────────────────────────── │  pass: ✗   delta 0.21       │
│ OUTPUT  ← renderer component  │ HUMAN                       │
│   (audio players / images)    │  [1 Pass] [2 Fail] [D Defer]│
│ ▸ raw trace (collapsed)       │  tags: [ ] wrong-word ...   │
│                               │  notes: [______________]    │
└───────────────────────────────┴─────────────────────────────┘
```

### 4.5 Hotkeys (Mantine `useHotkeys`)

`←/→` previous/next · `1` pass · `2` fail · `D` defer · `U` undo · `N` focus notes ·
`Ctrl+Enter` save and next · `?` show the key guide. Hotkeys are off while typing in notes.
Renderers can register extra keys.

### 4.6 Failure-mode tags

Following Hamel, start with **no fixed tags**: just notes for the first 20 to 30 traces. Then
paste the notes into Claude to propose 4 to 6 failure modes, and save them to
`data/<eval>/tags.json`. They appear as checkboxes with hotkeys `Q W E R T Y`.
Example starting guesses for voice: wrong word stressed, no audible emphasis, too subtle,
mispronounced math, text changed. For DoubleRead: reads as only one subject, pivot not doing
the work, cliché, unreadable at thumbnail size.

### 4.7 Stats tab

Counts per label and per tag, plus **human vs auto-grader agreement** (percent agreement,
Cohen's kappa, and a 2x2 confusion matrix). Each disagreement links to its trace. This is the
evidence for "the grader is trustworthy" in the write-up.

## 5. Repo layout

```
eval-notebook/
  PLAN.md
  backend/
    main.py           # FastAPI routes + sqlite3 (~150 lines)
    requirements.txt  # fastapi, uvicorn, pyyaml
  frontend/           # Vite + React + TS + Mantine
    vite.config.ts    # proxy /api and /media to :8000 (as in Isaac's app)
    src/App.tsx       # layout, nav, progress, label panel, hotkeys
    src/Stats.tsx
    src/api.ts        # fetch helpers + Trace type
    src/renderers/    # index.ts, JsonRenderer.tsx, VoiceRenderer.tsx, DoubleReadRenderer.tsx
    src/lib/v2_render.js  # copied from the DoubleRead sandbox
  adapters/           # voice.py, doubleread.py -> data/<eval>/traces.jsonl
  export.py           # labels -> CSV
  data/<eval>/        # traces.jsonl, media/, labels.sqlite, tags.json  (media + sqlite gitignored)
  tests/ui.spec.ts    # Hamel's 9-step Playwright check (optional)
```

## 6. Build order and time budget (hackathon day)

1. **(5 min)** Step 0 install check (Node, Vite scaffold, FastAPI hello-world).
2. **(30 min)** Backend: load JSONL, the trace and label endpoints, sqlite3 upsert, static media.
3. **(40 min)** Frontend core: trace view with `JsonRenderer`, Pass/Fail/Defer, notes with
   debounced auto-save, next/previous, progress bar, unlabeled filter.
4. **(15 min)** Hotkeys, undo, and the `?` guide.
5. **(30 min)** Renderer and adapter for **whichever eval we pick**. Build only that one.
6. **(20 min)** Grader column, then the Stats tab with agreement numbers.
7. **(after 20-30 labels)** Notes to tags via Claude, then `tags.json`.
8. **(optional)** Second renderer, Playwright test, single-port demo build.

About **2.5 hours** to a usable tool, up from about 1.5 hours for FastHTML. The extra time goes
to two projects (Python and Node), an API layer, and React state. Steps 1 to 4 and 6 do not
depend on which eval we pick, so they can start before the eval is chosen.

## 7. Open questions for lz

1. Is `eval-notebook` (GitHub `Leahie/eval-notebook`) the right home, separate from `voice-eval`?
   The plan assumes the app lives here and reads other folders' outputs through adapters.
2. Is one annotator (you) enough, or will a teammate also label? Two annotators would add
   an inter-annotator agreement number, which judges like, and costs about 10 minutes.
