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
import re
import shutil
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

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


class SpatialNote(BaseModel):
    id: str
    target: Literal["composition", "ablation"]
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    note: str = ""


class LineNote(BaseModel):
    """A comment on one line of the raw trace JSON as the tool prints it (0-based line, its text kept for context)."""
    line: int = Field(ge=0)
    text: str = ""
    note: str = ""


class TextNote(BaseModel):
    """A highlighted passage of the rendered trace with a comment. `anchor` names the element the selection was in
    (e.g. "step:12", or "trace" for the header), `quote` is the selected text; the highlight is re-found by searching
    the quote inside the anchor, so it survives re-renders and layout changes."""
    id: str
    anchor: str = "trace"
    quote: str
    note: str = ""


# Binary per-criterion checks (FAQ: prefer binary over Likert scales), e.g.
# {"metaphor_clarity": true, "aesthetic": false}. None/missing = not judged yet.
# The criteria list itself lives in the frontend (CRITERIA in EvalDetails.tsx).
VisualAnnotations = dict[str, bool | None]


def clean_visual(v: dict | None) -> VisualAnnotations:
    out: VisualAnnotations = {}
    for k, x in (v or {}).items():
        if isinstance(x, bool) or x is None:
            out[k] = x
        elif isinstance(x, (int, float)):   # legacy 1-5 scale: 4+ counts as yes
            out[k] = x >= 4
    return out


GOLDEN = ("", "must_pass", "must_fail")


class Label(BaseModel):
    label: str = ""          # "pass" | "fail" | "defer" | "" (cleared)
    tags: list[str] = Field(default_factory=list)
    notes: str = ""
    spatial_notes: list[SpatialNote] = Field(default_factory=list)
    line_notes: list[LineNote] = Field(default_factory=list)
    text_notes: list[TextNote] = Field(default_factory=list)
    visual_annotations: VisualAnnotations = Field(default_factory=dict)
    golden: str = ""         # "must_pass" | "must_fail" | "": golden-set mark for evaluator regression checks
    annotator: str = "me"


class Experiment(BaseModel):
    """One entry in the experiments log (FAQ: write down and share the learnings from each experiment)."""
    id: str
    name: str = ""
    date: str = ""
    hypothesis: str = ""     # what we changed and why
    learnings: str = ""      # what we saw
    next: str = ""           # what to change next


class Experiments(BaseModel):
    experiments: list[Experiment]


class GroupLabel(BaseModel):
    """Grade for a group of traces (e.g. the 3 graphics generated for one prompt)."""
    criteria: VisualAnnotations = Field(default_factory=dict)   # e.g. {"variety": true}
    best: str | None = None        # trace id of the best output in the group, if any
    notes: str = ""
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


def group_of(t: dict) -> str | None:
    """Traces that answer the same prompt share a group: explicit `group`, else meta.group,
    meta.item (voice), or input.brief / input.prompt (doubleread)."""
    meta, inp = t.get("meta") or {}, t.get("input") or {}
    g = t.get("group") or meta.get("group") or meta.get("item") or inp.get("brief") or inp.get("prompt")
    return str(g) if g else None


def get_db(name: str):
    conn = sqlite3.connect(eval_dir(name) / "labels.sqlite", timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")   # several annotators writing at once never block each other's reads
    conn.execute(
        """CREATE TABLE IF NOT EXISTS labels (
            trace_id TEXT, annotator TEXT, label TEXT, tags TEXT, notes TEXT,
            spatial_notes TEXT, line_notes TEXT, visual_annotations TEXT, updated_at TEXT,
            PRIMARY KEY (trace_id, annotator))"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS group_labels (
            group_id TEXT, annotator TEXT, criteria TEXT, best TEXT, notes TEXT, updated_at TEXT,
            PRIMARY KEY (group_id, annotator))"""
    )
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(labels)")}
    if "spatial_notes" not in columns:
        conn.execute("ALTER TABLE labels ADD COLUMN spatial_notes TEXT NOT NULL DEFAULT '[]'")
    if "line_notes" not in columns:
        conn.execute("ALTER TABLE labels ADD COLUMN line_notes TEXT NOT NULL DEFAULT '[]'")
    if "visual_annotations" not in columns:
        conn.execute("ALTER TABLE labels ADD COLUMN visual_annotations TEXT NOT NULL DEFAULT '{}'")
    if "golden" not in columns:
        conn.execute("ALTER TABLE labels ADD COLUMN golden TEXT NOT NULL DEFAULT ''")
    if "text_notes" not in columns:
        conn.execute("ALTER TABLE labels ADD COLUMN text_notes TEXT NOT NULL DEFAULT '[]'")
    return conn


def labels_by_id(name: str, annotator: str) -> dict[str, dict]:
    conn = get_db(name)
    rows = conn.execute("SELECT * FROM labels WHERE annotator = ?", (annotator,)).fetchall()
    conn.close()
    return {r["trace_id"]: {"label": r["label"] or "", "tags": json.loads(r["tags"] or "[]"),
                            "notes": r["notes"] or "", "spatial_notes": json.loads(r["spatial_notes"] or "[]"),
                            "line_notes": json.loads(r["line_notes"] or "[]"),
                            "text_notes": json.loads(r["text_notes"] or "[]"),
                            "visual_annotations": clean_visual(json.loads(r["visual_annotations"] or "{}")),
                            "golden": r["golden"] or "",
                            "updated_at": r["updated_at"]} for r in rows}


EMPTY_LABEL = {"label": "", "tags": [], "notes": "", "spatial_notes": [], "line_notes": [], "text_notes": [],
               "visual_annotations": {}, "golden": ""}


def others_by_id(name: str, exclude: str) -> dict[str, dict[str, dict]]:
    """trace id -> {annotator: {label, tags, notes, visual_annotations, golden}} for every annotator except `exclude`.
    Several people can label the same trace; each keeps their own row, and this is how we show the rest."""
    conn = get_db(name)
    rows = conn.execute("SELECT * FROM labels WHERE annotator != ? AND label != ''", (exclude,)).fetchall()
    conn.close()
    out: dict[str, dict[str, dict]] = {}
    for r in rows:
        out.setdefault(r["trace_id"], {})[r["annotator"]] = {
            "label": r["label"], "tags": json.loads(r["tags"] or "[]"), "notes": r["notes"] or "",
            "visual_annotations": clean_visual(json.loads(r["visual_annotations"] or "{}")), "golden": r["golden"] or "",
        }
    return out


def group_labels_by_id(name: str, annotator: str) -> dict[str, dict]:
    conn = get_db(name)
    rows = conn.execute("SELECT * FROM group_labels WHERE annotator = ?", (annotator,)).fetchall()
    conn.close()
    return {r["group_id"]: {"criteria": clean_visual(json.loads(r["criteria"] or "{}")), "best": r["best"],
                            "notes": r["notes"] or "", "updated_at": r["updated_at"]} for r in rows}


EMPTY_GROUP = {"criteria": {}, "best": None, "notes": ""}


def groups_of(traces: list[dict]) -> dict[str, list[dict]]:
    """Ordered group id -> traces, in first-appearance order. Ungrouped traces are left out."""
    out: dict[str, list[dict]] = {}
    for t in traces:
        g = group_of(t)
        if g:
            out.setdefault(g, []).append(t)
    return out


def grader_pass(t: dict):
    g = t.get("grader") or {}
    return g.get("pass")


@app.get("/api/evals")
def list_evals(annotator: str = "me"):
    if not DATA.exists():
        return []
    out = []
    for d in sorted(DATA.iterdir()):
        if (d / "traces.jsonl").exists():
            n = len(load_traces(d.name))
            done = sum(1 for v in labels_by_id(d.name, annotator).values() if v["label"])
            out.append({"name": d.name, "count": n, "labeled": done})
    return out


@app.get("/api/annotators/{name}")
def list_annotators(name: str):
    """Everyone who has saved a label or group grade on this eval, with how many traces each has labeled."""
    conn = get_db(name)
    rows = conn.execute(
        """SELECT annotator, SUM(CASE WHEN label != '' THEN 1 ELSE 0 END) AS labeled FROM labels GROUP BY annotator
           UNION ALL SELECT annotator, 0 FROM group_labels WHERE annotator NOT IN (SELECT annotator FROM labels)"""
    ).fetchall()
    conn.close()
    out: dict[str, int] = {}
    for r in rows:
        out[r["annotator"]] = out.get(r["annotator"], 0) + (r["labeled"] or 0)
    return [{"name": k, "labeled": v} for k, v in sorted(out.items(), key=lambda kv: (-kv[1], kv[0]))]


def _agreement(pairs: list[tuple[str, str]]):
    """Percent agreement and Cohen's kappa for a list of (label_a, label_b) over {pass, fail}."""
    n = len(pairs)
    if not n:
        return {"n": 0, "agreement": None, "kappa": None, "confusion": None}
    conf = {"pass": {"pass": 0, "fail": 0}, "fail": {"pass": 0, "fail": 0}}
    for a, b in pairs:
        conf[a][b] += 1
    agree = conf["pass"]["pass"] + conf["fail"]["fail"]
    po = agree / n
    ap = (conf["pass"]["pass"] + conf["pass"]["fail"]) / n
    bp = (conf["pass"]["pass"] + conf["fail"]["pass"]) / n
    pe = ap * bp + (1 - ap) * (1 - bp)
    kappa = (po - pe) / (1 - pe) if pe < 1 else None
    return {"n": n, "agreement": po, "kappa": kappa, "confusion": conf}


@app.get("/api/agreement/{name}")
def agreement(name: str, a: str, b: str):
    """Inter-annotator agreement between annotators a and b on the traces both labeled pass or fail,
    plus per-criterion agreement and the list of disagreements."""
    la, lb = labels_by_id(name, a), labels_by_id(name, b)
    traces = load_traces(name)
    pairs, disagreements = [], []
    crit: dict[str, list[tuple[str, str]]] = {}
    both = 0
    for t in traces:
        x, y = la.get(t["id"]), lb.get(t["id"])
        if not x or not y:
            continue
        if x["label"] and y["label"]:
            both += 1
        if x["label"] in ("pass", "fail") and y["label"] in ("pass", "fail"):
            pairs.append((x["label"], y["label"]))
            if x["label"] != y["label"]:
                disagreements.append({"id": t["id"], a: x["label"], b: y["label"],
                                      "notes_a": x.get("notes", ""), "notes_b": y.get("notes", "")})
        for k, v in x.get("visual_annotations", {}).items():
            w = y.get("visual_annotations", {}).get(k)
            if v is not None and w is not None:
                crit.setdefault(k, []).append(("pass" if v else "fail", "pass" if w else "fail"))
    only_a = sum(1 for t in traces if la.get(t["id"], {}).get("label") and not lb.get(t["id"], {}).get("label"))
    only_b = sum(1 for t in traces if lb.get(t["id"], {}).get("label") and not la.get(t["id"], {}).get("label"))
    return {"a": a, "b": b, "both_labeled": both, "only_a": only_a, "only_b": only_b,
            "label": _agreement(pairs),
            "criteria": {k: _agreement(v) for k, v in crit.items()},
            "disagreements": disagreements}


@app.get("/api/traces/{name}")
def list_traces(name: str, annotator: str = "me"):
    """Trace index for navigation and progress (like the template's /api/inputs)."""
    labels = labels_by_id(name, annotator)
    others = others_by_id(name, annotator)
    out = []
    for i, t in enumerate(load_traces(name)):
        lab = labels.get(t["id"], {})
        out.append({
            "index": i, "id": t["id"], "model": t.get("model"), "condition": t.get("condition"),
            "experiment": t.get("experiment"), "group": group_of(t), "meta": t.get("meta", {}),
            "summary": t.get("summary", ""), "golden": lab.get("golden", ""),
            "others": {a: v["label"] for a, v in others.get(t["id"], {}).items()},
            "grader_pass": grader_pass(t), "label": lab.get("label", ""), "tags": lab.get("tags", []),
            "visual_annotations": lab.get("visual_annotations", {}),
            "has_notes": bool(lab.get("notes") or lab.get("spatial_notes") or lab.get("line_notes") or lab.get("text_notes") or any(
                value not in (None, "") for value in lab.get("visual_annotations", {}).values()
            )),
        })
    return out


@app.get("/api/traces/{name}/{trace_id}")
def get_trace(name: str, trace_id: str, annotator: str = "me"):
    for t in load_traces(name):
        if t["id"] == trace_id:
            lab = labels_by_id(name, annotator).get(trace_id, dict(EMPTY_LABEL))
            g = group_of(t)
            siblings = [s["id"] for s in groups_of(load_traces(name)).get(g, [])] if g else []
            return {"trace": t, "annotation": lab, "group": g, "siblings": siblings,
                    "others": others_by_id(name, annotator).get(trace_id, {})}
    raise HTTPException(status_code=404, detail="trace not found")


@app.get("/api/groups/{name}")
def list_groups(name: str, annotator: str = "me"):
    """One row per group (prompt): its traces with their labels, plus the group grade."""
    labels = labels_by_id(name, annotator)
    glabels = group_labels_by_id(name, annotator)
    out = []
    for i, (g, ts) in enumerate(groups_of(load_traces(name)).items()):
        gl = glabels.get(g, EMPTY_GROUP)
        out.append({
            "index": i, "id": g, "summary": ts[0].get("summary", ""),
            "traces": [{"id": t["id"], "model": t.get("model"), "condition": t.get("condition"),
                        "grader_pass": grader_pass(t), "label": labels.get(t["id"], {}).get("label", ""),
                        "tags": labels.get(t["id"], {}).get("tags", []),
                        "visual_annotations": labels.get(t["id"], {}).get("visual_annotations", {})} for t in ts],
            "criteria": gl["criteria"], "best": gl["best"], "has_notes": bool(gl["notes"]),
            "graded": any(v is not None for v in gl["criteria"].values()) or bool(gl["best"]),
        })
    return out


@app.get("/api/groups/{name}/{group_id}")
def get_group(name: str, group_id: str, annotator: str = "me"):
    ts = groups_of(load_traces(name)).get(group_id)
    if not ts:
        raise HTTPException(status_code=404, detail="group not found")
    labels = labels_by_id(name, annotator)
    return {
        "id": group_id,
        "traces": [{"trace": t, "annotation": labels.get(t["id"], dict(EMPTY_LABEL))} for t in ts],
        "annotation": group_labels_by_id(name, annotator).get(group_id, EMPTY_GROUP),
    }


@app.put("/api/group-labels/{name}/{group_id}")
def save_group_label(name: str, group_id: str, body: GroupLabel):
    ts = groups_of(load_traces(name)).get(group_id)
    if not ts:
        raise HTTPException(status_code=404, detail="group not found")
    if body.best is not None and body.best not in {t["id"] for t in ts}:
        raise HTTPException(status_code=400, detail="best must be a trace id in this group")
    conn = get_db(name)
    conn.execute(
        """INSERT INTO group_labels (group_id, annotator, criteria, best, notes, updated_at)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(group_id, annotator) DO UPDATE SET
             criteria = excluded.criteria, best = excluded.best, notes = excluded.notes, updated_at = excluded.updated_at""",
        (group_id, body.annotator, json.dumps(clean_visual(body.criteria)), body.best, body.notes,
         datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )
    conn.commit()
    conn.close()
    return {"success": True}


@app.put("/api/labels/{name}/{trace_id}")
def save_label(name: str, trace_id: str, body: Label):
    """Upsert, called on every click/keypress (auto-save)."""
    if not any(t["id"] == trace_id for t in load_traces(name)):
        raise HTTPException(status_code=404, detail="trace not found")
    if body.label not in ("", "pass", "fail", "defer"):
        raise HTTPException(status_code=400, detail="label must be pass, fail, defer or empty")
    if body.golden not in GOLDEN:
        raise HTTPException(status_code=400, detail="golden must be must_pass, must_fail or empty")
    conn = get_db(name)
    conn.execute(
        """INSERT INTO labels
           (trace_id, annotator, label, tags, notes, spatial_notes, line_notes, text_notes, visual_annotations, golden, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(trace_id, annotator) DO UPDATE SET
             label = excluded.label, tags = excluded.tags, notes = excluded.notes,
             spatial_notes = excluded.spatial_notes, line_notes = excluded.line_notes, text_notes = excluded.text_notes,
             visual_annotations = excluded.visual_annotations,
             golden = excluded.golden, updated_at = excluded.updated_at""",
        (trace_id, body.annotator, body.label, json.dumps(body.tags), body.notes,
         json.dumps([note.model_dump() for note in body.spatial_notes]),
         json.dumps([note.model_dump() for note in body.line_notes if note.note.strip()]),
         json.dumps([note.model_dump() for note in body.text_notes]),
         json.dumps(clean_visual(body.visual_annotations)), body.golden,
         datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )
    conn.commit()
    conn.close()
    return {"success": True}



# ---- upload: a zip (or a bare .jsonl / .json) of traces becomes data/<eval>/traces.jsonl ----
# The body is the raw file (no multipart, so no extra dependency). Members are read in memory and never
# extracted to disk, so archive paths cannot escape the data folder. Labels are never touched: they are
# keyed by trace id in labels.sqlite, so re-uploading a run keeps everyone's work.

AGENT_TAGS = ["reading A unclear", "reading B unclear", "juxtaposition not replacement", "cliché",
              "stage skipped", "tool misuse"]


def _parse_traces(name: str, raw: bytes) -> list[dict]:
    """Traces in one file: a .jsonl (one per line), a .json holding one trace or a list of traces."""
    base = Path(name).name
    if base.startswith(".") or "__MACOSX" in name:
        return []
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return []
    out: list[dict] = []
    if base.endswith(".jsonl"):
        for line in text.splitlines():
            if line.strip():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    elif base.endswith(".json"):
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            return []
        out = obj if isinstance(obj, list) else [obj]
    # a trace is a dict with an id and either steps or an output; skips dataset tasks, configs, etc.
    return [t for t in out if isinstance(t, dict) and isinstance(t.get("id"), str) and ("steps" in t or "output" in t)]


def _traces_from_upload(filename: str, body: bytes, renders: dict | None = None) -> list[dict]:
    """All traces in the upload. With `renders`, also collects PNG files by safe base name."""
    if body[:4] == b"PK\x03\x04":
        traces: list[dict] = []
        with zipfile.ZipFile(io.BytesIO(body)) as zf:
            for info in zf.infolist():
                if info.is_dir() or info.file_size >= 512 * 1024 * 1024:
                    continue
                base = Path(info.filename).name
                if renders is not None and base.lower().endswith(".png") and not base.startswith(".") \
                        and "__MACOSX" not in info.filename and info.file_size < 20 * 1024 * 1024:
                    renders[re.sub(r"[^A-Za-z0-9_.-]+", "_", base)] = zf.read(info)
                    continue
                traces.extend(_parse_traces(info.filename, zf.read(info)))
        return traces
    return _parse_traces(filename or "upload.jsonl", body)


def safe_eval_name(name: str) -> str:
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-_.")
    return name[:64]


@app.post("/api/upload")
async def upload_traces(request: Request, name: str = "", filename: str = ""):
    """Ingest traces into data/<name>/traces.jsonl. Existing traces with the same id are replaced, new
    ones appended; `name` defaults to the traces' `eval` field (e.g. doubleread-agent)."""
    body = await request.body()
    if not body:
        raise HTTPException(status_code=400, detail="empty upload")
    renders: dict[str, bytes] = {}
    try:
        traces = _traces_from_upload(filename, body, renders)
    except zipfile.BadZipFile:
        raise HTTPException(status_code=400, detail="not a zip file")
    if not traces:
        raise HTTPException(status_code=400, detail="no traces found: expected agent_traces.jsonl / traces.jsonl or trace .json files")
    # one dataset per import: named by the user, else after the uploaded file (e.g. qwen-D01-r1-trace)
    ev = safe_eval_name(name or Path(filename).stem or str(traces[0].get("eval") or "upload"))
    if not ev:
        raise HTTPException(status_code=400, detail="bad eval name")
    d = DATA / ev
    d.mkdir(parents=True, exist_ok=True)
    path = d / "traces.jsonl"
    existing: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                t = json.loads(line)
                existing[t["id"]] = t
    ids = set(existing)
    added = updated = 0
    # A bundle can hold the same trace twice (agent_traces.jsonl + trace_<id>.json + an older traces.jsonl):
    # keep the richest copy, i.e. an agent-trace with steps over a flat trace.
    best: dict[str, dict] = {}
    for t in traces:
        cur = best.get(t["id"])
        if cur is None or ("steps" in t and "steps" not in cur):
            best[t["id"]] = t
    traces = list(best.values())
    for t in traces:
        if t["id"] in ids:
            updated += 1
        else:
            added += 1
            ids.add(t["id"])
        existing[t["id"]] = t
    with path.open("w", encoding="utf-8") as f:
        for t in existing.values():
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    tags_path = d / "tags.json"
    if not tags_path.exists() and any(t.get("eval") == "doubleread-agent" for t in traces):
        tags_path.write_text(json.dumps(AGENT_TAGS, indent=1, ensure_ascii=False), encoding="utf-8")
    if renders:
        rd = d / "renders"
        rd.mkdir(exist_ok=True)
        for fn, data in renders.items():
            (rd / fn).write_bytes(data)
    info_path = d / "dataset.json"
    info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {"created_at": now()}
    info.setdefault("imports", []).append({"file": Path(filename).name, "at": now(), "added": added, "updated": updated,
                                           "renders": len(renders)})
    info["schema"] = sorted({str(t.get("schema") or t.get("eval") or "trace") for t in existing.values()})
    info_path.write_text(json.dumps(info, indent=1), encoding="utf-8")
    rows = load_traces(ev)
    return {"name": ev, "added": added, "updated": updated, "total": len(rows), "groups": len(groups_of(rows)),
            "renders": len(renders)}


# ---- datasets: every folder under data/ with a traces.jsonl ----

@app.get("/api/datasets")
def list_datasets(annotator: str = "me"):
    out = []
    for e in list_evals(annotator):
        d = DATA / e["name"]
        info = json.loads((d / "dataset.json").read_text(encoding="utf-8")) if (d / "dataset.json").exists() else {}
        labels = labels_by_id(e["name"], annotator)
        counts = {k: sum(1 for v in labels.values() if v["label"] == k) for k in ("pass", "fail", "defer")}
        imports = info.get("imports", [])
        out.append({**e, **counts, "created_at": info.get("created_at"), "schema": info.get("schema", []),
                    "source": imports[-1]["file"] if imports else None})
    return out


@app.delete("/api/datasets/{name}")
def delete_dataset(name: str):
    """Delete a dataset folder: its traces, renders AND everyone's labels. The UI asks to type the name first."""
    d = eval_dir(name)
    shutil.rmtree(d)
    _cache.pop(name, None)
    return {"deleted": name}


# ---- export for a model: one flat record per trace, human labels next to what the model did ----

def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _first_failure(t: dict):
    ff = (t.get("grader") or {}).get("first_failure")
    if not ff:
        return None
    return {"step": ff.get("step"), "at": ff.get("at"), "after": ff.get("after"), "checks": ff.get("checks", [])}


def model_record(t: dict, lab: dict) -> dict:
    o, i, g = t.get("output") or {}, t.get("input") or {}, t.get("grader") or {}
    notes = [lab.get("notes", "")] if lab.get("notes") else []
    for n in lab.get("text_notes", []):
        notes.append(f'[{n.get("anchor", "trace")}] "{n.get("quote", "")}": {n.get("note", "")}')
    for n in lab.get("line_notes", []):
        notes.append(f'[line {n.get("line", "?")}] {n.get("note", "")}')
    for n in lab.get("spatial_notes", []):
        notes.append(f'[image region] {n.get("note", "")}')
    human_steps = sorted({n.get("anchor") for n in lab.get("text_notes", []) if str(n.get("anchor", "")).startswith("step:")})
    return {
        "trace_id": t["id"],
        "experiment": t.get("experiment"),
        "model": t.get("model"),
        "condition": t.get("condition"),
        "brief": i.get("brief") or t.get("summary"),
        "model_declared": {"shown": o.get("shown"), "absent": o.get("absent"), "slot": o.get("slot"),
                           "concepts": o.get("concepts"), "pivot": o.get("pivot"), "intention": o.get("intention")},
        "reference": i.get("reference"),
        "grader": {"pass": g.get("pass"), "detail": g.get("detail"), "score": g.get("score")},
        "first_failure_step": _first_failure(t),
        "human": {"label": lab.get("label") or None, "failure_tags": lab.get("tags", []),
                  "notes": notes, "steps_flagged": human_steps, "golden": lab.get("golden") or None,
                  "criteria": lab.get("visual_annotations", {}), "updated_at": lab.get("updated_at")},
        "human_agrees_with_grader": (None if g.get("pass") is None or lab.get("label") not in ("pass", "fail")
                                     else (lab["label"] == "pass") == bool(g["pass"])),
    }


@app.get("/api/export-model/{name}")
def export_model(name: str, format: str = "json", annotator: str = "me", labeled_only: bool = False):
    labels = labels_by_id(name, annotator)
    recs = [model_record(t, labels.get(t["id"], {})) for t in load_traces(name)]
    if labeled_only:
        recs = [r for r in recs if r["human"]["label"]]
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["trace_id", "experiment", "model", "brief", "model_shown", "model_absent", "model_slot",
                    "reference_shown", "reference_absent", "grader_pass", "grader_detail", "first_failure_step",
                    "first_failure_at", "first_failure_checks", "human_label", "failure_tags", "notes",
                    "steps_flagged", "golden", "human_agrees_with_grader"])
        for r in recs:
            ff, md, ref = r["first_failure_step"] or {}, r["model_declared"], r["reference"] or {}
            w.writerow([r["trace_id"], r["experiment"], r["model"], r["brief"], md["shown"], md["absent"], md["slot"],
                        ref.get("shown"), ref.get("absent"), r["grader"]["pass"], r["grader"]["detail"],
                        ff.get("step"), ff.get("at"), ";".join(ff.get("checks", [])), r["human"]["label"],
                        ";".join(r["human"]["failure_tags"]), " | ".join(r["human"]["notes"]),
                        ";".join(r["human"]["steps_flagged"]), r["human"]["golden"], r["human_agrees_with_grader"]])
        return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="{name}_annotations.csv"'})
    doc = {
        "dataset": name,
        "annotator": annotator,
        "exported_at": now(),
        "readme": ("One record per trace. model_declared = what the model said it drew (shown object, absent object, "
                   "the slot the shown object fills). grader = automatic verdict; first_failure_step = first step whose "
                   "tool/args/state checks failed. human = the annotator's binary pass/fail, failure tags, notes "
                   "(notes quoting a step start with [step:N]), golden = must_pass/must_fail regression marks."),
        "failure_tags": get_tags(name),
        "counts": {k: sum(1 for r in recs if r["human"]["label"] == k) for k in ("pass", "fail", "defer")}
                  | {"unlabeled": sum(1 for r in recs if not r["human"]["label"])},
        "records": recs,
    }
    return JSONResponse(doc, headers={"Content-Disposition": f'attachment; filename="{name}_annotations.json"'})



@app.get("/api/tags/{name}")
def get_tags(name: str):
    p = eval_dir(name) / "tags.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


@app.put("/api/tags/{name}")
def put_tags(name: str, body: Tags):
    tags = [t.strip() for t in body.tags if t.strip()]
    (eval_dir(name) / "tags.json").write_text(json.dumps(tags, indent=1), encoding="utf-8")
    return tags


# Experiments log: data/<eval>/experiments.json (committed, unlike labels: it is the shared record)
@app.get("/api/experiments/{name}")
def get_experiments(name: str):
    p = eval_dir(name) / "experiments.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


@app.put("/api/experiments/{name}")
def put_experiments(name: str, body: Experiments):
    data = [e.model_dump() for e in body.experiments]
    (eval_dir(name) / "experiments.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    return data


@app.get("/api/experiment-runs/{name}")
def experiment_runs(name: str, annotator: str = "me"):
    """One row per generation run (trace `experiment`, else meta.experiment, condition): progress, human and grader
    pass counts, golden marks and failure-mode counts, so runs can be compared side by side."""
    labels = labels_by_id(name, annotator)
    out: dict[str, dict] = {}
    for t in load_traces(name):
        run = t.get("experiment") or (t.get("meta") or {}).get("experiment") or t.get("condition") or "default"
        e = out.setdefault(run, {"name": run, "total": 0, "labeled": 0, "pass": 0, "fail": 0, "defer": 0,
                                 "grader_pass": 0, "grader_n": 0, "golden": 0, "tags": {}})
        lab = labels.get(t["id"], {})
        e["total"] += 1
        if lab.get("label") in ("pass", "fail", "defer"):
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
    return list(out.values())


@app.get("/api/golden/{name}")
def golden_set(name: str, annotator: str = "me"):
    """Golden set as JSONL: every trace marked must-pass / must-fail, with `expected` ("pass" | "fail").
    Feed it to an evaluator regression script: fail loudly if any verdict flips."""
    labels = labels_by_id(name, annotator)
    lines = []
    for t in load_traces(name):
        g = labels.get(t["id"], {}).get("golden")
        if g:
            lines.append(json.dumps({**t, "expected": "pass" if g == "must_pass" else "fail",
                                     "notes": labels[t["id"]].get("notes", "")}, ensure_ascii=False))
    return StreamingResponse(iter(["\n".join(lines) + ("\n" if lines else "")]), media_type="application/x-ndjson",
                             headers={"Content-Disposition": f'attachment; filename="{name}_golden.jsonl"'})


def _pct(x):
    return "n/a" if x is None else f"{100 * x:.0f}%"


@app.get("/api/summary/{name}")
def summary_markdown(name: str, annotator: str = "me"):
    """Markdown summary of the eval so far, to paste into the team channel after each session."""
    s = stats(name, annotator)
    traces = load_traces(name)
    labels = labels_by_id(name, annotator)
    today = datetime.now(timezone.utc).date().isoformat()
    L = [f"# {name}: eval summary ({today})", ""]
    c = s["counts"]
    L += [f"**Labeled:** {c['pass'] + c['fail'] + c['defer']} / {s['total']} "
          f"(pass {c['pass']}, fail {c['fail']}, defer {c['defer']}, unlabeled {c['unlabeled']})"]
    exps = sorted({t.get("experiment") for t in traces if t.get("experiment")})
    if exps:
        L.append("")
        L.append("**Per experiment run:**")
        for e in exps:
            ts = [t for t in traces if t.get("experiment") == e]
            ls = [labels.get(t["id"], {}).get("label") for t in ts]
            L.append(f"- `{e}`: {len(ts)} traces, {ls.count('pass')} pass / {ls.count('fail')} fail / "
                     f"{sum(1 for x in ls if not x)} unlabeled")
    kappa_txt = "n/a" if s["kappa"] is None else f"{s['kappa']:.2f}"
    L += ["", "## Grader vs human", "",
          f"- compared: {s['compared']} traces (pass/fail labels only; {s['no_grader']} had no grader verdict)",
          f"- agreement: **{_pct(s['agreement'])}**, Cohen's kappa: **{kappa_txt}**",
          f"- grader catches failures (recall): {_pct(s['grader_fail_recall'])}",
          f"- grader's fails are real (precision): {_pct(s['grader_fail_precision'])}",
          f"- disagreements: {len(s['disagreements'])}" + (
              " (" + ", ".join(d["id"] for d in s["disagreements"][:10]) + (", ..." if len(s["disagreements"]) > 10 else "") + ")"
              if s["disagreements"] else "")]
    if s["tags"]:
        L += ["", "## Failure modes", ""]
        L += [f"- {k}: {v}" for k, v in sorted(s["tags"].items(), key=lambda kv: -kv[1])]
    if s["criteria"]:
        L += ["", "## Criteria (binary)", ""]
        L += [f"- {k}: {v['yes']} yes / {v['no']} no" for k, v in s["criteria"].items()]
        pa = s["pass_all"]
        L.append(f"- pass all: {pa['all_yes']} / {pa['judged']}")
    g = s["groups"]
    if g["total"] and g["criteria"]:
        L += ["", "## Groups (outputs per prompt)", "", f"- graded: {g['graded']} / {g['total']}"]
        L += [f"- {k}: {v['yes']} yes / {v['no']} no" for k, v in g["criteria"].items()]
    gold = s["golden"]
    L += ["", f"**Golden set:** {gold['must_pass']} must-pass, {gold['must_fail']} must-fail "
          f"(`/api/golden/{name}`)"]
    exps_log = get_experiments(name)
    if exps_log:
        L += ["", "## Experiments and learnings", ""]
        for e in exps_log:
            L.append(f"### {e.get('name') or e.get('id')}" + (f" ({e['date']})" if e.get("date") else ""))
            for key, title in (("hypothesis", "Change / hypothesis"), ("learnings", "Learnings"), ("next", "Next")):
                if e.get(key):
                    L += [f"**{title}:** {e[key]}", ""]
    return StreamingResponse(iter(["\n".join(L) + "\n"]), media_type="text/markdown; charset=utf-8")


@app.get("/api/stats/{name}")
def stats(name: str, annotator: str = "me"):
    traces = load_traces(name)
    labels = labels_by_id(name, annotator)
    counts = {"pass": 0, "fail": 0, "defer": 0, "unlabeled": 0}
    tag_counts: dict[str, int] = {}
    # confusion[human][grader]
    conf = {"pass": {"pass": 0, "fail": 0}, "fail": {"pass": 0, "fail": 0}}
    disagreements, no_grader = [], 0
    # per-criterion yes/no counts, and the FAQ's "pass all" rate over traces where every criterion was judged
    criteria: dict[str, dict[str, int]] = {}
    pass_all = {"judged": 0, "all_yes": 0}
    golden = {"must_pass": 0, "must_fail": 0}
    for t in traces:
        lab = labels.get(t["id"], {})
        h = lab.get("label") or "unlabeled"
        counts[h] += 1
        if lab.get("golden") in golden:
            golden[lab["golden"]] += 1
        for tag in lab.get("tags", []):
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
        va = {k: v for k, v in lab.get("visual_annotations", {}).items() if v is not None}
        for k, v in va.items():
            criteria.setdefault(k, {"yes": 0, "no": 0})["yes" if v else "no"] += 1
        if va:
            pass_all["judged"] += 1
            pass_all["all_yes"] += int(all(va.values()))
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
    # group-level rubric (e.g. variety across the 3 outputs for one prompt)
    groups = groups_of(traces)
    glabels = group_labels_by_id(name, annotator)
    group_criteria: dict[str, dict[str, int]] = {}
    group_pass_all = {"judged": 0, "all_yes": 0}
    for g in groups:
        gc = {k: v for k, v in glabels.get(g, EMPTY_GROUP)["criteria"].items() if v is not None}
        for k, v in gc.items():
            group_criteria.setdefault(k, {"yes": 0, "no": 0})["yes" if v else "no"] += 1
        if gc:
            group_pass_all["judged"] += 1
            group_pass_all["all_yes"] += int(all(gc.values()))
    return {
        "total": len(traces), "counts": counts, "tags": tag_counts, "criteria": criteria, "pass_all": pass_all,
        "golden": golden,
        "groups": {"total": len(groups), "graded": sum(1 for g in groups if g in glabels),
                   "criteria": group_criteria, "pass_all": group_pass_all},
        "compared": n, "no_grader": no_grader,
        "agreement": po, "kappa": kappa, "confusion": conf,
        "grader_fail_precision": fail_precision, "grader_fail_recall": fail_recall,
        "disagreements": disagreements,
    }


@app.get("/api/export/{name}")
def export_csv(name: str, annotator: str = "me"):
    labels = labels_by_id(name, annotator)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([
        "id", "experiment", "group", "model", "condition", "grader_pass", "human_label", "golden", "tags", "notes",
        "spatial_notes", "line_notes", "text_notes", "visual_annotations", "updated_at",
    ])
    for t in load_traces(name):
        lab = labels.get(t["id"], {})
        w.writerow([t["id"], t.get("experiment", ""), group_of(t) or "", t.get("model", ""), t.get("condition", ""),
                    grader_pass(t), lab.get("label", ""), lab.get("golden", ""),
                    ";".join(lab.get("tags", [])), lab.get("notes", ""),
                    json.dumps(lab.get("spatial_notes", [])), json.dumps(lab.get("line_notes", [])),
                    json.dumps(lab.get("text_notes", [])),
                    json.dumps(lab.get("visual_annotations", {})), lab.get("updated_at", "")])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}_labels.csv"'})


@app.get("/api/export-groups/{name}")
def export_groups_csv(name: str, annotator: str = "me"):
    glabels = group_labels_by_id(name, annotator)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["group", "trace_ids", "criteria", "best", "notes", "updated_at"])
    for g, ts in groups_of(load_traces(name)).items():
        gl = glabels.get(g, EMPTY_GROUP)
        w.writerow([g, ";".join(t["id"] for t in ts), json.dumps(gl["criteria"]), gl["best"] or "", gl["notes"],
                    gl.get("updated_at", "")])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}_groups.csv"'})


# Media files referenced by traces: /media/<eval>/<path inside data/<eval>/>
DATA.mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=DATA), name="media")

# Single-port mode: serve the built frontend (cd frontend && npm run build) from the same server.
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        # index.html names the hashed bundle, so never let the browser cache it: a rebuild then shows on reload.
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})


if __name__ == "__main__":
    import uvicorn
    import socket
    host = os.environ.get("EVAL_HOST", "0.0.0.0")   # all interfaces, so teammates on the same network can connect
    port = int(os.environ.get("EVAL_PORT", "8000"))
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except OSError:
        lan_ip = "<your-ip>"
    print(f"eval-notebook: open http://localhost:{port}  ·  teammates on this network: http://{lan_ip}:{port}")
    print("(single-port mode needs frontend/dist: cd frontend && npm run build)" if not DIST.exists() else "")
    uvicorn.run(app, host=host, port=port)
