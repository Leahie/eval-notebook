"""DoubleRead score: the one headline metric for the task.

DoubleRead score = pass@1 over briefs: the share of runs whose poster passes ALL three gates.
  gate 1 produced (code):     a poster was submitted, renders, A is drawn, and the replacement is declared (shown, absent, slot).
  gate 2 decode (blind VLM):  A is read, B is not drawn, B is inferred from the slot; with A removed, A is gone and the slot still implies B.
  gate 3 judge (LLM judge):   A is legible to a stranger and the poster makes the brief's point with the right stance.
Reported with a 95% bootstrap CI over briefs and the first-failing-gate breakdown. If the judge has not run, gate 3 is
reported as pending and the score is the gate 1+2 score, labelled as such.
The weak code checks (a_size, a_contrast, a_silhouette, focus_on_a) are diagnostics only and never decide the score.

    python evals/doubleread_score.py runs/<run>/agent_traces.jsonl --name <model>_<set> [--judge --max-usd 3]
  -> doubleread/results/score/<name>.json and results/score/index.json; validated against human majority where annotations exist.
"""
from __future__ import annotations
import argparse
import json
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "score"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
import agreement  # noqa: E402
import code_evals  # noqa: E402
from run_evalset import trace_to_item, rates  # noqa: E402

DECODE_KEYS = ("shown_read", "absent_not_drawn", "absent_inferred")
ABLATE_KEYS = ("shown_gone", "slot_kept")


def gates(t: dict, it: dict, judge: dict | None) -> dict:
    R = code_evals.render_item(it)
    po = code_evals.produced_output(it, R)
    c = it["claim"]
    declared = all(c.get(k) for k in ("shown", "absent", "slot"))
    g1 = bool(po["pass"]) and declared
    o = t.get("output") or {}
    d, a = (o.get("decode") or {}).get("answers") or {}, (o.get("ablate_decode") or {}).get("answers") or {}
    g2 = g1 and all(d.get(k) for k in DECODE_KEYS) and all(a.get(k) for k in ABLATE_KEYS)
    failed_decode = [k for k in DECODE_KEYS if not d.get(k)] + [f"ablated:{k}" for k in ABLATE_KEYS if not a.get(k)]
    g3 = None
    if judge is not None:
        vs = [judge.get(k, {}).get("pass") for k in ("a_legible", "on_brief")]
        g3 = None if None in vs else all(vs)
    diag = {k: fn(it, R)["pass"] for k, fn in code_evals.EVALUATORS.items() if k != "produced_output"} if R else {}
    first = ("produced" if not g1 else "decode" if not g2 else ("judge" if g3 is False else None))
    return {"produced": g1, "produced_detail": po["detail"] + ("" if declared else "; replacement not declared"),
            "decode": g2, "decode_failed": failed_decode if g1 else [],
            "judge": g3, "judge_detail": {k: (judge or {}).get(k, {}).get("detail") for k in ("a_legible", "on_brief")} if judge else None,
            "pass_12": g2, "pass": (g2 and g3) if g3 is not None else None, "first_failed_gate": first, "diagnostics": diag}


def bootstrap(xs: list[bool], n: int = 2000, seed: int = 7) -> list[float]:
    if not xs:
        return [0.0, 0.0]
    rng = random.Random(seed)
    m = sorted(sum(rng.choice(xs) for _ in xs) / len(xs) for _ in range(n))
    return [round(m[int(0.025 * n)], 3), round(m[int(0.975 * n) - 1], 3)]


def score(path: Path, name: str, use_judge: bool) -> dict:
    traces = [json.loads(l) for l in path.open(encoding="utf-8") if l.strip()]
    judges = None
    if use_judge:
        import judges
    human = agreement.main()["consensus"]
    rows = []
    for t in traces:
        it = trace_to_item(t)
        jv = None
        if judges:
            try:
                jv = judges.run_all(it, ["a_legible", "on_brief"])
            except Exception as e:
                print("judges stopped:", e); judges = None
        g = gates(t, it, jv)
        hk = agreement.trace_key(t["id"], t.get("experiment", ""))
        rows.append({"id": t["id"], "brief_id": t["input"].get("brief_id"), "model": t.get("model"),
                     "human": human.get(hk, {}).get("label") if t.get("experiment", "").startswith("v4k_kit-qwen") else None, **g})
    judged = all(r["judge"] is not None for r in rows if r["pass_12"])
    key = "pass" if judged else "pass_12"
    xs = [bool(r[key]) for r in rows]
    breakdown = {g: sum(r["first_failed_gate"] == g for r in rows) for g in ("produced", "decode", "judge")}
    hv = [(r["human"], bool(r[key])) for r in rows if r["human"] in ("pass", "fail")]
    res = {"name": name, "source": str(path), "models": sorted({str(r["model"]) for r in rows}), "n": len(rows),
           "metric": "DoubleRead score = pass@1 over briefs; pass = produced AND blind decode AND judge (A legible, on brief)",
           "gates_used": "produced+decode+judge" if judged else "produced+decode (judge pending)",
           "score": round(sum(xs) / len(xs), 3) if xs else None, "ci95": bootstrap(xs),
           "first_failed_gate": breakdown, "decoder_only_pass_rate": round(sum(bool((t.get("grader") or {}).get("pass")) for t in traces) / len(traces), 3),
           "vs_human": ({**rates(hv), "agree": round(sum((h == "pass") == p for h, p in hv) / len(hv), 3)} if hv else None),
           "runs": rows, "when": time.strftime("%Y-%m-%dT%H:%M:%S")}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8")
    idx = [{k: json.loads(f.read_text(encoding="utf-8")).get(k) for k in ("name", "models", "n", "score", "ci95", "gates_used", "first_failed_gate", "vs_human", "decoder_only_pass_rate", "when")}
           for f in sorted(OUT.glob("*.json")) if f.name != "index.json"]
    (OUT / "index.json").write_text(json.dumps(idx, indent=1), encoding="utf-8")
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("traces")
    ap.add_argument("--name", required=True)
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--max-usd", type=float, default=3.0)
    a = ap.parse_args()
    import drlib
    drlib.SPEND["max_usd"] = a.max_usd
    r = score(Path(a.traces), a.name, a.judge)
    print(json.dumps({k: r[k] for k in ("name", "n", "gates_used", "score", "ci95", "first_failed_gate", "decoder_only_pass_rate", "vs_human")}, indent=1))
    for x in r["runs"]:
        print(f"  {x['id']:16} human={x['human']} produced={x['produced']} decode={x['decode']} judge={x['judge']} -> {x['first_failed_gate'] or 'PASS'} {x['decode_failed']}")
    print(f"spent ${drlib.SPEND['usd']:.2f}")


if __name__ == "__main__":
    main()
