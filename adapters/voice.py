"""Convert the voice emphasis eval output (run_full.py) into data/voice/traces.jsonl.

One trace per minimal pair (item x condition): clip A is spoken for context A, clip B for context B.
The human question: does A audibly stress target A, and B stress target B?

Usage (from the eval-notebook folder):
  python adapters/voice.py --src ../voice-eval/el_full --items ../voice-eval/items.json
"""
import argparse, json, shutil
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--src", default="../voice-eval/el_full", help="folder with results.json and the .mp3 clips")
ap.add_argument("--items", default="../voice-eval/items.json")
ap.add_argument("--out", default="data/voice")
ap.add_argument("--threshold", type=float, default=0.5)
ap.add_argument("--experiment", default=None, help="name for this run (default: the --src folder name)")
a = ap.parse_args()

src, out = Path(a.src), Path(a.out)
res = json.loads((src / "results.json").read_text(encoding="utf-8"))
items = {it["id"]: it for it in json.loads(Path(a.items).read_text(encoding="utf-8"))}
clips = {c["clip"]: c for c in res["clips"]}
(out / "media").mkdir(parents=True, exist_ok=True)


def media(clip_name):
    """Copy the clip's mp3 into data/voice/media and return its path relative to data/voice."""
    for cand in (f"{clip_name}.wav.mp3", f"{clip_name}.mp3"):
        p = src / cand
        if p.exists():
            dst = out / "media" / f"{clip_name}.mp3"
            if not dst.exists() or dst.stat().st_size != p.stat().st_size:
                shutil.copyfile(p, dst)
            return f"media/{clip_name}.mp3"
    return None


def clip_view(name, label, ctx=None):
    c = clips.get(name)
    if not c or c.get("error"):
        return None
    return {"label": label, "clip": name, "audio": media(name), "text": c.get("text"), "previous_text": c.get("previous_text"),
            "words": c.get("words", []), "top_word": c.get("top_word"), "q": ctx and ctx["q"], "target": ctx and ctx["target"]}


EXP = a.experiment or src.name
traces, skipped = [], []
for p in res["pairs"]:
    it = items.get(p["item"])
    cond = p["cond"]
    if it is None or p.get("delta") is None:
        skipped.append(f"{p['item']}_{cond} ({p.get('note') or 'no delta'})")
        continue
    A = clip_view(f"{p['item']}_{cond}_0", "A", it["contexts"][0])
    B = clip_view(f"{p['item']}_{cond}_1", "B", it["contexts"][1])
    if not A or not B:
        skipped.append(f"{p['item']}_{cond} (clip missing)")
        continue
    flats = [v for v in (clip_view(f"{p['item']}_flat_v2_{k}", f"Flat take {k + 1}") for k in range(3)) if v]
    noise = res.get("noise", {}).get(p["item"], {})
    model = A and clips[A["clip"]].get("model")
    traces.append({
        "id": f"{EXP}:{p['item']}_{cond}",
        "experiment": EXP,
        "eval": "voice",
        "model": model,
        "condition": cond,
        "summary": f"{it['spoken']}  [{it['contexts'][0]['target']} / {it['contexts'][1]['target']}]",
        "input": {"spoken": it["spoken"], "raw": it.get("raw"), "kind": it.get("kind"),
                  "contexts": it["contexts"], "must_hear": it.get("must_hear", [])},
        "output": {"clips": [A, B], "reference": flats},
        "grader": {"pass": bool(p["pass_"]), "score": p["delta"], "threshold": a.threshold,
                   "detail": f"pair delta {p['delta']:+.3f} (pass if > {a.threshold}); flat-take noise for this item: "
                             f"mean {noise.get('mean_abs')}, max {noise.get('max_abs')}"},
        "meta": {"item": p["item"], "kind": it.get("kind"), "cue": cond.startswith("cue"), "context_as_previous_text": cond.startswith("ctx")},
    })

# Keep traces from other experiments; replace this experiment's traces.
tf = out / "traces.jsonl"
exp = traces[0]["experiment"] if traces else None
old = [json.loads(l) for l in tf.read_text(encoding="utf-8").splitlines() if l.strip()] if tf.exists() else []
traces = [t for t in old if t.get("experiment") not in (exp, None)] + traces
tf.write_text("\n".join(json.dumps(t) for t in traces) + "\n", encoding="utf-8")
(out / "traces.full.jsonl").unlink(missing_ok=True)  # an old sample is stale now; re-run adapters/sample.py
print(f"{len(traces)} traces now in {out / 'traces.jsonl'}")
if skipped:
    print("skipped:", ", ".join(skipped))
