"""Refresh showcase/data/benchmark.json model rows from doubleread/results/score/index.json.
    python showcase/sync_scores.py
"""
import json, os
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
idx = json.load(open(os.path.join(R, "doubleread/results/score/index.json"), encoding="utf-8"))
p = os.path.join(R, "showcase/data/benchmark.json")
b = json.load(open(p, encoding="utf-8"))
keys = ("name", "models", "n", "score", "ci95", "gates_used", "first_failed_gate", "vs_human", "decoder_only_pass_rate", "when")
b["models"] = [{k: r.get(k) for k in keys} for r in idx]
have = {m for r in idx for m in r.get("models", [])}
b["pending_models"] = [x for x in b.get("pending_models", []) if not any(m in have or any(m.split("-")[1] in h.lower() for h in have) for m in x["models"])]
json.dump(b, open(p, "w", encoding="utf-8"), indent=1)
print(len(b["models"]), "model rows;", len(b["pending_models"]), "pending")
