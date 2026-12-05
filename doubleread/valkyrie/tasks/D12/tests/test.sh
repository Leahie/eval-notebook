#!/bin/bash
# Reward = 1 when the DoubleRead grader passed end to end (code checks + blind decode of shown AND absent object
# by a different model family + pivot ablation), else 0. The grader ran at the end of the agent command and
# wrote its result next to the trace; see doubleread/TASK_AND_EVAL.md for every check.
mkdir -p /logs/verifier
python3 - <<'PY'
import json, pathlib
p = pathlib.Path("/app/doubleread_result.json")
r = json.loads(p.read_text()) if p.exists() else {}
ok = r.get("pass") is True and r.get("task_id") == "D12"
pathlib.Path("/logs/verifier/reward.txt").write_text("1" if ok else "0")
print(json.dumps({"task": "D12", "reward": int(ok), "first_failure": r.get("first_failure")}))
PY
