# Run DoubleRead on Vals AI Valkyrie

Valkyrie runs an **agent** (`../contract.yaml`) on a **dataset** of Harbor-format task folders (`tasks/`).
Each task = one D-series brief. The agent composes with the shape kit, then the **DoubleRead score**
(`evals/doubleread_score.py`, PR 6) grades it: gate 1 produced + declared (code), gate 2 blind decode of the shown
and absent object with ablation (Haiku), gate 3 judge for A legible + on brief (Sonnet; `-k judge false` skips it).
`tests/test.sh` turns pass/fail into reward 1/0, so the run's Final score = DoubleRead score (pass@1). Without
`evals/` (PR 6 not merged) it falls back to the decoder-only grader and says so in `result.json` (`grader`). Sandboxes run on Modal; Qwen is called on the Modal Model API endpoint.

## One-time setup (from the repo root, signed in with the hackathon email)

```bash
uv tool install valkyrie-cli          # installs `valk`
valk login
valk org create cfaie-<team>          # or: valk org list; valk org accept <ORG_ID>
# Modal sandboxes: modal.json = {"MODAL_TOKEN_ID":"ak-...","MODAL_TOKEN_SECRET":"as-...","runtime":"vm"}
valk secret set modal-credentials < modal.json && rm modal.json
valk provider set modal modal-credentials && valk provider default modal
# model keys: one JSON secret built from doubleread/.env, never written to disk
python doubleread/valkyrie/make_secret.py | valk secret set doubleread-keys
valk org invite <judges account email>
```

## Publish and run

```bash
python doubleread/valkyrie/build_dataset.py                       # writes doubleread/valkyrie/tasks (30 tasks)
valk dataset push doubleread/replacement doubleread/valkyrie/tasks --tag v1
valk agent push ./doubleread
# 1 task first (~$1.30 of Modal credits + ~$0.01 Haiku), cap $3 per task:
valk run start --agent doubleread --dataset doubleread/replacement@v1 --model qwen \
  --provider modal --task-range 0:1 --follow -l doubleread-test
valk run show <RUN_ID>          # Final score = share of tasks that passed
# 10 tasks (~$13) or all 30 (~$38): --task-range 0:10 --concurrency 5
# compare models in one group: --model qwen --model sonnet
```

Submission field: `<org id> / <run id>`. Each task keeps `doubleread/trace.json` (full agent trace, opens in
`../trace_viewer.html`) and `doubleread/result.json` as run artifacts.

## Models (`--model`)

| --model | Served by | Key in doubleread-keys | Est. per task |
| - | - | - | - |
| `sonnet`, `opus`, `haiku` (or `anthropic/claude-...`) | Anthropic | ANTHROPIC_API_KEY | $0.70 / $1.40 / $0.04 |
| `qwen`, `kimi`, `glm`, `modal/<org>/<name>` | Modal Model APIs | MODAL_* | $1.26 / $1.50 / $0.90 |
| `openai/<m>`, `google/<m>`, `xai/<m>`, `gateway:<provider>/<m>` | Vercel AI Gateway | AI_GATEWAY_API_KEY | priced at $5/$25 per M (cap counts high): pass `-k max_usd 5` |

Plus ~$0.05 per task for grading (Haiku decode + Sonnet judge). Compare several in one run group:
`valk run start --agent doubleread --dataset doubleread/replacement@v1 --model qwen --model sonnet --model haiku --task-range 0:10`.

## Known limits
- The grader runs inside the agent's sandbox (it needs the Node renderer and the Haiku decoder) and
  `tests/test.sh` reads its result; a hostile agent could forge it. Next step: move decode into the verifier
  with `[verifier].models` through the Valkyrie Model Gateway.
- The task image is `nikolaik/python-nodejs:python3.12-nodejs22`; `valkyrie/setup.sh` installs the rest.
