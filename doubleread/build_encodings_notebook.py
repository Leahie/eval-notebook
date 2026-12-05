"""Builds encodings.ipynb (idea -> encoding -> canvas comparison). Edit cells here, then: python build_encodings_notebook.py"""
import nbformat as nbf

md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
cells = [
md("""# DoubleRead: ways to encode an idea as a composition

How should a model write down *where things go* before pixels exist? This notebook takes one idea and writes it in four encodings,
decodes each to the same 3-value canvas, and compares them on **fidelity** (does the decode match the intended picture),
**cost** (tokens), and **pivot removal** (can we take the shared shape out to test each reading on its own).

| Method | What the model writes | Decoded by |
|---|---|---|
| **SVG layers** (baseline) | current v2 scene JSON: flat SVG paths in canvas pixels, z-ordered | the v2 renderer |
| **Value matrix** | rows of `0/1/2` digits at width 8, 16, 32 or 64 | nearest upscale, smooth (iso-contour) upscale, or vectorized into rectangles -> renderer |
| **Coordinate plane** | circles, rects, polygons, lines on a 0-100 Cartesian plane (y up) | compiled to SVG layers -> renderer |
| **Numbered grid** | the same primitives, but every point is a cell name like `c12r5` (SketchAgent's trick) | cell centres -> SVG layers -> renderer |
| **Shape kit** | construction tool calls: pen vertices (corner/smooth), primitives, spines, cut-paper booleans, mirror (`drshapes.py`, sandboxed in `shapekit.ipynb`) | shapely geometry -> SVG layers -> renderer |

All logic is in `drencode.py` (new) and reuses `drlib.py` (render, pivot removal, stamp, cached Claude calls), so the renderer is the same one the sandbox and review tool use.

**Runs offline.** The sample idea is K1 from `fixtures/saved_samples.json`; the plane and grid versions are hand-written in `fixtures/encodings_k1.json`.
Live calls (section 6) are off unless `ANTHROPIC_API_KEY` is set and you flip `RUN_LIVE`; they are cached and capped."""),
code("""import json, base64, html
from pathlib import Path
from IPython.display import HTML, display
import drlib as dr, drencode as E

def b64(png): return "data:image/png;base64," + base64.b64encode(png).decode()
def img(im_or_render, h=136):
    im = im_or_render.image() if isinstance(im_or_render, dr.Render) else im_or_render
    return f"<img src='{b64(dr.to_png(im))}' style='height:{h}px;image-rendering:pixelated;border:1px solid #ccc'>"
def row(cells): return "<tr>" + "".join(f"<td style='vertical-align:top;padding:4px'>{c}</td>" for c in cells) + "</tr>"

saved = json.loads(Path("fixtures/saved_samples.json").read_text(encoding="utf-8"))
K1 = next(s for s in saved if s["id"] == "K1")
HAND = json.loads(Path("fixtures/encodings_k1.json").read_text(encoding="utf-8"))
W, H = K1["canvas"]["w"], K1["canvas"]["h"]
REF, REF_ABL = dr.render_many([K1, dr.drop_pivot(K1, K1["pivot"])])
display(HTML(f"<b>Brief:</b> {html.escape(K1['brief'])}<br><b>Intention:</b> {html.escape(K1['intention'])}<br>"
             f"<b>Concepts:</b> {K1['concepts']} &nbsp; <b>Pivot:</b> {K1['pivot']}<table>{row([img(REF, 200) + '<br>baseline (SVG layers)', img(REF_ABL, 200) + '<br>pivot removed'])}</table>"))"""),
md("""## 1. Value matrix (0/1/2) at four resolutions

The matrices below are the **best possible** matrix at each width (most common rendered value per cell), so the scores are a ceiling:
a model writing the matrix by hand can only do worse. Each is decoded three ways.
Pivot removal needs a second matrix (`rows_no_pivot`), because a grid of digits has no notion of "this shape": that doubles the tokens and asks the model to imagine what is behind the pivot."""),
code("""WIDTHS, MODES = (8, 16, 32, 64), ("nearest", "smooth", "vector")
MATS = {}
for w in WIDTHS:
    M = E.matrix_from_vm(REF.vm, w)
    MATS[w] = {"canvas": {"w": W, "h": H}, **M, "rows_no_pivot": E.matrix_from_vm(REF_ABL.vm, w)["rows"]}
t = "<table><tr><th>width</th>" + "".join(f"<th>{m}</th>" for m in MODES) + "<th>pivot removed (smooth)</th></tr>"
for w, M in MATS.items():
    cells = [f"<b>{w} x {M['h']}</b><br>~{E.approx_tokens(M)} tokens<br>(incl. no-pivot copy)"]
    for m in MODES:
        f, a = E.decode("matrix", M, m)
        cells.append(img(f, 110) + f"<br>mIoU {E.miou(REF.vm, f.vm):.2f}")
    cells.append(img(E.decode("matrix", M, "smooth")[1], 110) + f"<br>mIoU {E.miou(REF_ABL.vm, E.decode('matrix', M, 'smooth')[1].vm):.2f}")
    t += row(cells)
display(HTML(t + "</table>"))
print("16-wide matrix as a model would write it:"); print("\\n".join(MATS[16]["rows"]))"""),
md("""## 2. Coordinate plane

Shapes are named primitives with ids, so pivot removal is free (drop the ids) and the encoding is about as short as the SVG baseline.
The plane is 100 units wide with y up, a convention models know from maths; the decoder flips it to canvas pixels."""),
code("""P = HAND["plane"]
f, a = E.decode("plane", P)
display(HTML(f"<table>{row([img(f, 200) + f'<br>mIoU {E.miou(REF.vm, f.vm):.3f}', img(a, 200) + f'<br>pivot removed, mIoU {E.miou(REF_ABL.vm, a.vm):.3f}', '<pre>' + html.escape(json.dumps(P['shapes'], indent=0)[:900]) + '</pre>'])}</table>"))"""),
md("""## 3. Numbered grid (SketchAgent-style)

[SketchAgent](https://arxiv.org/abs/2411.17673) (Vinker et al., CVPR 2025) found that models place raw pixel coordinates badly and do better naming cells of a labelled grid.
Here the canvas is 32 columns wide (cells of 10 px); every point is a cell centre, rects cover whole cells. The cost is quantisation:
nothing can sit between cell centres, which is why the head and the door edges shift. Shown with the grid the model would be given."""),
code("""G = HAND["grid"]
f, a = E.decode("grid", G)
display(HTML(f"<table>{row([img(E.grid_overlay(f, scale=2), 272) + f'<br>mIoU {E.miou(REF.vm, f.vm):.3f}', img(a, 200) + f'<br>pivot removed, mIoU {E.miou(REF_ABL.vm, a.vm):.3f}'])}</table>"))
print(json.dumps(G["shapes"], indent=0)[:700])"""),
md("""## 4. Side by side

Same idea, every method: full render, pivot removed, and the 48 px stamp (the squint test DoubleRead's decoder sees).
`mIoU` is mean intersection-over-union over the three values against the baseline render (1.0 = identical)."""),
code("""KIT_K1 = json.loads(Path("fixtures/shapekit_programs.json").read_text(encoding="utf-8"))["k1"]  # see shapekit.ipynb
METHODS = [("SVG layers (baseline)", "svg", K1, None),
           ("matrix 16 (vector)", "matrix", MATS[16], "vector"), ("matrix 32 (smooth)", "matrix", MATS[32], "smooth"),
           ("coordinate plane", "plane", HAND["plane"], None), ("numbered grid 32", "grid", HAND["grid"], None),
           ("shape kit (tool calls)", "kit", KIT_K1, None)]
ROWS = []
t = "<table><tr><th>method</th><th>full</th><th>pivot removed</th><th>stamp</th><th>numbers</th></tr>"
for name, m, enc, mode in METHODS:
    f, a = E.decode(m, enc, mode or "smooth")
    tok = E.approx_tokens({k: enc[k] for k in enc if k not in ("intention", "note", "distractors", "brief", "id")})
    r = {"method": name, "tokens": tok, "mIoU": round(E.miou(REF.vm, f.vm), 3), "mIoU_no_pivot": round(E.miou(REF_ABL.vm, a.vm), 3)}
    ROWS.append(r)
    t += row([f"<b>{name}</b>", img(f, 120), img(a, 120), img(dr.stamp(f), 48), "<br>".join(f"{k}: {v}" for k, v in r.items() if k != 'method')])
display(HTML(t + "</table>"))"""),
code("""import matplotlib.pyplot as plt
pts = [(E.approx_tokens(MATS[w]), E.miou(REF.vm, E.decode("matrix", MATS[w], "smooth")[0].vm)) for w in WIDTHS]
fig, ax = plt.subplots(figsize=(6, 3.2))
ax.plot(*zip(*pts), "o-", color="#888", label="value matrix (ceiling)")
for (x, y), w in zip(pts, WIDTHS): ax.annotate(f"{w}w", (x, y), textcoords="offset points", xytext=(4, -10), fontsize=8)
for r in ROWS:
    if "matrix" not in r["method"]: ax.plot(r["tokens"], r["mIoU"], "s", label=r["method"])
ax.set_xscale("log"); ax.set_xlabel("~tokens to write the composition (log)"); ax.set_ylabel("mIoU vs baseline")
ax.legend(fontsize=8, frameon=False); ax.spines[["top", "right"]].set_visible(False); plt.tight_layout(); plt.show()"""),
md("""## 5. Tradeoffs

| | Spatial reasoning for the model | Fidelity to the plan | Pivot removal | Tokens |
|---|---|---|---|---|
| **SVG layers** | Hardest: raw pixel numbers and path syntax (arcs, curves). Models misplace and mis-size shapes, and errors only show after rendering. | Exact: what it writes is what renders. | Free: drop layers by id. | Low (~120 for K1) |
| **Value matrix** | Easiest to *look* at: the text is a picture, so value balance and big shapes are visible in the reply. But the model must count characters per row, and long rows drift. | Capped by resolution: 16-wide loses the head and the keyhole cut (mIoU ~0.78); 64-wide is ~0.92 but ~1,000 tokens. Smooth decoding helps a little at 32+. | Expensive: needs a second matrix and the model must invent what is behind the pivot. | Grows with w x h (doubled for the pivot copy) |
| **Coordinate plane** | Medium: numbers still, but in friendly units (0-100, y up) and named primitives instead of path grammar. | Near-exact when the numbers are right (0.99 for the hand translation). | Free: ids. | Low (~150) |
| **Shape kit** | Builds shapes the way an illustrator does: a keyhole is circle ∪ trapezoid, negative space is a subtraction, symmetric things are half a profile. Each method can be its own tool, so toolsets can be compared. | Exact when the numbers are right (K1 rebuilt: 1.00). | Free: the pivot is a named piece (here the union of head and body). | ~200 |
| **Numbered grid** | Easiest to place: discrete named cells, which SketchAgent found models use more reliably than pixels; the grid can be drawn on the render the model sees in a revise loop. | Quantised to cell centres (0.81 at 32 columns); fine detail like a keyhole notch needs a finer grid. | Free: ids. | Low (~150) |

**Suggested use in DoubleRead:** keep a coarse **matrix (16 wide)** as the *plan* (it is cheap, reads as a thumbnail, and `drlib.plan_fidelity` already checks it),
and write the *scene* in **plane** or **grid** coordinates rather than raw SVG, because ids keep pivot removal free and the friendlier
units should cut placement errors. Which of plane vs grid wins is an empirical question: section 6 measures it."""),
md("""## 6. Optional: ask a model to write each encoding (live, cached, capped)

Two tasks per method:
- **translate**: give the model the K1 SVG scene and ask for the same picture in the method's format. Scored by mIoU against the baseline, so this measures how well the model *reasons spatially in that format*.
- **compose**: give only the brief and the two concepts. Not scored here; look at the renders.

Cost: one call per method per task. The default model is Sonnet 5.5 at low effort. The cell prints the estimate before spending, and `dr.SPEND["max_usd"]` stops it at the cap.
Every call is cached in `runs/cache/`, so re-running costs nothing."""),
code("""import os
RUN_LIVE = False                       # flip to True to spend
MODEL = os.environ.get("DR_ENC_MODEL", "claude-sonnet-5-5")
TASKS, LIVE_METHODS = ("translate", "compose"), ("svg", "matrix", "plane", "grid")
dr.SPEND["max_usd"] = 0.50
n = len(TASKS) * len(LIVE_METHODS)
print(f"{n} calls to {MODEL}, estimated <= ${E.estimate_usd(n, MODEL):.2f}; key set: {bool(os.environ.get('ANTHROPIC_API_KEY'))}; cap ${dr.SPEND['max_usd']:.2f}")
live = RUN_LIVE and bool(os.environ.get("ANTHROPIC_API_KEY"))
t = "<table><tr><th>task</th><th>method</th><th>full</th><th>pivot removed</th><th>result</th></tr>"
for task in TASKS:
    for m in LIVE_METHODS:
        r = E.ask(m, task, K1, MODEL, w=16, live=live)
        if "enc" not in r:
            t += row([task, m, "", "", r["error"]]); continue
        try:
            f, a = E.decode(m, r["enc"], "smooth")
        except Exception as e:
            t += row([task, m, "", "", f"decode failed: {html.escape(str(e))}"]); continue
        score = f"mIoU {E.miou(REF.vm, f.vm):.2f}" if task == "translate" else ""
        t += row([task, m, img(f, 110), img(a, 110), f"{score}<br>{r['usage']} ${r['usd']:.3f}{' (cached)' if r['cached'] else ''}"])
display(HTML(t + "</table>"))
print(f"spent this session: ${dr.SPEND['usd']:.3f} over {dr.SPEND['calls']} uncached calls")"""),
md("""## References
- SketchAgent: Vinker et al., *Language-Driven Sequential Sketch Generation*, CVPR 2025, [arXiv 2411.17673](https://arxiv.org/abs/2411.17673). Numbered-grid idea only; no code reused.
- Value thumbnails (0/1/2 planning): Marcos Mateu-Mestre, *Framed Ink*.
- Renderer, pivot removal, stamp and caching: `drlib.py` / `vendor/v2_render.js` in this folder."""),
]
nb = nbf.v4.new_notebook(cells=cells, metadata={"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}})
nbf.write(nb, "encodings.ipynb")
print("wrote encodings.ipynb")
