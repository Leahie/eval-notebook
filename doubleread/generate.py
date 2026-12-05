"""Batch runner: compose N samples per brief with one prompt version (v2 one-shot, v2_plan, or v3_loop), render, decode, write traces.

  python generate.py --dry                      # count calls and estimate cost, spends nothing
  python generate.py --version v3_loop --briefs B04 --samples 1 --dry   # the recursive look-and-revise pipeline
  python generate.py --version v4_staged --briefs B04 --samples 1 --dry # coarse-to-fine agent: thumbnails -> masses -> develop
  python generate.py --max-usd 12               # run; stops cleanly at the budget, cached calls are free on re-run
  python generate.py --review-app ../eval-notebook   # also copy traces into the review tool's data/ folder

Order of traces in the file = review order: round 1 is one sample of every brief (shuffled, so the first 30
span all domains and difficulty levels), then round 2, then round 3.
"""
import argparse
import json
import os
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import drlib as dr

ap = argparse.ArgumentParser()
ap.add_argument("--version", default="v2", choices=sorted(dr.PROMPTS) + sorted(dr.STAGED_VERSIONS) + ["v4k_kit"])
ap.add_argument("--rounds", type=int, default=3, help="v3_loop only: max look-and-revise rounds")
ap.add_argument("--samples", type=int, default=3, help="compositions per brief")
ap.add_argument("--briefs", default="all", help="'all' or comma-separated ids, e.g. B01,B04")
ap.add_argument("--composer", default="sonnet", help="sonnet | opus | haiku | qwen | kimi | glm (Modal) | org/name (Modal) | gateway:<provider>/<model> (Vercel AI Gateway) | claude-* id")
ap.add_argument("--brief-set", default="dataset", choices=["dataset", "b"], help="dataset = D-series from real replacement ads (default); b = hand-written B-series")
ap.add_argument("--limit", type=int, default=None, help="use only the first N tasks")
ap.add_argument("--tasks", default=None, help="JSON file with {\"ids\": [...]} (overrides --briefs)")
ap.add_argument("--effort", default="medium", choices=["low", "medium", "high"], help="composer effort")
ap.add_argument("--decode", default="per_subject", choices=["per_subject", "mcq2", "replacement", "none"], help="v4k_kit scenes declare a replacement and always use the replacement decode")
ap.add_argument("--stamp", action="store_true", help="also decode the 48 px stamp (+2 cheap calls per item)")
ap.add_argument("--run", default=None)
ap.add_argument("--review-app", default=None)
ap.add_argument("--max-usd", type=float, default=15.0)
ap.add_argument("--workers", type=int, default=6)
ap.add_argument("--dry", action="store_true")
a = ap.parse_args()

BRIEF_SETS = {"dataset": "briefs_dataset.json", "b": "briefs.json"}  # dataset = Pitt Ads Object Replacement (D-series)
F = json.loads((dr.ROOT / "fixtures" / BRIEF_SETS[a.brief_set]).read_text(encoding="utf-8"))
want = json.loads(Path(a.tasks).read_text(encoding="utf-8"))["ids"] if a.tasks else (None if a.briefs == "all" else a.briefs.split(","))
briefs = [b for b in F["briefs"] if want is None or b["id"] in want]
if want is not None:
    want = want[:a.limit] if a.limit else want
    briefs = [b for b in briefs if b["id"] in want]
elif a.limit:
    briefs = briefs[:a.limit]
dr.COMPOSER = dr.MODEL_ALIASES.get(a.composer, a.composer)
order = briefs[:]
random.Random(7).shuffle(order)
jobs = [(b, k) for k in range(a.samples) for b in order]

# Rough per-call token guesses; replaced by measured numbers after the run.
OUT_GUESS = {"low": 2500, "medium": 4500, "high": 8000}[a.effort]
per = dr.usd(dr.COMPOSER, {"in": 1100, "out": OUT_GUESS})
if a.version == "v3_loop":  # ideate + compose + rounds x (first look with image + revise with image and scene)
    per += dr.usd(dr.COMPOSER, {"in": 600, "out": 3000}) + a.rounds * (
        dr.usd(dr.COMPOSER, {"in": 1500, "out": 300}) + dr.usd(dr.COMPOSER, {"in": 4500, "out": OUT_GUESS + 800}))
if dr.is_modal(dr.COMPOSER):  # no Claude prompt caching; a thinking model writes more tokens
    per = dr.usd(dr.COMPOSER, {"in": 450000 if a.version == "v4k_kit" else 150000, "out": 60000 if a.version == "v4k_kit" else 40000})  # Qwen D01: $0.73 for 40 turns
elif a.version == "v4k_kit":  # shape-kit agent: ~20-30 short tool turns, mostly cached context, a few images
    per = dr.usd(dr.COMPOSER, {"in": 150000, "out": 40000})
if a.version in dr.STAGED_VERSIONS and not dr.is_modal(dr.COMPOSER):  # ~6-10 agent turns re-sending a growing, mostly cached conversation with images
    per = dr.usd(dr.COMPOSER, {"in": 60000, "out": 6 * (OUT_GUESS + 1000)})
compose_usd = len(jobs) * per
dec_calls = 0 if a.decode == "none" else len(jobs) * ((2 if a.decode == "per_subject" else 1) * (3 if a.stamp else 2)) + len(jobs)
decode_usd = dec_calls * dr.usd(dr.DECODER, {"in": 600, "out": 800})
print(f"{len(jobs)} compositions ({len(briefs)} briefs x {a.samples}), prompt {a.version}, composer {dr.COMPOSER} effort {a.effort}")
print(f"decoder {dr.DECODER}: ~{dec_calls} calls incl. distractors")
print(f"estimate: compose ${compose_usd:.2f} + decode ${decode_usd:.2f} = ${compose_usd + decode_usd:.2f}  (cap --max-usd {a.max_usd})")
if a.dry:
    raise SystemExit(0)
_env = dr.ROOT / ".env"  # KEY=value lines; values are never printed
if _env.exists():
    for _l in _env.read_text(encoding="utf-8-sig").splitlines():
        if "=" in _l and not _l.lstrip().startswith("#"):
            _k, _v = _l.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))
if not os.environ.get("ANTHROPIC_API_KEY"):
    raise SystemExit("ANTHROPIC_API_KEY is not set (put it in .env or the shell). Nothing was spent.")
if dr.is_gateway(dr.COMPOSER) and not os.environ.get("AI_GATEWAY_API_KEY"):
    raise SystemExit("gateway: models need AI_GATEWAY_API_KEY in .env. Nothing was spent.")
if dr.is_modal(dr.COMPOSER) and not dr.is_gateway(dr.COMPOSER) and not all(os.environ.get(k) for k in ("MODAL_ENDPOINT_URL", "MODAL_PROXY_TOKEN_ID", "MODAL_PROXY_TOKEN_SECRET")):
    raise SystemExit("Qwen on Modal needs MODAL_ENDPOINT_URL, MODAL_PROXY_TOKEN_ID and MODAL_PROXY_TOKEN_SECRET in .env. Nothing was spent.")

dr.SPEND["max_usd"] = a.max_usd
def one(job):
    b, k = job
    try:
        # the composer only ever receives b["brief"]; reference/provenance ride along in meta for grading and annotation
        m = {"domain": b.get("domain"), "difficulty": b.get("difficulty"), "reference": b.get("reference"), "provenance": b.get("provenance")}
        if a.version == "v4k_kit":
            import drkitstaged
            return drkitstaged.compose_kit(b["id"], b["brief"], k, effort=a.effort, meta=m)
        if a.version in dr.STAGED_VERSIONS:
            return dr.compose_staged(b["id"], b["brief"], k, effort=a.effort, meta=m, version=a.version)
        if a.version == "v3_loop":
            return dr.compose_loop(b["id"], b["brief"], a.rounds, k, effort=a.effort, meta=m)
        return dr.compose(b["id"], b["brief"], a.version, k, effort=a.effort, meta=m)
    except dr.BudgetExceeded as e:
        return dr.Item(f"{b['id']}-{a.version}-{k}", b["brief"], a.version, None, parse_error=str(e), composer=dr.COMPOSER)

with ThreadPoolExecutor(a.workers) as ex:
    items = list(ex.map(one, jobs))
print(f"composed: {sum(it.spec is not None for it in items)}/{len(items)} parsed · spent so far ${dr.SPEND['usd']:.2f}")
try:
    dr.evaluate(items, decode_mode=a.decode, do_decode=a.decode != "none", stamp_decode=a.stamp)
except dr.BudgetExceeded as e:
    print("decode stopped:", e)

run = a.run or f"{a.version}-pass1"
out = dr.write_run(items, run, Path(a.review_app) if a.review_app else None)
if a.version in dr.STAGED_VERSIONS or a.version == "v4k_kit":  # one agentic trace per run: every message, tool call, state, check, decode, grade
    import drtrace
    agent = []
    for it in items:
        f = dr.CACHE / it.meta.get("run_cache", "-")
        if f.exists():
            bid = it.meta.get("brief_id", it.id.split("-")[0])
            rec = json.loads(f.read_text(encoding="utf-8"))
            if a.version == "v4k_kit":
                agent.append(drtrace.from_kit_record(rec, it.id, bid, it.brief, model=dr.COMPOSER, experiment=run, decode=it.decode, ablate_decode=it.ablate_decode,
                                                     meta={**{k: it.meta.get(k) for k in ("domain", "difficulty", "sample")}, "distractors": it.distract}))
                continue
            agent.append(drtrace.from_staged_record(rec, it.id, bid, it.brief, model=dr.COMPOSER,
                                                    experiment=run, system_version=a.version, decode=it.decode,
                                                    ablate_decode=it.ablate_decode, meta={**{k: it.meta.get(k) for k in ("domain", "difficulty", "sample")}, "distractors": it.distract}))
    for t in agent:  # hidden ground truth for graders/annotators; added after the run, never shown to the composer
        src = next((it for it in items if it.id == t["id"]), None)
        if src is not None:
            t["input"]["reference"] = src.meta.get("reference")
            t["input"]["provenance"] = src.meta.get("provenance")
            t["input"]["reference_hidden_from_composer"] = True
    (out / "agent_traces.jsonl").write_text("".join(json.dumps(t) + "\n" for t in agent), encoding="utf-8")
    if a.review_app:
        base = Path(a.review_app); base = base / "app" if (base / "app").exists() else base
        rd = base / "data" / f"doubleread-agent-{run}"; rd.mkdir(parents=True, exist_ok=True)
        (rd / "traces.jsonl").write_text((out / "agent_traces.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    print(f"wrote {len(agent)} agent traces -> {out / 'agent_traces.jsonl'}")
rows = dr.summary_rows(items)
n = len(rows)
cnt = lambda key: sum(1 for r in rows if r[key] is True)
print(f"wrote {out / 'traces.jsonl'}")
print(f"parsed {sum(r['parsed'] for r in rows)}/{n} · flagged by checks {sum(1 for r in rows if r['flags'])}/{n} · "
      f"clarity {cnt('clarity')}/{n} · fusion {cnt('fusion')}/{n} · replacement {cnt('replacement')}/{n}")
print(f"spent ${dr.SPEND['usd']:.2f} in {dr.SPEND['calls']} new calls")
for it in items:  # the ideas, so you can read them without opening anything
    for r in it.meta.get("rounds", []):
        if r.get("stage") == "thumbnails":
            print(f"\n{it.id} thumbnails:")
            for t in r["spec_before"]:
                print(f"  {t.get('id')} [{t.get('canvas', {}).get('w')}x{t.get('canvas', {}).get('h')}] {t.get('idea', '')}")
    if it.spec:
        g = dr.grade(it)
        print(f"{it.id} FINAL (from {it.spec.get('from_thumbnail')}): {(it.spec.get('shown', '') + ' in the slot of ' + it.spec.get('absent', '') + ' (' + str(it.spec.get('slot')) + ')') if it.spec.get('replacement') else ' + '.join(it.spec.get('concepts', []))} | {it.spec.get('intention')} | grader {g['pass']} {g['score']}")
