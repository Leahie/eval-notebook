"""Annotation review backend.

Started from Isaac Flath's fastapi_react_app template
(github.com/ai-evals-course/isaac-fasthtml-workshop, commit 3256f6a) and adapted:
traces come from data/<eval>/traces.jsonl, labels go to data/<eval>/labels.sqlite.

Run:  python backend.py          (http://localhost:8000)
"""
import csv
import io
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).parent
DATA = Path(os.environ.get("EVAL_DATA", ROOT / "data"))
DIST = ROOT / "frontend" / "dist"

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class Label(BaseModel):
    label: str = ""          # "pass" | "fail" | "defer" | "" (cleared)
    tags: list[str] = []
    notes: str = ""
    golden: str = ""         # "" | "must_pass" | "must_fail": goes into the regression set
    annotator: str = "me"


class Tags(BaseModel):
    tags: list[str]


def eval_dir(name: str) -> Path:
    d = DATA / name
    if not (d / "traces.jsonl").exists() or "/" in name or "\\" in name or name.startswith("."):
        raise HTTPException(status_code=404, detail=f"eval '{name}' not found")
    return d


_cache: dict[str, tuple[float, list[dict]]] = {}


def load_traces(name: str) -> list[dict]:
    path = eval_dir(name) / "traces.jsonl"
    mtime = path.stat().st_mtime
    if name not in _cache or _cache[name][0] != mtime:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        _cache[name] = (mtime, rows)
    return _cache[name][1]


def get_db(name: str):
    conn = sqlite3.connect(eval_dir(name) / "labels.sqlite")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE IF NOT EXISTS labels (
            trace_id TEXT, annotator TEXT, label TEXT, tags TEXT, notes TEXT, updated_at TEXT,
            PRIMARY KEY (trace_id, annotator))"""
    )
    cols = [r[1] for r in conn.execute("PRAGMA table_info(labels)")]
    if "golden" not in cols:
        conn.execute("ALTER TABLE labels ADD COLUMN golden TEXT DEFAULT ''")
    conn.execute("CREATE TABLE IF NOT EXISTS experiments (name TEXT PRIMARY KEY, learnings TEXT, updated_at TEXT)")
    return conn


def labels_by_id(name: str, annotator: str) -> dict[str, dict]:
    conn = get_db(name)
    rows = conn.execute("SELECT * FROM labels WHERE annotator = ?", (annotator,)).fetchall()
    conn.close()
    return {r["trace_id"]: {"label": r["label"] or "", "tags": json.loads(r["tags"] or "[]"),
                            "notes": r["notes"] or "", "golden": r["golden"] or "", "updated_at": r["updated_at"]} for r in rows}


def experiment_of(t: dict) -> str:
    return t.get("experiment") or (t.get("meta") or {}).get("experiment") or t.get("condition") or "default"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def grader_pass(t: dict):
    g = t.get("grader") or {}
    return g.get("pass")


@app.get("/api/evals")
def list_evals():
    if not DATA.exists():
        return []
    out = []
    for d in sorted(DATA.iterdir()):
        if (d / "traces.jsonl").exists():
            n = len(load_traces(d.name))
            done = sum(1 for v in labels_by_id(d.name, "me").values() if v["label"])
            out.append({"name": d.name, "count": n, "labeled": done})
    return out


@app.get("/api/traces/{name}")
def list_traces(name: str, annotator: str = "me"):
    """Trace index for navigation and progress (like the template's /api/inputs)."""
    labels = labels_by_id(name, annotator)
    out = []
    for i, t in enumerate(load_traces(name)):
        lab = labels.get(t["id"], {})
        out.append({
            "index": i, "id": t["id"], "model": t.get("model"), "condition": t.get("condition"),
            "meta": t.get("meta", {}), "summary": t.get("summary", ""),
            "grader_pass": grader_pass(t), "label": lab.get("label", ""), "tags": lab.get("tags", []),
            "has_notes": bool(lab.get("notes")), "golden": lab.get("golden", ""),
            "experiment": experiment_of(t),
        })
    return out


@app.get("/api/traces/{name}/{trace_id}")
def get_trace(name: str, trace_id: str, annotator: str = "me"):
    for t in load_traces(name):
        if t["id"] == trace_id:
            lab = labels_by_id(name, annotator).get(trace_id, {"label": "", "tags": [], "notes": "", "golden": ""})
            return {"trace": t, "annotation": lab}
    raise HTTPException(status_code=404, detail="trace not found")


@app.put("/api/labels/{name}/{trace_id}")
def save_label(name: str, trace_id: str, body: Label):
    """Upsert, called on every click/keypress (auto-save)."""
    if not any(t["id"] == trace_id for t in load_traces(name)):
        raise HTTPException(status_code=404, detail="trace not found")
    if body.label not in ("", "pass", "fail", "defer"):
        raise HTTPException(status_code=400, detail="label must be pass, fail, defer or empty")
    if body.golden not in ("", "must_pass", "must_fail"):
        raise HTTPException(status_code=400, detail="golden must be must_pass, must_fail or empty")
    conn = get_db(name)
    conn.execute(
        """INSERT INTO labels (trace_id, annotator, label, tags, notes, golden, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(trace_id, annotator) DO UPDATE SET label = excluded.label, tags = excluded.tags,
             notes = excluded.notes, golden = excluded.golden, updated_at = excluded.updated_at""",
        (trace_id, body.annotator, body.label, json.dumps(body.tags), body.notes, body.golden,
         datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )
    conn.commit()
    conn.close()
    return {"success": True}


@app.get("/api/tags/{name}")
def get_tags(name: str):
    p = eval_dir(name) / "tags.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


@app.put("/api/tags/{name}")
def put_tags(name: str, body: Tags):
    tags = [t.strip() for t in body.tags if t.strip()]
    (eval_dir(name) / "tags.json").write_text(json.dumps(tags, indent=1), encoding="utf-8")
    return tags


@app.get("/api/stats/{name}")
def stats(name: str, annotator: str = "me"):
    traces = load_traces(name)
    labels = labels_by_id(name, annotator)
    counts = {"pass": 0, "fail": 0, "defer": 0, "unlabeled": 0}
    tag_counts: dict[str, int] = {}
    # confusion[human][grader]
    conf = {"pass": {"pass": 0, "fail": 0}, "fail": {"pass": 0, "fail": 0}}
    disagreements, no_grader = [], 0
    for t in traces:
        lab = labels.get(t["id"], {})
        h = lab.get("label") or "unlabeled"
        counts[h] += 1
        for tag in lab.get("tags", []):
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
        g = grader_pass(t)
        if h in ("pass", "fail"):
            if g is None:
                no_grader += 1
                continue
            gk = "pass" if g else "fail"
            conf[h][gk] += 1
            if h != gk:
                disagreements.append({"id": t["id"], "human": h, "grader": gk, "notes": lab.get("notes", "")})
    n = sum(conf[a][b] for a in conf for b in conf[a])
    agree = conf["pass"]["pass"] + conf["fail"]["fail"]
    po = agree / n if n else None
    kappa = None
    if n:
        hp = (conf["pass"]["pass"] + conf["pass"]["fail"]) / n
        gp = (conf["pass"]["pass"] + conf["fail"]["pass"]) / n
        pe = hp * gp + (1 - hp) * (1 - gp)
        kappa = (po - pe) / (1 - pe) if pe < 1 else None
    # grader precision/recall for catching failures (human = ground truth)
    tp = conf["fail"]["fail"]
    fail_precision = tp / (tp + conf["pass"]["fail"]) if (tp + conf["pass"]["fail"]) else None
    fail_recall = tp / (tp + conf["fail"]["pass"]) if (tp + conf["fail"]["pass"]) else None
    return {
        "total": len(traces), "counts": counts, "tags": tag_counts, "compared": n, "no_grader": no_grader,
        "agreement": po, "kappa": kappa, "confusion": conf,
        "grader_fail_precision": fail_precision, "grader_fail_recall": fail_recall,
        "disagreements": disagreements,
    }


@app.get("/api/export/{name}")
def export_csv(name: str, annotator: str = "me"):
    labels = labels_by_id(name, annotator)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "experiment", "model", "condition", "grader_pass", "human_label", "tags", "notes", "golden", "updated_at"])
    for t in load_traces(name):
        lab = labels.get(t["id"], {})
        w.writerow([t["id"], experiment_of(t), t.get("model", ""), t.get("condition", ""), grader_pass(t), lab.get("label", ""),
                    ";".join(lab.get("tags", [])), lab.get("notes", ""), lab.get("golden", ""), lab.get("updated_at", "")])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}_labels.csv"'})


class Learnings(BaseModel):
    learnings: str


@app.get("/api/experiments/{name}")
def experiments(name: str, annotator: str = "me"):
    """One row per experiment (a run of the eval): progress, label and tag counts, grader pass rate, learnings."""
    labels = labels_by_id(name, annotator)
    conn = get_db(name)
    notes = {r["name"]: r["learnings"] for r in conn.execute("SELECT * FROM experiments")}
    conn.close()
    out: dict[str, dict] = {}
    for t in load_traces(name):
        e = out.setdefault(experiment_of(t), {"name": experiment_of(t), "total": 0, "labeled": 0, "pass": 0, "fail": 0,
                                              "defer": 0, "grader_pass": 0, "grader_n": 0, "tags": {}, "golden": 0})
        lab = labels.get(t["id"], {})
        e["total"] += 1
        if lab.get("label"):
            e["labeled"] += 1
            e[lab["label"]] += 1
        if lab.get("golden"):
            e["golden"] += 1
        for tag in lab.get("tags", []):
            e["tags"][tag] = e["tags"].get(tag, 0) + 1
        g = grader_pass(t)
        if g is not None:
            e["grader_n"] += 1
            e["grader_pass"] += bool(g)
    for e in out.values():
        e["learnings"] = notes.get(e["name"], "")
    return list(out.values())


@app.put("/api/experiments/{name}/{exp}")
def save_learnings(name: str, exp: str, body: Learnings):
    conn = get_db(name)
    conn.execute("""INSERT INTO experiments (name, learnings, updated_at) VALUES (?, ?, ?)
                    ON CONFLICT(name) DO UPDATE SET learnings = excluded.learnings, updated_at = excluded.updated_at""",
                 (exp, body.learnings, now()))
    conn.commit()
    conn.close()
    return {"success": True}


@app.get("/api/golden/{name}")
def golden_set(name: str, annotator: str = "me"):
    """The regression set: every trace marked must-pass or must-fail, as JSONL with the expected verdict."""
    labels = labels_by_id(name, annotator)
    lines = []
    for t in load_traces(name):
        lab = labels.get(t["id"], {})
        if lab.get("golden"):
            lines.append(json.dumps({**t, "expected": "pass" if lab["golden"] == "must_pass" else "fail",
                                     "human_tags": lab.get("tags", []), "human_notes": lab.get("notes", "")}))
    return StreamingResponse(iter(["\n".join(lines) + ("\n" if lines else "")]), media_type="application/x-ndjson",
                             headers={"Content-Disposition": f'attachment; filename="{name}_golden.jsonl"'})


# Media files referenced by traces: /media/<eval>/<path inside data/<eval>/>
DATA.mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=DATA), name="media")

# Single-port mode: serve the built frontend (cd frontend && npm run build) from the same server.
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST / path
        return FileResponse(f if path and f.is_file() else DIST / "index.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
