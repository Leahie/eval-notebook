"""Inter-annotator agreement and consensus labels for the human-labeled DoubleRead traces.

Reads annotations/*.csv (review-app CSV exports, one file per annotator) and human_modes.json (per-failure-mode
votes coded from the notes). Writes results/agreement.json and prints a short report.

    python evals/agreement.py
"""
from __future__ import annotations
import csv
import itertools
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
LABELS = ("pass", "fail")


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Cohen's kappa over pass/fail pairs (None when undefined)."""
    n = len(pairs)
    if not n:
        return None
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[k] * cb[k] for k in LABELS) / n / n
    return None if pe == 1 else round((po - pe) / (1 - pe), 3)


def fleiss(rows: list[list[str]]) -> float | None:
    """Fleiss' kappa for items rated by a varying number (>=2) of raters (pass/fail)."""
    rows = [r for r in rows if len(r) >= 2]
    if not rows:
        return None
    P, tot = [], Counter()
    for r in rows:
        n, c = len(r), Counter(r)
        tot.update(c)
        P.append((sum(v * v for v in c.values()) - n) / (n * (n - 1)))
    pbar = sum(P) / len(P)
    N = sum(tot.values())
    pe = sum((tot[k] / N) ** 2 for k in LABELS)
    return None if pe == 1 else round((pbar - pe) / (1 - pe), 3)


def trace_key(trace_id: str, experiment: str) -> str:
    """D01 was run twice (qwen10 batch and a separate test run) with the same trace id, so key D01 by experiment."""
    if trace_id.startswith("D01"):
        return trace_id + ("@qwentest" if experiment.endswith("test") else "@qwen10")
    return trace_id


def load_overall() -> dict[str, dict[str, str]]:
    """trace key -> {annotator: pass|fail|defer} from the CSV exports."""
    out: dict[str, dict[str, str]] = {}
    for f in sorted((HERE / "annotations").glob("*.csv")):
        who = f.stem.split("_")[-1]
        for r in csv.DictReader(f.open(encoding="utf-8")):
            if r["human_label"]:
                out.setdefault(trace_key(r["trace_id"], r["experiment"]), {})[who] = r["human_label"]
    return out


def majority(votes: dict[str, str]) -> str:
    c = Counter(v for v in votes.values() if v in LABELS)
    if not c:
        return "unlabeled"
    if c["pass"] == c["fail"]:
        return "disputed"
    return c.most_common(1)[0][0]


def main() -> dict:
    overall = load_overall()
    modes = json.loads((HERE / "human_modes.json").read_text(encoding="utf-8"))
    annotators = sorted({a for v in overall.values() for a in v})
    pair_rows = []
    for a, b in itertools.combinations(annotators, 2):
        pairs = [(v[a], v[b]) for v in overall.values() if v.get(a) in LABELS and v.get(b) in LABELS]
        if pairs:
            pair_rows.append({"a": a, "b": b, "n": len(pairs), "agree": round(sum(x == y for x, y in pairs) / len(pairs), 3),
                              "kappa": kappa(pairs)})
    consensus = {}
    for k, v in sorted(overall.items()):
        votes = [x for x in v.values() if x in LABELS]
        consensus[k] = {"votes": v, "label": majority(v), "unanimous": len(set(votes)) == 1 and len(votes) >= 2}
    per_mode = {}
    for k, m in modes["traces"].items():
        per_mode[k] = {mode: {"votes": votes, "label": majority(votes)} for mode, votes in m.items() if not mode.startswith("_")}
    mode_agree = {}
    for mode in modes["modes"]:
        rows = [list(v[mode]["votes"].values()) for v in per_mode.values() if mode in v]
        multi = [r for r in rows if len(r) >= 2]
        mode_agree[mode] = {"traces_with_votes": len(rows), "multi_rated": len(multi),
                            "unanimous": sum(len(set(r)) == 1 for r in multi), "fleiss_kappa": fleiss(rows)}
    res = {"annotators": annotators,
           "overall": {"pairwise": pair_rows, "fleiss_kappa": fleiss([[x for x in v.values() if x in LABELS] for v in overall.values()]),
                       "disagreements": {k: c["votes"] for k, c in consensus.items() if len({x for x in c["votes"].values() if x in LABELS}) > 1}},
           "consensus": consensus, "per_mode": per_mode, "per_mode_agreement": mode_agree}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "agreement.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def report(res: dict) -> str:
    L = ["## Inter-annotator agreement (overall pass/fail)", "", "| pair | n | % agree | Cohen kappa |", "|---|---|---|---|"]
    for r in res["overall"]["pairwise"]:
        L.append(f"| {r['a']} vs {r['b']} | {r['n']} | {r['agree']:.0%} | {r['kappa']} |")
    L += ["", f"Fleiss kappa (all raters): {res['overall']['fleiss_kappa']}", "",
          "Disagreements: " + "; ".join(f"{k} {v}" for k, v in res["overall"]["disagreements"].items()), "",
          "| trace | consensus | votes |", "|---|---|---|"]
    for k, c in res["consensus"].items():
        L.append(f"| {k} | {c['label']}{' (unanimous)' if c['unanimous'] else ''} | {c['votes']} |")
    L += ["", "## Per failure mode (coded from notes)", "", "| mode | traces with votes | multi-rated | unanimous | Fleiss kappa |", "|---|---|---|---|---|"]
    for m, a in res["per_mode_agreement"].items():
        L.append(f"| {m} | {a['traces_with_votes']} | {a['multi_rated']} | {a['unanimous']} | {a['fleiss_kappa']} |")
    return "\n".join(L)


if __name__ == "__main__":
    print(report(main()))
