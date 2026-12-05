"""Pick a diverse review sample from data/<eval>/traces.jsonl and order it so the first 30 cover the most ground.

Diversity = round-robin over strata (default: item x condition x model). Traces from each stratum are shuffled,
then dealt one per stratum in turn, so trace 1..k spans k different strata before any stratum repeats.

  python adapters/sample.py --eval voice --n 100                 # rewrites data/voice/traces.jsonl in that order
  python adapters/sample.py --eval voice --n 100 --strata meta.item,condition --experiment el_full
Original order is kept in traces.full.jsonl, and labels are untouched (they are keyed by trace id).
"""
import argparse, json, random, shutil
from collections import defaultdict
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--eval", required=True)
ap.add_argument("--n", type=int, default=100)
ap.add_argument("--strata", default="meta.item,condition,model", help="comma-separated fields; dots go into nested dicts")
ap.add_argument("--experiment", default=None, help="only sample traces from this experiment")
ap.add_argument("--seed", type=int, default=0)
a = ap.parse_args()

d = Path("data") / a.eval
full = d / "traces.full.jsonl"
if not full.exists():
    shutil.copyfile(d / "traces.jsonl", full)
traces = [json.loads(l) for l in full.read_text(encoding="utf-8").splitlines() if l.strip()]
pool = [t for t in traces if not a.experiment or t.get("experiment") == a.experiment]


def get(t, field):
    for k in field.split("."):
        t = t.get(k) if isinstance(t, dict) else None
    return str(t)


rng = random.Random(a.seed)
groups = defaultdict(list)
for t in pool:
    groups[tuple(get(t, f) for f in a.strata.split(","))].append(t)
keys = list(groups)
rng.shuffle(keys)
for k in keys:
    rng.shuffle(groups[k])
picked = []
while len(picked) < min(a.n, len(pool)):
    for k in keys:
        if groups[k] and len(picked) < a.n:
            picked.append(groups[k].pop())
(d / "traces.jsonl").write_text("\n".join(json.dumps(t) for t in picked) + "\n", encoding="utf-8")
print(f"{len(picked)} of {len(pool)} traces from {len(keys)} strata -> {d / 'traces.jsonl'} (all traces kept in {full.name})")
if len(pool) < a.n:
    print(f"note: only {len(pool)} traces available; generate more to reach {a.n}")
