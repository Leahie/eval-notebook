"""Convert DoubleRead v2 compositions into data/doubleread/traces.jsonl.

Input: a JSON list of v2 specs (canvas, layers, pivot, concepts, ...), e.g. the sandbox's v2_samples.json.
Optional per-spec fields picked up if present:
  "model"      which model composed it
  "decode"     blind-decode results, e.g. {"decoder": "...", "answers": {"keyhole": true, "person in a doorway": true}}
  "ablate_decode"  same, for the pivot-ablated render
  "rarity"     e.g. {"tier": "rare", "score": 0.12}
  "grader"     {"pass": bool, "score": ..., "detail": "..."}; if absent, the sandbox's hand "note" is used.
The image is drawn in the browser by v2_render.js, so no PNGs are needed.

Usage: python adapters/doubleread.py --samples ../path/to/v2_samples.json
"""
import argparse, json
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--samples", required=True)
ap.add_argument("--out", default="data/doubleread")
ap.add_argument("--experiment", default="sandbox", help="name for this run")
a = ap.parse_args()

specs = json.loads(Path(a.samples).read_text(encoding="utf-8"))
out = Path(a.out)
out.mkdir(parents=True, exist_ok=True)
traces = []
for s in specs:
    g = s.get("grader")
    if g is None and s.get("note"):
        verdict, headline, *rest = s["note"] + [""]
        g = {"pass": verdict == "pass", "score": verdict, "detail": f"(hand note from sandbox) {headline}. {rest[0] if rest else ''}".strip()}
    spec = {k: s[k] for k in ("canvas", "background", "layers") if k in s}
    traces.append({
        "id": f"{a.experiment}:{s['id']}",
        "experiment": a.experiment,
        "eval": "doubleread",
        # outputs for the same prompt share a group (graded together: variety, best pick)
        "group": s.get("group") or s.get("brief"),
        "model": s.get("model", "unknown"),
        "condition": s.get("condition", "invent"),
        "summary": f"{s.get('brief', '')}  [{' + '.join(s.get('concepts', []))}]",
        "input": {"brief": s.get("brief"), "concepts": s.get("concepts", []), "distractors": s.get("distractors", [])},
        "output": {"spec": spec, "pivot": s.get("pivot", []), "intention": s.get("intention"),
                   "decode": s.get("decode"), "ablate_decode": s.get("ablate_decode"), "rarity": s.get("rarity")},
        "grader": g,
        "meta": {"layers": len(s.get("layers", [])), "has_solids": any(L.get("kind") == "solids" for L in s.get("layers", []))},
    })
# Keep traces from other experiments; replace this experiment's traces.
tf = out / "traces.jsonl"
exp = traces[0]["experiment"] if traces else None
old = [json.loads(l) for l in tf.read_text(encoding="utf-8").splitlines() if l.strip()] if tf.exists() else []
traces = [t for t in old if t.get("experiment") not in (exp, None)] + traces
tf.write_text("\n".join(json.dumps(t) for t in traces) + "\n", encoding="utf-8")
(out / "traces.full.jsonl").unlink(missing_ok=True)  # an old sample is stale now; re-run adapters/sample.py
print(f"{len(traces)} traces now in {out / 'traces.jsonl'}")
