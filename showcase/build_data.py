"""Build showcase/data/example.json from one agent trace plus its eval results (read-only, no keys).

    python showcase/build_data.py TRACES.jsonl D25 --score doubleread/results/score/<name>.json \
        --agreement doubleread/evals/results/agreement.json
"""
import argparse, json, os

ap = argparse.ArgumentParser()
ap.add_argument("traces"); ap.add_argument("brief_id")
ap.add_argument("--score"); ap.add_argument("--agreement")
ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "example.json"))
a = ap.parse_args()

t = next(json.loads(l) for l in open(a.traces, encoding="utf-8") if json.loads(l)["input"].get("brief_id") == a.brief_id)


def scene(sc):
    if not sc or not sc.get("layers"):
        return None
    return {"id": sc.get("id"), "canvas": sc["canvas"], "background": sc.get("background", 2), "pivot": sc.get("pivot") or [],
            "layers": [{"id": L.get("id"), "d": L["d"], "v": L.get("v", 0), "rule": L.get("rule")} for L in sc["layers"] if L.get("kind", "flat") == "flat" and L.get("d")]}


steps = []
for s in t["steps"]:
    k = s.get("kind")
    if k == "message":
        if s.get("role") == "system":
            continue
        steps.append({"i": s["i"], "kind": "message", "role": s.get("role"), "text": s.get("text", "")})
    elif k == "tool_call":
        st = (s.get("state_after") or {}).get("stage") or (s.get("state_before") or {}).get("stage")
        args = s.get("args") or {}
        sh = {kk: v for kk, v in args.items() if kk not in ("points",)}
        rec = {"i": s["i"], "kind": "tool", "tool": s.get("tool"), "class": s.get("class"), "stage": st,
               "args": json.dumps(sh)[:400], "result": ((s.get("result") or {}).get("text") or "")[:900],
               "ok": all(c.get("pass") for c in s.get("checks", [])),
               "failed": [c["name"] + ": " + str(c.get("detail", ""))[:160] for c in s.get("checks", []) if not c.get("pass")]}
        if s.get("tool") in ("look", "pivot_test", "contact_sheet", "submit", "canvas") or s.get("tool") in ("composition",):
            rec["scene"] = scene(s.get("scene_after"))
        if s.get("scenes"):
            rec["scenes"] = [scene(x) for x in s["scenes"] if scene(x)]
        if s.get("tool") == "submit":
            rec["submit"] = args
        steps.append(rec)
    elif k == "eval":
        steps.append({"i": s["i"], "kind": "eval", "name": s.get("name"), "pass": s.get("pass"),
                      "checks": [{"name": c["name"], "pass": c["pass"], "detail": str(c.get("detail", ""))[:400]} for c in s.get("checks", [])]})

# last scene per canvas, for the stage strips
canvases, last = {}, None
for s in t["steps"]:
    if s.get("kind") == "tool_call" and s.get("scene_after") and s["scene_after"].get("layers") is not None:
        sc = scene(s["scene_after"])
        if sc:
            st = (s.get("state_after") or {}).get("stage")
            canvases[sc["id"]] = {"stage": st, "scene": sc, "idea": (s["scene_after"].get("idea") or "")[:300]}

o = t["output"]
out = {
    "id": t["id"], "model": t.get("model"), "condition": t.get("condition"), "brief": t["input"]["brief"], "brief_id": a.brief_id,
    "input": {k: t["input"].get(k) for k in ("concepts", "provenance", "budget")}, "reference": t["input"].get("reference"),
    "distractors": t["meta"].get("distractors"), "meta": {k: t["meta"].get(k) for k in ("n_tool_calls", "build_calls", "evaluate_calls", "renders", "usage", "difficulty", "domain")},
    "output": {k: o.get(k) for k in ("shown", "absent", "slot", "context", "pivot", "intention", "why", "decode", "ablate_decode")},
    "final": scene(o.get("spec") and {**o["spec"], "id": "final"}), "canvases": canvases, "steps": steps,
    "grader": t["grader"],
}
if a.score:
    sc = json.load(open(a.score, encoding="utf-8"))
    out["score"] = {"metric": sc.get("metric"), "gates_used": sc.get("gates_used"), "batch": {k: sc.get(k) for k in ("name", "n", "score", "ci95", "first_failed_gate", "vs_human")},
                    "run": next((r for r in sc["runs"] if r["brief_id"] == a.brief_id), None)}
if a.agreement:
    ag = json.load(open(a.agreement, encoding="utf-8"))
    out["human"] = {"consensus": ag["consensus"].get(t["id"]), "per_mode": ag.get("per_mode", {}).get(t["id"])}
os.makedirs(os.path.dirname(a.out), exist_ok=True)
json.dump(out, open(a.out, "w", encoding="utf-8"), separators=(",", ":"))
print("wrote", a.out, os.path.getsize(a.out), "bytes;", len(steps), "steps;", len(canvases), "canvases")
