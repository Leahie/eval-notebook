"""Reorder data/<eval>/traces.jsonl so the first N traces are as varied as possible.

The FAQ says to start with diverse traces: the first 30 you label should cover different prompts,
models, conditions and grader verdicts, not 30 of the same thing. This greedily picks, at each step,
the trace whose feature values have been seen least so far (round-robin across every feature at once).
Features: group (prompt), model, condition, experiment, grader pass/fail, and every meta.* value.

Labels are keyed by trace id, so reordering never loses them.

Usage:
  python adapters/sample.py data/doubleread/traces.jsonl             # reorder in place
  python adapters/sample.py data/doubleread/traces.jsonl --first 30  # only the first 30 are optimized
  python adapters/sample.py data/doubleread/traces.jsonl --seed 1    # tie-break order
"""
import argparse, json, random
from collections import Counter
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("traces")
ap.add_argument("--first", type=int, default=30, help="how many leading traces to optimise for variety (rest keep order)")
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--out", help="write here instead of in place")
a = ap.parse_args()

path = Path(a.traces)
traces = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def features(t: dict) -> list[tuple[str, str]]:
    meta, inp, grader = t.get("meta") or {}, t.get("input") or {}, t.get("grader") or {}
    group = t.get("group") or meta.get("group") or meta.get("item") or inp.get("brief") or inp.get("prompt")
    f = [("group", str(group)), ("model", str(t.get("model"))), ("condition", str(t.get("condition"))),
         ("experiment", str(t.get("experiment"))), ("grader", str(grader.get("pass")))]
    f += [(f"meta.{k}", str(v)) for k, v in meta.items() if k not in ("group", "item")]
    return f


rng = random.Random(a.seed)
remaining = traces[:]
rng.shuffle(remaining)
seen: Counter = Counter()
picked: list[dict] = []
while remaining and len(picked) < a.first:
    # score = how often this trace's feature values were already picked; lowest wins
    best = min(remaining, key=lambda t: sum(seen[f] for f in features(t)))
    picked.append(best)
    seen.update(features(best))
    remaining.remove(best)
picked_ids = {t["id"] for t in picked}
rest = [t for t in traces if t["id"] not in picked_ids]   # original order for the tail

out = Path(a.out) if a.out else path
out.write_text("\n".join(json.dumps(t, ensure_ascii=False) for t in picked + rest) + "\n", encoding="utf-8")
cov = Counter(k for t in picked for k, _ in features(t))
distinct = {k: len({v for t in picked for kk, v in features(t) if kk == k}) for k in cov}
print(f"wrote {len(picked) + len(rest)} traces to {out}; first {len(picked)} cover: " +
      ", ".join(f"{k}={n}" for k, n in sorted(distinct.items())))
