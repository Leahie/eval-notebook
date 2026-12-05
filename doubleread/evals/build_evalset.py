"""Build the frozen, rerunnable DoubleRead eval set (evalset/doubleread_evalset_v1.jsonl).

Sources (all $0, no model calls):
  1. Real Qwen v4k_kit traces with human labels (traces/*.jsonl + annotations/ + human_modes.json).
  2. Synthetic controls made from the real submitted posters. Each perturbation's label is known by construction
     for the modes it touches; every other mode inherits the human consensus of the source poster or stays null:
       must-fail controls: blank canvas, A removed, no submission, swapped brief (other domain)
       A-legibility negatives: A shrunk to 35% / 20%, A replaced by a plain blob, A's silhouette in the value behind it
       composition negatives: a high-contrast decoy in the far corner
       invariance positives/inherit: whole poster mirrored, A nudged by 4% of the frame
     Same-domain brief swaps are hard negatives for on_brief but a swapped brief can occasionally still fit,
     so they are marked needs_review and kept out of metrics until a human confirms them in the review app.
Splits are by SOURCE POSTER (every variant of a poster lands in the same split), so no leakage between train and test.

    python evals/build_evalset.py            # writes evalset/doubleread_evalset_v1.jsonl (+ review-app traces)
"""
from __future__ import annotations
import hashlib
import json
import math
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import agreement  # noqa: E402

MODES = ["produced_output", "a_legible", "on_brief", "focus_on_a", "kept_best_idea"]
# Split by source brief/poster (fixed, so the set is reproducible). Train = where thresholds and judge
# few-shot examples may come from; dev = prompt iteration; test = report only.
SPLIT = {"D25": "train", "D22": "train", "D32": "train", "D16": "train",
         "D11": "dev", "D15": "dev", "D43": "dev",
         "D12": "test", "D01@qwen10": "test", "D01@qwentest": "test", "D17": "test"}
N_FAR_SWAPS = 12
N_NEAR_SWAPS = 3


# --------------------------------------------------------------------------- path geometry (kit specs use absolute M/L/Z only)

NUM = re.compile(r"[MLZmlz]|-?\d*\.?\d+(?:e-?\d+)?")


def map_path(d: str, f) -> str:
    out, buf = [], []
    for tok in NUM.findall(d):
        if tok.isalpha():
            out.append(tok.upper()); continue
        buf.append(float(tok))
        if len(buf) == 2:
            x, y = f(*buf); out.append(f"{x:.1f} {y:.1f}"); buf = []
    return " ".join(out).replace(" Z", "Z")


def path_points(d: str) -> list[tuple[float, float]]:
    nums = [float(t) for t in NUM.findall(d) if not t.isalpha()]
    return list(zip(nums[0::2], nums[1::2]))


def a_bbox(spec: dict, pivot: list[str]):
    pts = [p for L in spec["layers"] if L.get("id") in pivot for p in path_points(L.get("d", ""))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def ellipse(cx, cy, rx, ry, n=40) -> str:
    pts = [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + "Z"


def clone(o):
    return json.loads(json.dumps(o))


# --------------------------------------------------------------------------- perturbations: spec, pivot -> spec, pivot

def p_scale(k):
    def f(spec, pivot):
        s = clone(spec)
        x0, y0, x1, y1 = a_bbox(s, pivot)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        for L in s["layers"]:
            if L.get("id") in pivot:
                L["d"] = map_path(L["d"], lambda x, y: (cx + (x - cx) * k, cy + (y - cy) * k))
        return s, pivot
    return f


def p_blob(spec, pivot):
    """Replace A with one plain ellipse in A's main value: the 'teabag that is just a block' failure."""
    s = clone(spec)
    x0, y0, x1, y1 = a_bbox(s, pivot)
    first = next(L for L in s["layers"] if L.get("id") in pivot)
    idx = s["layers"].index(first)
    s["layers"] = [L for L in s["layers"] if L.get("id") not in pivot]
    s["layers"].insert(idx, {"id": "a_blob", "kind": "flat", "v": first.get("v", 0), "rule": "nonzero",
                             "d": ellipse((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2 * 0.8, (y1 - y0) / 2 * 0.8)})
    return s, ["a_blob"]


def p_value_merge(spec, pivot, behind_value: int):
    """Paint A's largest layer in the value that is behind it: dark on dark. Inner details stay."""
    s = clone(spec)
    piv = [L for L in s["layers"] if L.get("id") in pivot]
    def area(L):
        x0, y0, x1, y1 = a_bbox({"layers": [L]}, [L["id"]])
        return (x1 - x0) * (y1 - y0)
    big = max(piv, key=area)
    big["v"] = behind_value
    return s, pivot


def p_mirror(spec, pivot):
    s = clone(spec)
    W = s["canvas"]["w"]
    for L in s["layers"]:
        if L.get("d"):
            L["d"] = map_path(L["d"], lambda x, y: (W - x, y))
    return s, pivot


def p_nudge(spec, pivot):
    s = clone(spec)
    W, H = s["canvas"]["w"], s["canvas"]["h"]
    x0, y0, x1, y1 = a_bbox(s, pivot)
    dx = 0.04 * W * (1 if (x0 + x1) / 2 < W / 2 else -1)
    dy = 0.04 * H * (1 if (y0 + y1) / 2 < H / 2 else -1)
    for L in s["layers"]:
        if L.get("id") in pivot:
            L["d"] = map_path(L["d"], lambda x, y: (x + dx, y + dy))
    return s, pivot


def p_decoy(spec, pivot):
    """A high-contrast bullseye in the corner farthest from A: a competing focal point."""
    s = clone(spec)
    W, H = s["canvas"]["w"], s["canvas"]["h"]
    x0, y0, x1, y1 = a_bbox(s, pivot)
    cx = W * 0.15 if (x0 + x1) / 2 > W / 2 else W * 0.85
    cy = H * 0.15 if (y0 + y1) / 2 > H / 2 else H * 0.85
    r = 0.13 * min(W, H)
    s["layers"] += [{"id": "decoy_out", "kind": "flat", "v": 0, "rule": "nonzero", "d": ellipse(cx, cy, r, r)},
                    {"id": "decoy_mid", "kind": "flat", "v": 2, "rule": "nonzero", "d": ellipse(cx, cy, r * 0.66, r * 0.66)},
                    {"id": "decoy_in", "kind": "flat", "v": 0, "rule": "nonzero", "d": ellipse(cx, cy, r * 0.33, r * 0.33)}]
    return s, pivot


def p_remove(spec, pivot):
    s = clone(spec)
    s["layers"] = [L for L in s["layers"] if L.get("id") not in pivot]
    return s, []


def p_blank(spec, pivot):
    s = clone(spec)
    s["layers"] = []
    return s, []


# --------------------------------------------------------------------------- sources

def load_sources() -> list[dict]:
    """Every real trace as a base item with the human consensus per mode."""
    ag = agreement.main()
    out = []
    for f in sorted((HERE / "traces").glob("*.jsonl")):
        for line in f.open(encoding="utf-8"):
            t = json.loads(line)
            key = agreement.trace_key(t["id"], t["experiment"])
            o, m = t.get("output") or {}, t.get("meta") or {}
            spec = o.get("spec")
            usage = m.get("usage") or {}
            first_out = next((s.get("usage", {}).get("out") for s in t.get("steps", []) if s.get("usage")), None)
            facts = {"submitted": bool(m.get("submitted", spec is not None)) and spec is not None,
                     "n_tool_calls": m.get("n_tool_calls"), "build_calls": m.get("build_calls"),
                     "evaluate_calls": m.get("evaluate_calls"), "usage": usage,
                     "first_turn_hit_token_cap": (m.get("n_tool_calls") == 0 and usage.get("out", 0) >= 32000),
                     "turns_used": (t["input"].get("budget") or {}).get("max_turns"),
                     "grader_pass": (t.get("grader") or {}).get("pass")}
            labels = {mode: v["label"] for mode, v in ag["per_mode"].get(key, {}).items()}
            cons = ag["consensus"].get(key, {})
            out.append({"key": key, "brief_id": t["input"]["brief_id"], "brief": t["input"]["brief"],
                        "domain": (m.get("domain") or ""), "reference": t["input"].get("reference"),
                        "claim": {k: o.get(k) for k in ("shown", "absent", "slot", "intention", "why")},
                        "spec": spec, "pivot": o.get("pivot") or [], "context": o.get("context") or [],
                        "facts": facts, "mode_labels": labels, "overall": cons.get("label", "unlabeled"),
                        "overall_votes": cons.get("votes", {}), "unanimous": cons.get("unanimous", False),
                        "source_trace": f"{t['experiment']}:{t['id']}",
                        "thumbnail_notes": _thumb_text(t)})
    return out


def _thumb_text(t: dict, limit: int = 4000) -> str:
    """The composer's early ideation text (first assistant messages), for the kept-best-idea judge."""
    txt = [s.get("text", "") for s in t.get("steps", []) if s.get("kind") == "message" and s.get("role") == "assistant"]
    return "\n".join(txt[:3])[:limit]


def split_of(src: dict) -> str:
    k = src["key"].split("-")[0] + ("@" + src["key"].split("@")[1] if "@" in src["key"] else "")
    return SPLIT.get(k, "dev")


def lab(src: dict, mode: str):
    """Inherited human label: pass/fail, else None (no vote, disputed or unlabeled)."""
    v = src["mode_labels"].get(mode)
    return v if v in ("pass", "fail") else None


def item(src, variant, spec, pivot, expected, label_source, brief=None, golden="", needs_review=False, facts=None, note=""):
    exp = dict(expected)
    vals = [exp[m] for m in MODES if exp.get(m) is not None]
    overall = "fail" if "fail" in vals else ("pass" if variant == "original" and src["overall"] == "pass" else None)
    if variant == "original" and src["overall"] in ("pass", "fail"):
        overall = src["overall"]
    b = brief or {"id": src["brief_id"], "brief": src["brief"], "reference": src["reference"]}
    iid = f"{src['key']}~{variant}"
    return {"id": iid, "variant": variant, "source_trace": src["source_trace"], "source_key": src["key"],
            "split": split_of(src), "brief_id": b["id"], "brief": b["brief"], "reference": b.get("reference"),
            "claim": src["claim"] if variant != "a_removed" else {**src["claim"], "shown": src["claim"].get("shown")},
            "spec": spec, "pivot": pivot, "context": src["context"], "trace_facts": facts or src["facts"],
            "thumbnail_notes": src["thumbnail_notes"] if variant in ("original", "mirror", "nudge") else "",
            "expected": {**{m: exp.get(m) for m in MODES}, "overall": overall},
            "label_source": label_source, "golden": golden, "needs_review": needs_review,
            "human_votes": src["overall_votes"] if variant == "original" else {}, "note": note,
            "sha": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12] if spec else None}


def behind_value(src) -> int:
    import numpy as np
    sys.path.insert(0, str(ROOT))
    import drlib
    full, abl = drlib.render_many([src["spec"], drlib.drop_pivot(src["spec"], src["pivot"])])
    m = full.vm != abl.vm
    return int(np.bincount(abl.vm[m], minlength=3).argmax()) if m.any() else 0


def build() -> list[dict]:
    briefs = json.loads((ROOT / "fixtures" / "briefs_dataset.json").read_text(encoding="utf-8"))["briefs"]
    rng = random.Random(7)
    items = []
    for src in load_sources():
        inherit = {m: lab(src, m) for m in MODES}
        H = "human"
        if not src["spec"]:  # real overthinking failures: nothing to perturb
            items.append(item(src, "original", None, [], inherit, {m: H for m in MODES if inherit[m]},
                              golden="must_fail" if src["unanimous"] and src["overall"] == "fail" else ""))
            continue
        spec, piv = src["spec"], src["pivot"]
        gold = "must_pass" if src["unanimous"] and src["overall"] == "pass" else ("must_fail" if src["unanimous"] and src["overall"] == "fail" else "")
        items.append(item(src, "original", spec, piv, inherit, {m: H for m in MODES if inherit[m]}, golden=gold))
        # invariance: same poster mirrored / A nudged -> every label inherited
        for name, fn in (("mirror", p_mirror), ("nudge", p_nudge)):
            s2, p2 = fn(spec, piv)
            items.append(item(src, name, s2, p2, inherit, {m: "inherited" for m in MODES if inherit[m]}))
        # must-fail controls
        s2, p2 = p_blank(spec, piv)
        items.append(item(src, "blank", s2, p2, {"produced_output": "fail", "a_legible": "fail", "on_brief": "fail"},
                          {m: "synthetic" for m in ("produced_output", "a_legible", "on_brief")}, golden="must_fail"))
        s2, p2 = p_remove(spec, piv)
        items.append(item(src, "a_removed", s2, p2, {"produced_output": "fail", "a_legible": "fail", "on_brief": "fail"},
                          {m: "synthetic" for m in ("produced_output", "a_legible", "on_brief")}, golden="must_fail",
                          note="A removed: the poster shows only the setting with B's empty slot"))
        items.append(item(src, "no_submit", None, [], {"produced_output": "fail"}, {"produced_output": "synthetic"},
                          golden="must_fail", facts={**src["facts"], "submitted": False, "n_tool_calls": src["facts"]["n_tool_calls"]},
                          note="same run with the submit call dropped (ran out of turns)"))
        # A-legibility negatives (A still present, so produced_output passes)
        for name, fn in (("a_shrink35", p_scale(0.35)), ("a_shrink20", p_scale(0.2)), ("a_blob", p_blob)):
            s2, p2 = fn(spec, piv)
            items.append(item(src, name, s2, p2, {"produced_output": "pass", "a_legible": "fail"},
                              {"produced_output": "synthetic", "a_legible": "synthetic"}))
        s2, p2 = p_value_merge(spec, piv, behind_value(src))
        items.append(item(src, "a_dark_on_dark", s2, p2, {"produced_output": "pass", "a_legible": "fail", "focus_on_a": "fail"},
                          {"produced_output": "synthetic", "a_legible": "synthetic", "focus_on_a": "synthetic"},
                          note="A's silhouette painted in the value behind it"))
        # composition negative
        s2, p2 = p_decoy(spec, piv)
        items.append(item(src, "decoy", s2, p2, {"produced_output": "pass", "a_legible": inherit["a_legible"], "focus_on_a": "fail"},
                          {"produced_output": "synthetic", "focus_on_a": "synthetic", **({"a_legible": "inherited"} if inherit["a_legible"] else {})}))
        # brief swaps: on_brief must fail; legibility of A does not depend on the brief, so it is not re-labeled here
        dom = src["domain"]
        far = [b for b in briefs if b.get("domain") != dom and b["id"] != src["brief_id"]]
        near = [b for b in briefs if b.get("domain") == dom and b["id"] != src["brief_id"]]
        for b in rng.sample(far, min(N_FAR_SWAPS, len(far))):
            items.append(item(src, f"brief_swap_{b['id']}", spec, piv, {"produced_output": "pass", "on_brief": "fail"},
                              {"produced_output": "inherited", "on_brief": "synthetic"}, brief=b,
                              golden="must_fail" if len(items) % 4 == 0 else ""))
        for b in rng.sample(near, min(N_NEAR_SWAPS, len(near))):
            items.append(item(src, f"brief_swap_near_{b['id']}", spec, piv, {"produced_output": "pass", "on_brief": "fail"},
                              {"produced_output": "inherited", "on_brief": "synthetic_unverified"}, brief=b, needs_review=True,
                              note="same-domain brief: probably off-brief, confirm in the review app"))
    return items


def to_review_trace(it: dict) -> dict:
    """Same item as a review-app trace (eval doubleread-agent, no steps) so lz can confirm labels with hotkeys."""
    return {"schema": "agent-trace/1", "id": it["id"], "eval": "doubleread-agent", "model": "evalset", "condition": it["variant"],
            "experiment": "doubleread-evalset-v1", "summary": f"[{it['variant']}] {it['brief']}",
            "input": {"brief_id": it["brief_id"], "brief": it["brief"], "reference": it["reference"]},
            "output": {"spec": it["spec"], "pivot": it["pivot"], "context": it["context"], **{k: v for k, v in it["claim"].items() if v}},
            "grader": {"pass": it["expected"]["overall"] == "pass" if it["expected"]["overall"] else None,
                       "detail": "expected (by construction or human consensus): " + json.dumps({k: v for k, v in it["expected"].items() if v})},
            "meta": {"split": it["split"], "label_source": it["label_source"], "needs_review": it["needs_review"],
                     "golden": it["golden"], "source_trace": it["source_trace"]},
            "steps": []}


def main():
    items = build()
    out = HERE / "evalset" / "doubleread_evalset_v1.jsonl"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    with (HERE / "evalset" / "review_traces_v1.jsonl").open("w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(to_review_trace(it), ensure_ascii=False) + "\n")
    golden = [{"id": it["id"], "expected": it["golden"].replace("must_", ""), "variant": it["variant"]} for it in items if it["golden"]]
    (HERE / "evalset" / "golden_v1.jsonl").write_text("".join(json.dumps(g) + "\n" for g in golden), encoding="utf-8")
    print(summary(items))


def summary(items: list[dict]) -> str:
    from collections import Counter
    L = [f"{len(items)} items, {sum(1 for i in items if i['golden'])} golden "
         f"({sum(1 for i in items if i['golden'] == 'must_pass')} must-pass, {sum(1 for i in items if i['golden'] == 'must_fail')} must-fail), "
         f"{sum(1 for i in items if i['needs_review'])} need review", "",
         "| mode | labeled (usable) | pass | fail | human | synthetic | inherited |", "|---|---|---|---|---|---|---|"]
    for m in MODES:
        us = [i for i in items if i["expected"].get(m) and not i["needs_review"]]
        src = Counter(i["label_source"].get(m) for i in us)
        L.append(f"| {m} | {len(us)} | {sum(i['expected'][m] == 'pass' for i in us)} | {sum(i['expected'][m] == 'fail' for i in us)} | "
                 f"{src['human']} | {src['synthetic']} | {src['inherited']} |")
    L += ["", "split sizes: " + str(dict(Counter(i["split"] for i in items)))]
    return "\n".join(L)


if __name__ == "__main__":
    main()
