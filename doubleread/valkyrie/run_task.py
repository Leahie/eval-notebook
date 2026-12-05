"""Valkyrie run_cmd: compose + grade ONE DoubleRead task, write the trace where Valkyrie keeps it.

The task id is the brief id (D01, D22, ...). The composer only ever sees the brief text (generate.py passes
b["brief"]; the reference answer is added to the trace afterwards). Outputs:
  /logs/doubleread/trace.json    full agent trace (messages, tool calls, states, checks, blind decode, grade)
  /logs/doubleread/result.json   {"task_id", "pass", "score", "first_failure", "spent_usd"}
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
a = ap.parse_args()

bid = a.task_id.split("/")[-1].strip()
OUT.mkdir(parents=True, exist_ok=True)
model = a.model.split("/", 1)[1] if a.model.startswith(("modal/", "anthropic/")) else a.model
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
for f in (HERE / "runs" / run).glob("*.png"):
    shutil.copy(f, OUT / f.name)
(OUT / "result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
Path("doubleread_result.json").write_text(json.dumps(result), encoding="utf-8")
print(json.dumps(result))
sys.exit(0 if traces.exists() else 1)  # a graded fail is still a finished task; only a crash is an agent error
