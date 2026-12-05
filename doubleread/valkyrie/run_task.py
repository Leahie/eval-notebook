"""Valkyrie run_cmd: compose + grade ONE DoubleRead task, write the trace where Valkyrie keeps it.

The task id is the brief id (D01, D22, ...). The composer only ever sees the brief text (generate.py passes
b["brief"]; the reference answer is added to the trace afterwards). Outputs:
  /logs/doubleread/trace.json    full agent trace (messages, tool calls, states, checks, blind decode, grade)
  /logs/doubleread/result.json   {"task_id", "pass", "grader", "gates", "first_failed_gate", ...}
  pass = DoubleRead score (produced + blind decode + Sonnet judge) when evals/doubleread_score.py is present
  <cwd>/doubleread_result.json   same result, read by the task's tests/test.sh to write the reward
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent  # /bundle/doubleread
OUT = Path(os.environ.get("DOUBLEREAD_LOG_DIR", "/logs/doubleread"))

ap = argparse.ArgumentParser()
ap.add_argument("problem_statement_path")
ap.add_argument("task_id")
ap.add_argument("--model", required=True)
ap.add_argument("--version", default="v4k_kit")
ap.add_argument("--max-usd", default="3.0")
ap.add_argument("--judge", default="true", help="true = DoubleRead score gate 3 (Sonnet judge: A legible, on brief)")
a = ap.parse_args()

bid = a.task_id.split("/")[-1].strip()
OUT.mkdir(parents=True, exist_ok=True)
# --model: sonnet | opus | haiku | claude-* (Anthropic key); qwen | kimi | glm | modal/<org>/<name> (Modal Model APIs);
# gateway:<provider>/<model> or openai/... google/... xai/... (Vercel AI Gateway, AI_GATEWAY_API_KEY)
m = a.model.strip()
if m.startswith(("anthropic/", "modal/")):
    m = m.split("/", 1)[1]
elif m.split("/", 1)[0] in ("openai", "google", "xai", "mistral", "deepseek", "meta", "amazon", "cohere", "perplexity"):
    m = "gateway:" + m
model = m
if model != "qwen":  # MODAL_MODEL pins the Qwen dashboard name; it must not override kimi/glm/other Modal ids
    os.environ.pop("MODAL_MODEL", None)
run = f"valk-{a.version}-{bid}"
cmd = [sys.executable, "generate.py", "--version", a.version, "--composer", model, "--brief-set", "dataset",
       "--briefs", bid, "--samples", "1", "--workers", "1", "--max-usd", str(a.max_usd), "--run", run]
with open(OUT / "run.log", "w", encoding="utf-8") as log:
    rc = subprocess.run(cmd, cwd=HERE, stdout=log, stderr=subprocess.STDOUT).returncode

traces = HERE / "runs" / run / "agent_traces.jsonl"
result = {"task_id": bid, "model": model, "version": a.version, "pass": False, "score": None, "first_failure": None, "exit_code": rc}
if traces.exists() and traces.read_text(encoding="utf-8").strip():
    t = json.loads(traces.read_text(encoding="utf-8").splitlines()[0])
    (OUT / "trace.json").write_text(json.dumps(t, indent=1), encoding="utf-8")
    g = t.get("grader", {})
    result.update({"pass": g.get("pass") is True, "score": g.get("score"), "first_failure": g.get("first_failure")})
# Headline DoubleRead score (evals/doubleread_score.py, PR 6): produced + blind decode + judge gates.
# Falls back to the decoder-only grader above when that script is absent or fails.
score_py = HERE / "evals" / "doubleread_score.py"
if traces.exists() and score_py.exists():
    cmd = [sys.executable, str(score_py), str(traces), "--name", f"valk_{bid}", "--max-usd", str(a.max_usd)]
    if a.judge.lower() in ("1", "true", "yes"):
        cmd.insert(4, "--judge")
    with open(OUT / "score.log", "w", encoding="utf-8") as log:
        src = subprocess.run(cmd, cwd=HERE, stdout=log, stderr=subprocess.STDOUT).returncode
    sf = HERE / "results" / "score" / f"valk_{bid}.json"
    if src == 0 and sf.exists():
        sc = json.loads(sf.read_text(encoding="utf-8"))
        r0 = sc["runs"][0]
        p = r0["pass"] if r0.get("pass") is not None else r0["pass_12"]
        result.update({"grader": "doubleread_score", "gates_used": sc["gates_used"], "decoder_only_pass": result["pass"],
                       "pass": bool(p), "first_failed_gate": r0.get("first_failed_gate"),
                       "gates": {k: r0.get(k) for k in ("produced", "decode", "judge", "decode_failed", "judge_detail")}})
        shutil.copy(sf, OUT / "score.json")
result.setdefault("grader", "decoder_only")
for f in (HERE / "runs" / run).glob("*.png"):
    shutil.copy(f, OUT / f.name)
(OUT / "result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
Path("doubleread_result.json").write_text(json.dumps(result), encoding="utf-8")
print(json.dumps(result))
sys.exit(0 if traces.exists() else 1)  # a graded fail is still a finished task; only a crash is an agent error
