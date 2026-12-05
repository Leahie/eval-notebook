# doubleread-dev: prompt-to-design bench

A place to iterate on DoubleRead's composer prompt with the whole current pipeline attached:
**brief -> prompt version -> Claude reply (intention, concepts, pivot, optional 0/1/2 plan, scene JSON) -> code checks -> render -> pivot ablation + 48 px stamp -> blind decode -> grade -> traces.jsonl for the review tool.**
`whiteboard.png` shows the current pipeline (`v4_staged`); `whiteboard_v2_oneshot.png` is the original one-shot pipeline.

## Why a notebook plus a module

- **`dev.ipynb`** is for the loop you do by hand: change a prompt, run two briefs, look at every render beside its ablation, stamp and plan.
  Seeing pictures inline is the whole point, and that's what notebooks are good at.
- **`drlib.py`** holds all the logic, so the notebook stays thin, and the same functions run the full eval later from a script (`generate.py`) with no copy-paste drift.
- **Rendering goes through Node** (`render_cli.mjs` -> `vendor/v2_render.js`). It uses the same renderer as the sandbox and the review tool, so the 0/1/2 value map here is exactly what the review tool shows. A Python port would drift.
- **Every model call is cached** in `runs/cache/` by its exact request. Re-running is free, a run that stops at the budget resumes where it stopped, and with no API key everything still runs offline on the saved samples.
- **Traces use the eval-notebook format** (same fields as `adapters/doubleread.py`, plus `raw`, `checks`, `plan`, `usage`, `stamp_decode`), so you can label them there with hotkeys and get grader-vs-you kappa.

## Setup (Windows, PowerShell, in this folder)

```powershell
python -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r requirements.txt
npm install                      # @napi-rs/canvas, which has a win32-arm64 build
$env:ANTHROPIC_API_KEY = "..."   # or leave unset to run offline
jupyter notebook dev.ipynb
```

## Files

| File | What it is |
|---|---|
| `drlib.py` | prompts (versioned), cached Claude calls, parse, render, ablate, stamp, checks, decode, grade, traces |
| `dev.ipynb` | built by `build_notebook.py`, so edit the cells there and rebuild. It's centred on `v4_staged`, with the one-shot `v2` as a baseline toggle |
| `generate.py` | batch runner: `--dry` prints the call count and cost estimate, `--max-usd` caps spend |
| `fixtures/briefs.json` | 34 frozen briefs (10 domains x 3 difficulty levels) + controls (K1 must pass, NEG1 must fail) |
| `fixtures/saved_samples.json` | K1-K3 from the sandbox |
| `render_cli.mjs`, `vendor/v2_render.js` | the unmodified renderer run under Node |
| `whiteboard.svg/.png`, `make_whiteboard.py` | the v4_staged process diagram (`*_v2*` = the old one-shot diagram) |

## Models and cost

The composer is `claude-opus-5-5`, and the decoder and distractor helper are `claude-haiku-5-5`. Override them with `DR_COMPOSER`, `DR_DECODER` and `DR_HELPER`.
One composition costs about $0.06-0.10 at medium effort (thinking bills as output), and decoding it costs well under a cent.
`python generate.py --dry --briefs B04,B05 --samples 1` shows the estimate before anything is spent.

## Pipelines

- `v2` (current, one-shot): one reply, never sees its render.
- `v2_plan`: one-shot, plus a 0/1/2 thumbnail plan that is checked against the render.
- `v3_loop` (recursive, `drlib.compose_loop`): ideate a shape-matched blend (VisiBlends-style), compose, then up to N rounds of
  render -> look sheet (grid view, pivot removed, 48 px stamp) + blind first look (a fresh call that sees only the image) + per-layer geometry report -> revise.
  This is about 6x the one-shot cost at 3 rounds.
- `v4_staged` (coarse to fine, `drlib.compose_staged`): an agent with a `render` tool and a `submit` tool. It must start with 4-6 abstract
  two-value thumbnails at 3 or more aspect ratios, then pick one, block in 3-value masses, and develop. Every render returns the picture plus
  `analyze()`: masses, edge density, hot spot (on the pivot or not), balance, and layer visibility. It uses a render budget and
  prompt caching, and costs about $0.90 per composition. The hand-run walkthrough is in `demo/staged/`. `demo/walkthrough.json` and notebook section 0 show one brief through each pipeline offline.

## Decode modes

- `per_subject` (default): one call per concept, with the other concept removed from the options and a "none of these" escape. VLMs tend to report one reading of a double image, so asking about both at once lets one reading carry the score.
- `mcq2`: the sandbox's original "pick 2 of 8" question, kept for comparison.

## Not built yet

These are on the whiteboard as dashed boxes: rarity against the cliché pool, a cross-family decoder, the 5-person human test, and a render-and-revise loop.

## Also in this folder

`drencode.py`, `encodings.ipynb`, `build_encodings_notebook.py`, `encodings_compare.png`: a comparison of ways to encode a composition (SVG layers, 0/1/2 matrix, Cartesian plane, numbered grid), made in a separate thread. They import `drlib`.

## Hand-run v4r_replacement (Dec 5, NOT an API run)
demo/replacement/: Claude in chat acted as composer through the real render tool (run_render_tool, stage gate, analyze).
B04 = keeper standing in the lantern room where the lamp should be; B13 = pawn at the end of an ankle chain where
the iron ball should be. Files: *_thumbs (stage a), *_m (masses), *_d1/_d2 (develop; d2 = submitted). Blind decode pending (needs a key).

## Batch run with agent traces (Dec 5)
`.\run.ps1 test` (PowerShell) or `./script.sh test` (Git Bash): 1 task (B04), cap $2, ~ $1. `full` = 30 tasks from
fixtures/tasks_replacement30.json, cap $35, ~ $28. `dry` = estimate only. Steps: generate.py (v4r_replacement) ->
runs/<run>/agent_traces.jsonl (drtrace.py: every message, tool call, state, check, decode, grade) -> bundles/<run>.zip
(drbundle.py, with manifest) -> split by brief into train/dev/test (seed 7, 20/40/40; full only) -> runs/<run>/trace_viewer.html.
generate.py now reads ANTHROPIC_API_KEY from .env itself. Sample traces without spend: python make_sample_traces.py.

## v4k_kit: the replacement task built with the shape kit (Dec 5)
drkitstaged.py: same stages and replacement prompt, but the composer draws with drshapes BUILD tools (canvas per stage,
pen/prim/spine/combine/mirror/transform/edit/paint/delete) and checks with EVALUATE tools (look/select/contrast/stamp/
pivot_test/composition/contact_sheet); blind_read is left out. Stage gate as v4_staged. drtrace.KitRecorder adds code
assertions per call: evaluate tools must not change the canvas, build tools must. run.ps1 / script.sh default to v4k_kit
(test cap $3, ~$1.40; full 30 cap $55, ~$42); pass v4r_replacement as the 2nd argument for the scene-JSON version.
Hand-run sample ($0): python make_kit_sample.py -> runs/kit-sample/. Needs `pip install shapely`.

Composer default is now claude-sonnet-5-5 (lz, Dec 5); pass claude-opus-5-5 as the 3rd script argument for a comparison row (caps double). Estimates, Sonnet + v4k_kit: test ~$0.70, ten ~$7, full 30 ~$21. Every agent turn uses automatic prompt caching (top-level cache_control), so the system prompt, tools and earlier turns are cache reads.

## Qwen on Modal (composer option, Dec 5)
Model: Qwen/Qwen3.8-Max-VL-Thinking on a Modal shared endpoint (Model API: $2 in / $0.25 cached / $6 out per M tokens;
text + images, tool calling). dropenai.py converts each agent turn to OpenAI format (/v1/chat/completions: tools/tool_calls, tool images as
image_url data URIs in a user turn, reasoning_content kept as a trace 'reasoning' message) with the Proxy Token as
Bearer <id>.<secret>; the Anthropic key is never sent to Modal. Tested against a local mock server. The Haiku decoder is unchanged.
Setup: `pip install modal` -> `modal setup` -> `modal workspace proxy-tokens create` -> `modal endpoint create --shared --model Qwen/Qwen3.8-Max-VL-Thinking`
-> put MODAL_ENDPOINT_URL, MODAL_PROXY_TOKEN_ID, MODAL_PROXY_TOKEN_SECRET in .env (see .env.example) -> `.\run.ps1 test v4k_kit qwen`.

## Brief sets (Dec 5)
Default task list = fixtures/tasks_dataset30.json (D-series from fixtures/briefs_dataset.json: real "Object Replacement"
print ads, Pitt Image Ads). Each D brief has a hidden `reference` (shown / absent / message): generate.py passes ONLY the
brief text to the composer; reference + provenance go into trace input/meta after the run, for grading and annotation.
Test task = D01. Old hand-written B-series: 4th script argument `b` (e.g. `.\run.ps1 test v4k_kit sonnet b`, test = B04).
