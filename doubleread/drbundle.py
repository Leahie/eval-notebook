"""Bundle agent traces into one zip with a manifest, then split it deterministically.

  python drbundle.py bundle runs/replacement-1 runs/replacement-2 -o bundles/replacement.zip
  python drbundle.py split bundles/replacement.zip --seed 7 --ratios 0.2,0.4,0.4 [--review-app ..\\eval-notebook]

Split = the judge-validation split from the Evals FAQ: train (few-shot examples for an LLM judge), dev (tune the
judge against your labels), test (held out; report judge agreement once). Grouped by brief_id, so one brief never
lands in two splits. Same seed + same traces = same split. Failure test cases (experiment agent-failure-cases)
are kept out of the splits by default; they test the checks, not the composer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

SPLITS = ("train", "dev", "test")


def read_traces(src: Path) -> list[dict]:
    files = [src] if src.is_file() else sorted(src.glob("agent_traces.jsonl")) or sorted(src.glob("traces.jsonl"))
    out = []
    for f in files:
        out += [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
    return out


def bundle(sources: list[str], out: str) -> Path:
    traces, seen = [], set()
    for s in sources:
        for t in read_traces(Path(s)):
            if t["id"] in seen:  # same run listed twice
                continue
            seen.add(t["id"]); traces.append(t)
    body = "".join(json.dumps(t, sort_keys=True) + "\n" for t in traces)
    manifest = {
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sources": sources, "n_traces": len(traces), "sha256": hashlib.sha256(body.encode()).hexdigest(),
        "schema": sorted({t.get("schema", "trace/legacy") for t in traces}),
        "by_experiment": Counter(t.get("experiment") for t in traces),
        "by_condition": Counter(t.get("condition") for t in traces),
        "by_brief": Counter(t.get("input", {}).get("brief_id") for t in traces),
        "end_to_end": Counter(str(t.get("grader", {}).get("pass")) for t in traces),
    }
    p = Path(out); p.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("traces.jsonl", body)
        z.writestr("manifest.json", json.dumps(manifest, indent=1))
    print(f"bundled {len(traces)} traces -> {p}")
    return p


def assign(traces: list[dict], seed: int, ratios: tuple[float, float, float], exclude: set[str]) -> dict[str, list[dict]]:
    pool = [t for t in traces if t.get("experiment") not in exclude]
    groups: dict[str, list[dict]] = {}
    for t in pool:
        groups.setdefault(t.get("input", {}).get("brief_id") or t["id"], []).append(t)
    keys = sorted(groups)
    random.Random(seed).shuffle(keys)
    total, filled = len(pool), {s: 0 for s in SPLITS}
    out = {s: [] for s in SPLITS}
    for k in keys:  # greedy: put each brief where its split is furthest below target
        s = max(SPLITS, key=lambda x: ratios[SPLITS.index(x)] * total - filled[x])
        out[s] += groups[k]; filled[s] += len(groups[k])
    return out


def split(bundle_zip: str, seed: int, ratios: tuple[float, float, float], review_app: str | None,
          exclude: set[str]) -> dict[str, list[dict]]:
    z = Path(bundle_zip)
    with zipfile.ZipFile(z) as f:
        traces = [json.loads(l) for l in f.read("traces.jsonl").decode().splitlines() if l.strip()]
        manifest = json.loads(f.read("manifest.json"))
    parts = assign(traces, seed, ratios, exclude)
    briefs = {s: sorted({t.get("input", {}).get("brief_id") for t in parts[s]}) for s in SPLITS}
    assert not (set(briefs["train"]) & set(briefs["test"]) or set(briefs["dev"]) & set(briefs["test"]) or set(briefs["train"]) & set(briefs["dev"]))
    manifest["split"] = {"seed": seed, "ratios": ratios, "excluded_experiments": sorted(exclude),
                         "counts": {s: len(parts[s]) for s in SPLITS}, "briefs": briefs}
    out = z.with_name(z.stem + f"_split_s{seed}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as f:
        for s in SPLITS:
            f.writestr(f"{s}/traces.jsonl", "".join(json.dumps(t, sort_keys=True) + "\n" for t in parts[s]))
        f.writestr("manifest.json", json.dumps(manifest, indent=1))
    print(f"split {sum(map(len, parts.values()))} traces (seed {seed}): " + ", ".join(f"{s} {len(parts[s])}" for s in SPLITS) + f" -> {out}")
    if review_app:  # each split becomes its own eval in the review tool
        base = Path(review_app); base = base / "app" if (base / "app").exists() else base
        for s in SPLITS:
            d = base / "data" / f"doubleread-agent-{z.stem}-{s}"; d.mkdir(parents=True, exist_ok=True)
            (d / "traces.jsonl").write_text("".join(json.dumps(t) + "\n" for t in parts[s]), encoding="utf-8")
        print(f"review tool: data/doubleread-agent-{z.stem}-{{train,dev,test}}")
    return parts


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bundle"); b.add_argument("sources", nargs="+"); b.add_argument("-o", "--out", required=True)
    s = sub.add_parser("split"); s.add_argument("bundle"); s.add_argument("--seed", type=int, default=7)
    s.add_argument("--ratios", default="0.2,0.4,0.4"); s.add_argument("--review-app")
    s.add_argument("--exclude", default="agent-failure-cases")
    a = ap.parse_args()
    if a.cmd == "bundle":
        bundle(a.sources, a.out)
    else:
        r = tuple(float(x) for x in a.ratios.split(","))
        split(a.bundle, a.seed, r, a.review_app, set(filter(None, a.exclude.split(","))))
