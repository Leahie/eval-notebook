"""Run every evaluator on the frozen eval set and validate it against the expected labels; or score new model runs.

Validate evaluators (code evaluators are $0; judges need ANTHROPIC_API_KEY and a cap):
    python evals/run_evalset.py                         # code evaluators only
    python evals/run_evalset.py --judge --max-usd 3     # + LLM judges (cached, so reruns are free)
  -> doubleread/results/evaluator_validation.json and .md (TPR/TNR per evaluator per split, golden regression check)
     Exit code 1 if any golden must-pass/must-fail item flips.

Benchmark a model run (any agent_traces.jsonl from generate.py / run.ps1):
    python evals/run_evalset.py --score runs/<run>/agent_traces.jsonl --name sonnet-d30 [--judge --max-usd 3]
  -> doubleread/results/benchmark/<name>.json (per-trace verdicts + pass rates per failure mode)

TPR = share of true PASSes the evaluator passes; TNR = share of true FAILs it fails (the FAQ's pair).
"""
from __future__ import annotations
import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
import code_evals  # noqa: E402

JUDGE_TARGET = {"a_legible": "a_legible", "on_brief": "on_brief", "kept_best_idea": "kept_best_idea"}


def load_items(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.open(encoding="utf-8") if l.strip()]


def evaluate(items: list[dict], use_judge: bool, which_judges=None) -> list[dict]:
    judges = None
    if use_judge:
        import judges as judges  # noqa: F811
    out = []
    for i, it in enumerate(items):
        v = {"id": it["id"], "code": code_evals.run_all(it)}
        if judges:
            try:
                v["judge"] = judges.run_all(it, which_judges)
            except Exception as e:  # BudgetExceeded: keep what we have
                print(f"stopped judges at item {i}: {e}")
                judges = None
        out.append(v)
        if (i + 1) % 25 == 0:
            print(f"  {i + 1}/{len(items)}")
    return out


def rates(pairs: list[tuple[str, bool]]) -> dict:
    """pairs of (expected pass|fail, predicted pass bool)."""
    P = [p for e, p in pairs if e == "pass"]
    F = [p for e, p in pairs if e == "fail"]
    tpr = sum(P) / len(P) if P else None
    tnr = sum(not p for p in F) / len(F) if F else None
    acc = (sum(P) + sum(not p for p in F)) / len(pairs) if pairs else None
    return {"n": len(pairs), "n_pass": len(P), "n_fail": len(F),
            "tpr": None if tpr is None else round(tpr, 3), "tnr": None if tnr is None else round(tnr, 3),
            "acc": None if acc is None else round(acc, 3)}


def validate(items: list[dict], verdicts: list[dict]) -> dict:
    by = {v["id"]: v for v in verdicts}
    rows = []
    evals = [("code", n, code_evals.TARGET[n]) for n in code_evals.EVALUATORS]
    if any("judge" in v for v in verdicts):
        evals += [("judge", n, JUDGE_TARGET[n]) for n in JUDGE_TARGET]
    for kind, name, target in evals:
        for split in ("train", "dev", "test", "all"):
            for src in ("human", "all"):
                pairs = []
                for it in items:
                    if it["needs_review"] or (split != "all" and it["split"] != split):
                        continue
                    e = it["expected"].get(target)
                    if e not in ("pass", "fail"):
                        continue
                    if src == "human" and it["label_source"].get(target) != "human":
                        continue
                    p = (by[it["id"]].get(kind) or {}).get(name, {}).get("pass")
                    if p is None:
                        continue
                    pairs.append((e, bool(p)))
                if pairs:
                    rows.append({"evaluator": f"{kind}:{name}", "target": target, "split": split, "labels": src, **rates(pairs)})
    # overall verdict = all code evaluators (and judges if run) pass
    golden = []
    for it in items:
        if not it["golden"]:
            continue
        v = by[it["id"]]
        ps = [x["pass"] for x in v["code"].values() if x["pass"] is not None]
        ps += [x["pass"] for x in (v.get("judge") or {}).values() if x.get("pass") is not None]
        got = "pass" if all(ps) else "fail"
        golden.append({"id": it["id"], "expected": it["golden"].replace("must_", ""), "got": got,
                       "ok": got == it["golden"].replace("must_", "")})
    return {"rows": rows, "golden": golden, "golden_flips": [g for g in golden if not g["ok"]]}


def md(res: dict, meta: dict) -> str:
    L = [f"# DoubleRead evaluator validation ({meta['when']})", "",
         f"Eval set: `{meta['evalset']}` ({meta['n']} items). Judges run: {meta['judges']}. Spend: ${meta['usd']:.2f}.", "",
         "TPR = share of true passes passed; TNR = share of true fails caught. `human` = only items whose label came from "
         "the annotators (tiny n); `all` = human + synthetic-by-construction + inherited. Thresholds and judge examples were "
         "set on train; read dev/test.", "",
         "| evaluator | target mode | split | labels | n | pass/fail | TPR | TNR |", "|---|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        if r["split"] in ("dev", "test", "all"):
            L.append(f"| {r['evaluator']} | {r['target']} | {r['split']} | {r['labels']} | {r['n']} | {r['n_pass']}/{r['n_fail']} | "
                     f"{'' if r['tpr'] is None else f'{r[chr(116)+chr(112)+chr(114)]:.0%}'} | {'' if r['tnr'] is None else f'{r[chr(116)+chr(110)+chr(114)]:.0%}'} |")
    g = res["golden"]
    L += ["", f"Golden regression: {sum(x['ok'] for x in g)}/{len(g)} golden items get the expected verdict."]
    for x in res["golden_flips"]:
        L.append(f"- FLIP {x['id']}: expected {x['expected']}, got {x['got']}")
    return "\n".join(L)


def trace_to_item(t: dict) -> dict:
    o, m = t.get("output") or {}, t.get("meta") or {}
    usage = m.get("usage") or {}
    return {"id": f"{t.get('experiment')}:{t['id']}", "variant": "original", "brief_id": t["input"].get("brief_id"),
            "brief": t["input"].get("brief"), "reference": t["input"].get("reference"),
            "claim": {k: o.get(k) for k in ("shown", "absent", "slot", "intention", "why")},
            "spec": o.get("spec"), "pivot": o.get("pivot") or [], "context": o.get("context") or [],
            "trace_facts": {"submitted": o.get("spec") is not None, "n_tool_calls": m.get("n_tool_calls"),
                            "first_turn_hit_token_cap": m.get("n_tool_calls") == 0 and usage.get("out", 0) >= 32000},
            "thumbnail_notes": "\n".join(s.get("text", "") for s in t.get("steps", []) if s.get("kind") == "message" and s.get("role") == "assistant")[:4000],
            "model": t.get("model"), "grader_pass": (t.get("grader") or {}).get("pass"), "expected": {}}


def score(path: Path, name: str, use_judge: bool) -> dict:
    items = [trace_to_item(json.loads(l)) for l in path.open(encoding="utf-8") if l.strip()]
    verdicts = evaluate(items, use_judge)
    per = []
    for it, v in zip(items, verdicts):
        flat = {f"code:{k}": x["pass"] for k, x in v["code"].items()}
        flat.update({f"judge:{k}": x.get("pass") for k, x in (v.get("judge") or {}).items()})
        known = [x for x in flat.values() if x is not None]
        per.append({"id": it["id"], "brief_id": it["brief_id"], "model": it["model"], "decoder_grader_pass": it["grader_pass"],
                    "verdicts": flat, "details": {**{f"code:{k}": x["detail"] for k, x in v["code"].items()},
                                                  **{f"judge:{k}": x.get("detail") for k, x in (v.get("judge") or {}).items()}},
                    "overall_pass": bool(known) and all(known)})
    keys = sorted({k for p in per for k in p["verdicts"]})
    summary = {k: {"pass_rate": round(sum(p["verdicts"][k] is True for p in per) / max(1, sum(p["verdicts"][k] is not None for p in per)), 3),
                   "n": sum(p["verdicts"][k] is not None for p in per)} for k in keys}
    res = {"name": name, "source": str(path), "n": len(per), "models": sorted({str(p["model"]) for p in per}),
           "overall_pass_rate": round(sum(p["overall_pass"] for p in per) / max(1, len(per)), 3),
           "decoder_grader_pass_rate": round(sum(bool(p["decoder_grader_pass"]) for p in per) / max(1, len(per)), 3),
           "per_mode": summary, "traces": per, "when": time.strftime("%Y-%m-%dT%H:%M:%S")}
    (RESULTS / "benchmark").mkdir(parents=True, exist_ok=True)
    (RESULTS / "benchmark" / f"{name}.json").write_text(json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8")
    index = [{k: json.loads(f.read_text(encoding="utf-8")).get(k) for k in ("name", "n", "models", "overall_pass_rate", "decoder_grader_pass_rate", "per_mode", "when")}
             for f in sorted((RESULTS / "benchmark").glob("*.json")) if f.name != "index.json"]
    (RESULTS / "benchmark" / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--evalset", default=str(HERE / "evalset" / "doubleread_evalset_v1.jsonl"))
    ap.add_argument("--judge", action="store_true", help="also run the LLM judges (needs ANTHROPIC_API_KEY)")
    ap.add_argument("--max-usd", type=float, default=3.0)
    ap.add_argument("--score", help="agent_traces.jsonl of a model run to benchmark instead of validating")
    ap.add_argument("--name", help="benchmark name (results/benchmark/<name>.json)")
    a = ap.parse_args()
    import drlib
    drlib.SPEND["max_usd"] = a.max_usd
    if a.judge:
        import judges
        print(f"judge cap ${a.max_usd:.2f}")
    if a.score:
        res = score(Path(a.score), a.name or Path(a.score).parent.name, a.judge)
        print(json.dumps({k: res[k] for k in ("name", "n", "overall_pass_rate", "decoder_grader_pass_rate", "per_mode")}, indent=1))
        print(f"spent ${drlib.SPEND['usd']:.2f}")
        return
    items = load_items(Path(a.evalset))
    if a.judge:
        est = judges.estimate_usd(items, list(judges.JUDGES))
        print(f"estimated judge cost ${est:.2f} for {len(items)} items (cap ${a.max_usd:.2f})")
    verdicts = evaluate(items, a.judge)
    res = validate(items, verdicts)
    meta = {"when": time.strftime("%Y-%m-%d %H:%M"), "evalset": Path(a.evalset).name, "n": len(items),
            "judges": a.judge, "usd": drlib.SPEND["usd"]}
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "evaluator_validation.json").write_text(json.dumps({"meta": meta, **res, "verdicts": verdicts}, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8")
    (RESULTS / "evaluator_validation.md").write_text(md(res, meta), encoding="utf-8")
    print(md(res, meta))
    sys.exit(1 if res["golden_flips"] else 0)


if __name__ == "__main__":
    main()
