#!/usr/bin/env bash
# DoubleRead v4r_replacement batch: compose -> render -> decode -> grade -> one agent trace per task -> zip -> split.
#   ./script.sh test [version] [composer] [set]   # 1 task (D01; B04 with set b), prints the full trace
#   ./script.sh ten  [version] [composer]   # first 10 of the 30 tasks
#   ./script.sh full [version] [composer]   # 30 tasks (fixtures/tasks_replacement30.json)
# composer: sonnet (default), opus, or a Modal Model API: qwen | kimi | glm (needs MODAL_* in .env).
# Estimates for v4k_kit: sonnet test ~$0.70 / ten ~$7 / full ~$21; opus x2; qwen ~$1.30 / ~$13 / ~$38 (Modal credits).
#   ./script.sh dry  [version]   # estimate only, spends nothing
# version: v4k_kit (default: shape-kit build + evaluate tools) or v4r_replacement (scene JSON + render tool).
# Needs ANTHROPIC_API_KEY in .env next to this file (ANTHROPIC_API_KEY=...) or in the environment.
# Windows: run in Git Bash, or use run.ps1 (same steps) in PowerShell. Re-runs are free: every call is cached.
set -euo pipefail
cd "$(dirname "$0")"
MODE="${1:-test}"
VER="${2:-v4k_kit}"
COMP="${3:-sonnet}"
SET="${4:-dataset}"   # dataset (D-series, real replacement ads; default) or b (hand-written B-series)
if [ "$SET" = b ]; then TEST=B04; TASKS=fixtures/tasks_replacement30.json; else TEST=D01; TASKS=fixtures/tasks_dataset30.json; fi

if [ -x .venv/Scripts/python.exe ]; then PY=.venv/Scripts/python.exe
elif [ -x .venv/bin/python ]; then PY=.venv/bin/python
else PY=python; fi
[ -d node_modules/@napi-rs/canvas ] || npm install
"$PY" -c "import shapely" 2>/dev/null || "$PY" -m pip install -r requirements.txt
REVIEW=""; if [ -f ../backend.py ]; then REVIEW="--review-app .."; elif [ -d ../eval-notebook ]; then REVIEW="--review-app ../eval-notebook"; fi

case "$MODE" in
  test) SEL="--briefs $TEST"; CAP=2;  RUN="$VER-${COMP#claude-}-$SET-test" ;;
  ten) SEL="--tasks $TASKS --limit 10"; CAP=10; RUN="$VER-${COMP#claude-}-$SET-10" ;;
  full|dry) SEL="--tasks $TASKS"; CAP=28; RUN="$VER-${COMP#claude-}-$SET-30" ;;
  *) echo "usage: $0 [test|ten|full|dry] [version] [composer] [dataset|b]"; exit 2 ;;
esac
case "$COMP" in *opus*|*qwen*|*Qwen*|*kimi*|*Kimi*|*glm*|*GLM*) CAP=$((CAP * 2)) ;; esac  # Opus / Qwen on Modal cost ~2x Sonnet here
ARGS="--version $VER --composer $COMP --brief-set $SET $SEL --samples 1 --max-usd $CAP --run $RUN --workers 3"

echo "== estimate"; "$PY" generate.py $ARGS --dry
[ "$MODE" = dry ] && exit 0

echo "== run (cap \$$CAP)"; "$PY" generate.py $ARGS $REVIEW
OUT="runs/$RUN"

echo "== bundle + split"
"$PY" drbundle.py bundle "$OUT" -o "bundles/$RUN.zip"
[ "$MODE" != test ] && "$PY" drbundle.py split "bundles/$RUN.zip" --seed 7 --ratios 0.2,0.4,0.4 $REVIEW

echo "== viewer"; "$PY" make_trace_viewer.py "$OUT/agent_traces.jsonl" -o "$OUT/trace_viewer.html"
if [ "$MODE" = test ]; then
  "$PY" -c "import json,sys;t=json.loads(open(sys.argv[1],encoding='utf-8').readline());open(sys.argv[2],'w',encoding='utf-8').write(json.dumps(t,indent=1));print(json.dumps(t['grader'],indent=1))" "$OUT/agent_traces.jsonl" "$OUT/trace_$TEST.json"
  echo "full trace: $OUT/trace_$TEST.json   viewer: $OUT/trace_viewer.html"
fi
