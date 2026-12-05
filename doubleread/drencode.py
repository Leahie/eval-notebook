"""Ways to write a composition down (encode) and turn it back into pixels (decode), for DoubleRead.

Every method ends in the same 0/1/2 value map, so they can be compared pixel for pixel against the
SVG-layer baseline and each other. Scene-like methods decode by compiling to the v2 scene JSON and
rendering with drlib's Node renderer (vendor/v2_render.js), so nothing here re-implements rendering.

Methods
- svg     : baseline, the current v2 scene JSON (flat SVG path layers in canvas pixels).
- matrix  : rows of 0/1/2 digits at a chosen width. Pivot removal needs a second matrix ("rows_no_pivot").
            Decoded three ways: nearest (blocky), smooth (per-value bicubic + argmax, i.e. iso-contours),
            or vector (merge runs into rectangles -> flat layers -> renderer).
- plane   : primitives on a Cartesian plane, 100 units wide, origin bottom-left, y up.
- grid    : SketchAgent-style numbered grid (Vinker et al., CVPR 2025, arXiv 2411.17673): points are cell
            names like "c12r5" (column 12, row 5 from the top, 1-based) at cell centres; rects span cells.
            Idea only, no code copied.
- kit     : a list of shape-kit tool calls (pen / prim / spine / combine / mirror; see drshapes.py).
"""
from __future__ import annotations

import json
import math

import numpy as np
from PIL import Image

import drlib as dr

GRID_COLS = 32  # grid columns; rows follow the canvas aspect

# --------------------------------------------------------------------------- shared metrics


def miou(a: np.ndarray, b: np.ndarray) -> float:
    """Mean IoU over the three values. Plain pixel accuracy is dominated by the background."""
    if a.shape != b.shape:
        return 0.0
    s = [((a == v) & (b == v)).sum() / u for v in range(3) if (u := ((a == v) | (b == v)).sum())]
    return float(np.mean(s))


def approx_tokens(enc) -> int:
    """Rough token count of the compact JSON (about 3.5 characters per token for digits and JSON)."""
    return math.ceil(len(json.dumps(enc, separators=(",", ":"))) / 3.5)

# --------------------------------------------------------------------------- matrix


def matrix_from_vm(vm: np.ndarray, w: int) -> dict:
    """Best possible w-wide matrix for a value map: the most common value in each cell (an upper bound
    on what a model writing this matrix could achieve)."""
    H, W = vm.shape
    h = max(1, round(w * H / W))
    rows = []
    for y in range(h):
        row = ""
        for x in range(w):
            cell = vm[y * H // h:(y + 1) * H // h, x * W // w:(x + 1) * W // w]
            row += str(int(np.bincount(cell.ravel(), minlength=3).argmax()))
        rows.append(row)
    return {"w": w, "h": h, "rows": rows}


def _grid(rows: list[str]) -> np.ndarray:
    w = max(len(r) for r in rows)
    return np.array([[int(c) if c in "012" else 1 for c in r.ljust(w, "1")] for r in rows], np.uint8)


def decode_matrix(rows: list[str], W: int, H: int, mode: str = "nearest") -> dr.Render:
    """nearest: blocky upscale. smooth: upscale each value's 0/1 mask bicubically and take the argmax,
    which traces smooth iso-contours between cells without a vectorizer dependency."""
    g = _grid(rows)
    if mode == "nearest":
        vm = np.asarray(Image.fromarray(g).resize((W, H), Image.NEAREST))
    elif mode == "smooth":
        ch = [np.asarray(Image.fromarray((g == v).astype(np.float32), "F").resize((W, H), Image.BICUBIC)) for v in range(3)]
        vm = np.argmax(np.stack(ch), 0).astype(np.uint8)
    else:
        raise ValueError(mode)
    r = dr.Render(W, H, vm, [])
    r.png = dr.to_png(r.image())
    return r


def matrix_to_scene(rows: list[str], W: int, H: int) -> dict:
    """Vector decode: merge each row's runs of one value into rectangles, one flat layer per value."""
    g = _grid(rows)
    h, w = g.shape
    bg = int(np.bincount(g.ravel(), minlength=3).argmax())
    paths = {v: [] for v in range(3)}
    for y in range(h):
        x = 0
        while x < w:
            v, x0 = g[y, x], x
            while x < w and g[y, x] == v:
                x += 1
            if v != bg:
                X0, X1, Y0, Y1 = x0 * W / w, x * W / w, y * H / h, (y + 1) * H / h
                paths[v].append(f"M{X0:.1f} {Y0:.1f}H{X1:.1f}V{Y1:.1f}H{X0:.1f}Z")
    layers = [{"id": f"v{v}", "kind": "flat", "v": v, "d": "".join(p)} for v, p in paths.items() if p]
    return {"canvas": {"w": W, "h": H}, "background": bg, "layers": layers}

# --------------------------------------------------------------------------- coordinate plane


def _circle(cx, cy, r):
    return f"M{cx - r:.1f} {cy:.1f}A{r:.1f} {r:.1f} 0 1 0 {cx + r:.1f} {cy:.1f}A{r:.1f} {r:.1f} 0 1 0 {cx - r:.1f} {cy:.1f}Z"


def _ellipse(cx, cy, rx, ry):
    return f"M{cx - rx:.1f} {cy:.1f}A{rx:.1f} {ry:.1f} 0 1 0 {cx + rx:.1f} {cy:.1f}A{rx:.1f} {ry:.1f} 0 1 0 {cx - rx:.1f} {cy:.1f}Z"


def _poly(pts):
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + "Z"


def _thick_line(pts, wdt):
    """A polyline of width wdt as one polygon per segment (good enough for 3-value art)."""
    out = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        dx, dy = x1 - x0, y1 - y0
        n = math.hypot(dx, dy) or 1
        ox, oy = -dy / n * wdt / 2, dx / n * wdt / 2
        out.append(_poly([(x0 + ox, y0 + oy), (x1 + ox, y1 + oy), (x1 - ox, y1 - oy), (x0 - ox, y0 - oy)]))
    return "".join(out)


def shapes_to_scene(shapes: list[dict], W: int, H: int, bg: int, to_px, scale: float, meta: dict) -> dict:
    """Compile primitives to v2 flat layers. to_px maps a point to canvas pixels; scale maps a length."""
    layers = []
    for i, s in enumerate(shapes):
        k = s["shape"]
        if k == "circle":
            d = _circle(*to_px(s["c"]), s["r"] * scale)
        elif k == "ellipse":
            d = _ellipse(*to_px(s["c"]), s["rx"] * scale, s["ry"] * scale)
        elif k == "rect":
            (x0, y0), (x1, y1) = to_px(s["a"]), to_px(s["b"])
            d = _poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        elif k == "poly":
            d = _poly([to_px(p) for p in s["pts"]])
        elif k == "line":
            d = _thick_line([to_px(p) for p in s["pts"]], s.get("width", 1) * scale)
        else:
            raise ValueError(f"unknown shape {k!r}")
        layers.append({"id": s.get("id", f"s{i}"), "kind": "flat", "v": int(s["v"]), "d": d, "rule": "nonzero"})
    return {**meta, "canvas": {"w": W, "h": H}, "background": bg, "layers": layers}


def plane_to_scene(enc: dict) -> dict:
    """Plane is 100 units wide, height = 100*H/W, origin bottom-left, y up."""
    W, H = enc["canvas"]["w"], enc["canvas"]["h"]
    k = W / 100
    return shapes_to_scene(enc["shapes"], W, H, enc.get("background", 0), lambda p: (p[0] * k, H - p[1] * k), k,
                           _meta(enc))

# --------------------------------------------------------------------------- numbered grid


def grid_dims(W: int, H: int, cols: int = GRID_COLS) -> tuple[int, int]:
    return cols, max(1, round(cols * H / W))


def _cell(name: str) -> tuple[int, int]:
    c, r = name.lower().lstrip("c").split("r")
    return int(c), int(r)


def grid_to_scene(enc: dict) -> dict:
    """Points = cell centres. A rect spans whole cells from "a" to "b" inclusive. Radii and widths are in cells."""
    W, H = enc["canvas"]["w"], enc["canvas"]["h"]
    cols, rows = grid_dims(W, H, enc.get("cols", GRID_COLS))
    cw, rh = W / cols, H / rows
    centre = lambda n: ((_cell(n)[0] - 0.5) * cw, (_cell(n)[1] - 0.5) * rh)
    shapes = []
    for s in enc["shapes"]:
        s = dict(s)
        if s["shape"] == "rect":  # convert cell span to plane-free pixel corners
            (c0, r0), (c1, r1) = _cell(s["a"]), _cell(s["b"])
            s["a"], s["b"] = ((min(c0, c1) - 1) * cw, (min(r0, r1) - 1) * rh), (max(c0, c1) * cw, max(r0, r1) * rh)
        for key in ("c",):
            if key in s:
                s[key] = centre(s[key])
        if "pts" in s:
            s["pts"] = [centre(p) for p in s["pts"]]
        shapes.append(s)
    return shapes_to_scene(shapes, W, H, enc.get("background", 0), lambda p: p, cw, _meta(enc))


def grid_overlay(r: dr.Render, cols: int = GRID_COLS, scale: int = 2) -> Image.Image:
    """The labelled grid a model would be shown (or imagine) when placing by cell."""
    from PIL import ImageDraw
    cols, rows = grid_dims(r.W, r.H, cols)
    im = r.image(scale).convert("RGB")
    d = ImageDraw.Draw(im)
    for c in range(cols + 1):
        x = c * r.W / cols * scale
        d.line([(x, 0), (x, im.height)], fill=(220, 60, 60), width=1)
    for q in range(rows + 1):
        y = q * r.H / rows * scale
        d.line([(0, y), (im.width, y)], fill=(220, 60, 60), width=1)
    for c in range(0, cols, 4):
        d.text((c * r.W / cols * scale + 2, 1), f"c{c + 1}", fill=(255, 80, 80))
    for q in range(0, rows, 3):
        d.text((1, q * r.H / rows * scale + 2), f"r{q + 1}", fill=(255, 80, 80))
    return im

# --------------------------------------------------------------------------- one entry point


def _meta(enc: dict) -> dict:
    return {k: enc[k] for k in ("intention", "concepts", "pivot") if k in enc}


def kit_to_scene(enc: dict) -> dict:
    import drshapes  # optional: needs shapely
    return drshapes.program_scene(enc)


SCENE = {"svg": lambda e: e, "plane": plane_to_scene, "grid": grid_to_scene, "kit": kit_to_scene}


def decode(method: str, enc: dict, mode: str = "smooth") -> tuple[dr.Render, dr.Render]:
    """Return (full render, pivot-removed render) for any method. W, H come from enc["canvas"]."""
    W, H = enc["canvas"]["w"], enc["canvas"]["h"]
    if method == "matrix":
        if mode == "vector":
            scenes = [matrix_to_scene(enc["rows"], W, H), matrix_to_scene(enc.get("rows_no_pivot", enc["rows"]), W, H)]
            return tuple(dr.render_many(scenes))
        return decode_matrix(enc["rows"], W, H, mode), decode_matrix(enc.get("rows_no_pivot", enc["rows"]), W, H, mode)
    scene = SCENE[method](enc)
    return tuple(dr.render_many([scene, dr.drop_pivot(scene, enc.get("pivot", []))]))

# --------------------------------------------------------------------------- optional live calls

FORMAT = {
    "matrix": """Write the poster as a value matrix: "rows" = {h} strings of exactly {w} digits (0 dark, 1 mid, 2 light), top row first.
Also write "rows_no_pivot": the same matrix with the pivot shape removed (what is behind it).
Reply only with JSON: {{"canvas":{{"w":{W},"h":{H}}},"w":{w},"h":{h},"pivot":["pivot"],"rows":[...],"rows_no_pivot":[...]}}""",
    "plane": """Write the poster as shapes on a coordinate plane: x from 0 (left) to 100 (right), y from 0 (bottom) to {ph:.1f} (top), y up.
Shapes, painted in order (later on top), each with "id" and "v" (0 dark, 1 mid, 2 light):
 {{"shape":"circle","c":[x,y],"r":r}} | {{"shape":"ellipse","c":[x,y],"rx":rx,"ry":ry}} | {{"shape":"rect","a":[x,y],"b":[x,y]}} |
 {{"shape":"poly","pts":[[x,y],...]}} | {{"shape":"line","pts":[[x,y],...],"width":w}}
Reply only with JSON: {{"canvas":{{"w":{W},"h":{H}}},"background":0|1|2,"pivot":["ids"],"shapes":[...]}}""",
    "grid": """Write the poster on a numbered grid of {cols} columns x {rows} rows of cells. Name a cell "c<col>r<row>": c1r1 is top-left, c{cols}r{rows} bottom-right.
Points are cell centres. Shapes, painted in order (later on top), each with "id" and "v" (0 dark, 1 mid, 2 light):
 {{"shape":"circle","c":"c5r3","r":cells}} | {{"shape":"ellipse","c":"c5r3","rx":cells,"ry":cells}} | {{"shape":"rect","a":"c2r2","b":"c6r9"}} (covers those cells) |
 {{"shape":"poly","pts":["c1r1",...]}} | {{"shape":"line","pts":["c1r1",...],"width":cells}}
Reply only with JSON: {{"canvas":{{"w":{W},"h":{H}}},"background":0|1|2,"pivot":["ids"],"shapes":[...]}}""",
    "svg": dr._V2_FORMAT,
}

TRANSLATE = """Here is a three-value poster as SVG-path scene JSON (canvas pixels, y down):
{scene}
Re-express exactly the same picture in another format, keeping every shape where it is. Keep the pivot ({pivot}) as its own shape(s).
{fmt}"""

COMPOSE = dr._V2_HEAD + "Concepts: {a} and {b}.\n{fmt}"


def format_text(method: str, W: int, H: int, w: int = 16) -> str:
    if method == "svg":
        return FORMAT["svg"]  # verbatim v2 format; it has literal braces
    cols, rows = grid_dims(W, H)
    return FORMAT[method].format(W=W, H=H, w=w, h=max(1, round(w * H / W)), ph=100 * H / W, cols=cols, rows=rows)


def ask(method: str, task: str, ref: dict, model: str, *, w: int = 16, effort: str = "low", live: bool = True) -> dict:
    """Ask a model to write `ref` (a v2 scene) in `method`'s format: task "translate" (same picture, measurable)
    or "compose" (same brief and concepts, free composition). Cached via drlib; returns parsed enc or error."""
    W, H = ref["canvas"]["w"], ref["canvas"]["h"]
    fmt = format_text(method, W, H, w)
    if task == "translate":
        scene = {k: ref[k] for k in ("canvas", "background", "layers")}
        prompt = TRANSLATE.format(scene=json.dumps(scene), pivot=", ".join(ref["pivot"]), fmt=fmt)
    else:
        prompt = COMPOSE.replace("{brief}", ref["brief"]).format(a=ref["concepts"][0], b=ref["concepts"][1], fmt=fmt)
    res = dr.cached_call(model, prompt, effort=effort, max_tokens=12000, live=live)
    if res is None:
        return {"error": "offline and not cached"}
    enc, err = dr.parse_json(res["text"])
    if err:
        return {"error": err, "usage": res["usage"]}
    enc.setdefault("canvas", {"w": W, "h": H})
    return {"enc": enc, "usage": res["usage"], "cached": res["cached"], "usd": dr.usd(model, res["usage"])}


def estimate_usd(n_calls: int, model: str, tok_in: int = 1200, tok_out: int = 2500) -> float:
    """Upper-ish estimate per call at low effort (thinking bills as output)."""
    return n_calls * dr.usd(model, {"in": tok_in, "out": tok_out})
