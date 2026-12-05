"""Builds shapekit.ipynb (one sandbox per construction tool + toolset test). Edit cells here, then:
python build_shapekit_notebook.py"""
import nbformat as nbf

md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
cells = [
md("""# DoubleRead shape kit: BUILD tools and EVALUATE tools

**Why this split.** The first version split tools by geometry (`lines` vs `curves`). That axis is weak: `pen` draws straight lines too,
`prim` draws circles, so it mostly tests tool wording. The split that matters for a design loop is **making vs judging**:
build tools change the canvas, evaluate tools only report on it (like Clip Studio's object selection, or a designer squinting at a thumbnail).
That gives clean experiment conditions (build blind / build + look / build + measurements / + a stranger's read),
lets traces count *how often a model checks its work*, and turns "is my edge visible?" into a number instead of hoping a VLM notices
(Render-in-the-Loop, arXiv 2604.20730, found untrained models gain little from just seeing their render).

| BUILD (changes the canvas) | | EVALUATE (read-only) | |
|---|---|---|---|
| `pen` | vertices, corner `[x,y]` or smooth `[x,y,"s"]`, `round`, `mirror_x` (Clip Studio polygon/polyline, Illustrator pen) | `look` | render with a labelled pixel grid |
| `prim` | rect, ellipse, n-gon/star, thick line (figure tools) | `select` | piece by id or at a point: outline highlighted, its call with numbered vertices |
| `spine` | centre line + width per point (medial axis, skeletal strokes) | `contrast` | how much of each piece's outline is visible (same value both sides = lost edge) |
| `combine` | union / subtract / intersect / xor (cut-paper, Pathfinder) | `stamp` | poster or one silhouette at 48 px: how much shape survives |
| `mirror` | reflect, optionally union (symmetry ruler) | `pivot_test` | render without the pivot + how much it changes |
| `edit` | change an earlier call (move vertex 3) and replay: a CAD-style feature tree, so combined pieces update | `composition` | `drlib.analyze`: masses, hot spot on pivot?, balance |
| `transform`, `paint`, `delete` | move/rotate/scale, value + stacking, remove | `blind_read` | a fresh model with no context says what it sees (paid, cached) |

Logic: `drshapes.py` (shapely, BSD-3, for geometry; `drlib` for rendering, analysis, decoding and caching). Programs: `fixtures/shapekit_programs.json`.
**Setup:** `pip install shapely` once. Sections 1-8 run offline; only section 9 can call the API."""),
code("""import json, base64, html
from pathlib import Path
from IPython.display import HTML, display
import drlib as dr, drshapes as K, drencode as E

P = json.loads(Path("fixtures/shapekit_programs.json").read_text(encoding="utf-8"))
def b64(png): return "data:image/png;base64," + base64.b64encode(png).decode()
def img(im, h=150): return f"<img src='{b64(dr.to_png(im))}' style='height:{h}px;border:1px solid #ccc'>"

def sandbox(programs: dict, h: int = 150, show_calls: bool = True):
    \"\"\"Replay each named program and show render + the calls + what the tools reported. Edit a program and re-run.\"\"\"
    kits = {}
    for name, prog in programs.items():
        k = K.Kit(prog["canvas"]["w"], prog["canvas"]["h"], prog.get("background", 2))
        reports = [k.call(c["tool"], {a: b for a, b in c.items() if a != "tool"}) for c in prog["calls"]]
        kits[name] = k
    rs = dr.render_many([k.to_scene() for k in kits.values()])
    t = "<table>"
    for (name, k), r in zip(kits.items(), rs):
        calls = "<br>".join(html.escape(json.dumps(c, ensure_ascii=False)) for c in k.calls) if show_calls else ""
        t += (f"<tr><td style='vertical-align:top'><b>{html.escape(name)}</b><br>{img(r.image(), h)}</td>"
              f"<td style='vertical-align:top;font-family:monospace;font-size:11px'>{calls}<hr>"
              f"{'<br>'.join(html.escape(k.report(i)) for i in k.pieces)}</td></tr>")
    display(HTML(t + "</table>"))
    return kits"""),
md("""## 1. `pen`: corner vs smooth vertices

The same three points as corners, then all smooth, then a leaf (two corners, two smooth), rounded corners, and a half profile mirrored into a vase.
Smooth points get Catmull-Rom tangents; corner-to-corner segments stay straight."""),
code("""_ = sandbox(P["sandbox"]["pen"])"""),
md("""## 2. `prim`: lines and squares"""),
code("""_ = sandbox(P["sandbox"]["prim"])"""),
md("""## 3. `spine`: curves with thickness

Each point is `[x, y, width]`; the centre line is smoothed and the width interpolated, so a flame is five numbers per point instead of a careful outline."""),
code("""_ = sandbox(P["sandbox"]["spine"])"""),
md("""## 4. `combine`: cut-paper booleans

This is the most DoubleRead-shaped tool: a keyhole is a circle ∪ a trapezoid, a crescent is a circle − a circle,
and negative space (a figure cut out of a lit door) is a subtraction, so the pivot stays a named piece you can remove."""),
code("""_ = sandbox(P["sandbox"]["combine"])"""),
md("""## 5. `mirror`: one face profile, mirrored, is Rubin's vase

A double image from two tool calls: the dark reads as two faces, the light gap as a vase."""),
code("""_ = sandbox(P["sandbox"]["mirror"], h=200)"""),
md("""## 6. `edit`: change an earlier call and everything downstream updates

The canvas is a history of build calls. `edit` changes one call and replays the rest, so editing the head (an input to the `figure` union)
updates the figure. Deleting the head drops the union that needed it, and the tool says so."""),
code("""k = K.build(P["k1"])
before = k.render()
print(k.call("edit", {"id": "head", "set": {"w": 36, "h": 36}}))
print(k.call("edit", {"id": "body", "vertex": {"i": 3, "to": [190, 112]}}))
after = k.render()
k2 = K.build(P["k1"]); print(k2.call("delete", {"id": "head"}))
display(HTML(f"<table><tr><td>{img(before.image(), 120)}<br>before</td><td>{img(after.image(), 120)}<br>head bigger, body foot moved</td><td>{img(k2.render().image(), 120)}<br>head deleted</td></tr></table>"))"""),
md("""## 7. Evaluate tools, on a good design and a flawed one

The flawed one has the classic three-value mistakes: a light shape on a light ground (lost edge), a thin detail that vanishes at stamp size,
and a pivot that barely changes the frame. Each evaluate tool should catch one of them. Images are what the model would receive."""),
code("""def show_eval(kit, pivot, calls):
    ev = K.Evaluator(kit, pivot=pivot)
    for name, args in calls:
        out = kit.call(name, args, ev)
        blocks = [{"type": "text", "text": out}] if isinstance(out, str) else out
        h = "".join(f"<img src='data:image/png;base64,{b['source']['data']}' style='max-height:170px'>" if b["type"] == "image"
                    else f"<pre style='white-space:pre-wrap;font-size:11px'>{html.escape(b['text'])}</pre>" for b in blocks)
        display(HTML(f"<b>{name}({json.dumps(args)})</b><br>{h}"))

good = K.build(P["k1"])
show_eval(good, ["figure"], [("contrast", {}), ("select", {"at": [214, 60]}), ("stamp", {"id": "figure"}), ("pivot_test", {}), ("composition", {}), ("blind_read", {})])"""),
code("""bad = K.build(P["flawed"])
show_eval(bad, P["flawed"]["pivot"], [("look", {}), ("contrast", {}), ("stamp", {"id": "antenna"}), ("pivot_test", {})])"""),
md("""## 8. K1 rebuilt with the kit

Six calls: door (`prim`), spill and cast (`pen`), head (`prim` ellipse) ∪ body (`pen`) = `figure` (`combine`), which is the pivot.
Compared with the hand-written SVG baseline, and with the pivot removed by id."""),
code("""saved = json.loads(Path("fixtures/saved_samples.json").read_text(encoding="utf-8"))
K1 = next(s for s in saved if s["id"] == "K1")
scene = K.program_scene(P["k1"])
kit_full, kit_abl, ref, ref_abl = dr.render_many([scene, dr.drop_pivot(scene, scene["pivot"]), K1, dr.drop_pivot(K1, K1["pivot"])])
display(HTML(f"<table><tr><td>{img(ref.image(), 136)}<br>baseline SVG</td><td>{img(kit_full.image(), 136)}<br>kit, mIoU {E.miou(ref.vm, kit_full.vm):.3f}</td>"
             f"<td>{img(kit_abl.image(), 136)}<br>kit, pivot removed, mIoU {E.miou(ref_abl.vm, kit_abl.vm):.3f}</td></tr></table>"))
print("~tokens: kit program", E.approx_tokens(P["k1"]["calls"]), "| SVG layers", E.approx_tokens(K1["layers"]))"""),
md("""## 9. Experiments (optional live calls, off by default)

Two separate questions, so each has one variable:
- **A. Does the build toolset matter?** Copy a target silhouette (shown with a pixel grid) using `lines`, `curves` or `all` build tools; evaluate set fixed to `look`.
  Score: mIoU against the target. Hypotheses are in each target's `suits` field.
- **B. Does evaluating help the design?** Design a DoubleRead poster from a brief with all build tools and each evaluate set: `none`, `look`, `measure`, `measure+blind`.
  Score: the bench's own checks and grade (`dr.evaluate` + `dr.grade`, decoder on full and pivot-removed renders), plus how many evaluate calls the model made.

**Cost** (Sonnet 5.5, low effort, prompt caching; my estimates): A = 3 targets x 3 build sets = 9 runs, about $0.05 each, so about $0.45.
B = 1 brief x 4 evaluate sets = 4 runs, about $0.12 each (more turns, images), so about $0.50, plus well under a cent of Haiku for decoding and blind reads.
Cap $1.25 for both. Every run is cached in `runs/cache/shape_*.json` and replays offline."""),
code("""import os
RUN_LIVE = False                        # flip to True to spend
MODEL = os.environ.get("DR_SHAPE_MODEL", "claude-sonnet-5-5")
dr.SPEND["max_usd"] = 1.25
live = RUN_LIVE and bool(os.environ.get("ANTHROPIC_API_KEY"))
T = P["targets"]
TARGETS, BUILD = ["keyhole", "house", "pawn"], list(K.BUILD_SETS)     # list(T) for all six
DESIGN, EVAL = ["K1"], list(K.EVAL_SETS)                               # add "K2", "K3" for more briefs
print(f"A: {len(TARGETS) * len(BUILD)} runs, B: {len(DESIGN) * len(EVAL)} runs on {MODEL}; "
      f"est. ~${0.05 * len(TARGETS) * len(BUILD) + 0.12 * len(DESIGN) * len(EVAL):.2f}; live={live}")
trs = dict(zip(T, dr.render_many([K.build(p).to_scene() for p in T.values()])))
display(HTML("<table><tr>" + "".join(f"<td>{img(r.image(), 90)}<br><b>{n}</b><br>suits: {T[n]['suits']}</td>" for n, r in trs.items()) + "</tr></table>"))"""),
code("""# A. build toolset x copy targets
rows_a, t = [], "<table><tr><th>target</th>" + "".join(f"<th>{s}</th>" for s in BUILD) + "</tr>"
for n in TARGETS:
    cells = [f"{img(trs[n].image(), 80)}<br><b>{n}</b>"]
    for b in BUILD:
        r = K.run_agent("copy", T[n], b, "look", MODEL, live=live)
        if "error" in r:
            cells.append(r["error"]); continue
        out = r["kit"].render(); sc = E.miou(trs[n].vm, out.vm)
        rows_a.append({"target": n, "build": b, "mIoU": round(sc, 3), "build_calls": r["n_build"], "usd": round(r["usd"], 3)})
        cells.append(f"{img(out.image(), 80)}<br>mIoU {sc:.2f}, {r['n_build']} build calls, ${r['usd']:.3f}")
    t += "<tr>" + "".join(f"<td style='vertical-align:top'>{c}</td>" for c in cells) + "</tr>"
display(HTML(t + "</table>"))"""),
code("""# B. evaluate set x design briefs, scored by the bench's own grader
saved = {s["id"]: s for s in json.loads(Path("fixtures/saved_samples.json").read_text(encoding="utf-8"))}
items, t = [], "<table><tr><th>brief</th>" + "".join(f"<th>{e}</th>" for e in EVAL) + "</tr>"
for sid in DESIGN:
    spec = {k: saved[sid][k] for k in ("brief", "concepts", "canvas", "background")}
    cells = [f"<b>{sid}</b><br>{html.escape(spec['brief'])}<br>{spec['concepts']}"]
    for e in EVAL:
        r = K.run_agent("design", spec, "all", e, MODEL, live=live)
        if "error" in r:
            cells.append(r["error"]); continue
        it = K.design_item(sid, spec, r); it.distract = saved[sid].get("distractors", [])
        dr.evaluate([it], live=live); g = dr.grade(it); items.append(it)
        cells.append(f"{img(it.full.image(), 90)}{img(it.abl.image(), 90)}<br>grade: {html.escape(str(g['score']))}<br>"
                     f"{r['n_build']} build / {r['n_eval']} evaluate calls, ${r['usd']:.3f}<br>flags: {', '.join(it.checks['flags']) or 'none'}")
    t += "<tr>" + "".join(f"<td style='vertical-align:top'>{c}</td>" for c in cells) + "</tr>"
display(HTML(t + "</table>"))
print(f"spent this session: ${dr.SPEND['usd']:.3f}")
# dr.write_run(items, "shapekit-evalsets") writes eval-notebook traces if you want to label them"""),
md("""## Where the ideas came from
- Pen vertices with corner/smooth points: Clip Studio Paint polygon and polyline tools; [SketchAgent](https://yael-vinker.github.io/sketch-agent) (fits Béziers through model-placed points).
- Cut-paper booleans: Illustrator Pathfinder, Matisse cut-outs; CSG for program synthesis ([CSGNet](https://arxiv.org/pdf/1712.08290), [LLMs writing CSG](https://arxiv.org/html/2411.15279v2)).
- Spine + width: Blum's medial axis; skeletal strokes.
- Build vs evaluate split: CAD feature trees (edit + replay), Clip Studio object selection, Framed Ink squint/stamp test; Render-in-the-Loop (arXiv 2604.20730) for why numbers may beat pictures.
- Separate build tools per method: hypothesis tested in 9A. Related: construction steps help CAD profiles ([Draw it like Euclid](https://arxiv.org/html/2601.09428v1)); relative turtle moves do not ([TurtleBench](https://arxiv.org/html/2411.00264v2)).
- No code copied from these; geometry is shapely (BSD-3)."""),
]
nb = nbf.v4.new_notebook(cells=cells, metadata={"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}})
nbf.write(nb, "shapekit.ipynb")
print("wrote shapekit.ipynb")
