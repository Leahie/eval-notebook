"""Write the DoubleRead replacement tasks as a Valkyrie (Harbor-format) dataset folder.

  python valkyrie/build_dataset.py                 # 30 tasks from fixtures/tasks_dataset30.json -> valkyrie/tasks/
  python valkyrie/build_dataset.py --all           # all 44 D-series briefs
  valk dataset push doubleread/replacement valkyrie/tasks --tag v1

Each task folder: task.toml, instruction.md (the brief only; the reference answer is NOT written anywhere the
agent can read), tests/test.sh (turns the grader result into /logs/verifier/reward.txt).
"""
import argparse
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("--all", action="store_true")
ap.add_argument("--out", default=str(ROOT / "valkyrie" / "tasks"))
a = ap.parse_args()

briefs = json.loads((ROOT / "fixtures" / "briefs_dataset.json").read_text(encoding="utf-8"))["briefs"]
ids = [b["id"] for b in briefs] if a.all else json.loads((ROOT / "fixtures" / "tasks_dataset30.json").read_text(encoding="utf-8"))["ids"]
by_id = {b["id"]: b for b in briefs}
out = Path(a.out)
shutil.rmtree(out, ignore_errors=True)

TOML = '''version = "1.0"

[metadata]
benchmark = "doubleread"
task_id = "{id}"
domain = "{domain}"
difficulty = "{difficulty}"
source = "Pitt Ads Object Replacement, image {image_id} (brief paraphrased)"

[agent]
timeout_sec = 1800.0

[verifier]
timeout_sec = 120.0

[environment]
docker_image = "nikolaik/python-nodejs:python3.12-nodejs22"
workdir = "/app"
cpus = 2
memory_mb = 4096
'''
INSTR = '''# DoubleRead: replacement visual metaphor

Design a two-value poster that makes this point with a replacement metaphor: show one object in the slot where
another object belongs, so the viewer reads both and gets the message.

Brief: {brief}

Build it with the DoubleRead shape-kit tools (thumbnails, then masses, then develop) and submit one final design.
'''
TEST = '''#!/bin/bash
# Reward = 1 when the run passes the DoubleRead score: produced (code) AND blind decode of shown + absent object
# with ablation (Haiku) AND judge (Sonnet: A legible, on brief), else 0. The grader ran at the end of the agent command and
# wrote its result next to the trace; see doubleread/TASK_AND_EVAL.md for every check.
mkdir -p /logs/verifier
python3 - <<'PY'
import json, pathlib
p = pathlib.Path("/app/doubleread_result.json")
r = json.loads(p.read_text()) if p.exists() else {}
ok = r.get("pass") is True and r.get("task_id") == "{id}"
pathlib.Path("/logs/verifier/reward.txt").write_text("1" if ok else "0")
print(json.dumps({"task": "{id}", "reward": int(ok), "first_failure": r.get("first_failure")}))
PY
'''
for i in ids:
    b = by_id[i]
    d = out / i
    (d / "tests").mkdir(parents=True)
    (d / "task.toml").write_text(TOML.format(id=i, domain=b.get("domain", ""), difficulty=b.get("difficulty", ""),
                                             image_id=b.get("provenance", {}).get("image_id", "")), encoding="utf-8", newline="\n")
    (d / "instruction.md").write_text(INSTR.format(brief=b["brief"]), encoding="utf-8", newline="\n")
    (d / "tests" / "test.sh").write_text(TEST.replace("{id}", i), encoding="utf-8", newline="\n")
    (d / "tests" / "test.sh").chmod(0o755)
(out / "metric.py").write_text('''"""Dataset score = share of tasks whose DoubleRead grader passed end to end."""


def compute(rewards):
    rewards = [float(r or 0) for r in rewards]
    return sum(rewards) / len(rewards) if rewards else 0.0
''', encoding="utf-8")
print(f"wrote {len(ids)} tasks -> {out}")
