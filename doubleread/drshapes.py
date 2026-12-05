"""Shape kit: DoubleRead shapes built like an illustrator would, with BUILD tools separate from EVALUATE tools.

BUILD tools change the canvas. Each construction method is its own tool:
- pen      : click vertices in order, each corner [x,y] or smooth [x,y,"s"] (Clip Studio polygon/polyline,
             Illustrator pen). `round` fillets corners; `mirror_x` draws half a profile.
- prim     : rect, ellipse, n-gon / star, thick line (Clip Studio figure tools).
- spine    : centre line with a width per point, inflated (medial axis / skeletal strokes): flames, limbs.
- combine  : cut-paper booleans union / subtract / intersect / xor (Matisse cut-outs, Illustrator Pathfinder).
- mirror   : reflect a piece, optionally union (symmetry ruler).
- edit     : change any earlier call's arguments (move vertex 3, change a radius). The canvas is a history of
             calls that is replayed, like a CAD feature tree, so pieces built from the edited one update too.
- paint, delete : value and stacking order; remove a piece's call.
EVALUATE tools never change the canvas (like Clip Studio's object selection and a designer's squint test):
- look        : the render with a labelled pixel grid.
- select      : what is at a point / a piece's outline highlighted, its call with numbered vertices.
- contrast    : for each painted piece, how much of its outline is visible (value differs across the edge).
- stamp       : the whole poster, or one piece's silhouette, at 48 px, and how much survives.
- pivot_test  : render with the pivot removed and the pivot alone, and how much it changes.
- composition : drlib.analyze numbers (masses, hot spot on the pivot?, balance, value share).
- blind_read  : a fresh model with no context says what it sees (a paid call; the only judge of "reads as").
Separating them lets you test conditions: build only, build + look, build + measure, build + measure + blind.
Geometry is shapely (BSD-3, Windows ARM64 wheels); rendering, analysis and caching reuse drlib.
"""
from __future__ import annotations

import json
import math

import numpy as np
from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import unary_union

import drlib as dr

SEG = 16  # samples per curved segment

# --------------------------------------------------------------------------- geometry helpers


def _hermite(p0, p1, m0, m1, n=SEG):
    t = np.linspace(0, 1, n, endpoint=False)[:, None]
    h00, h10, h01, h11 = 2 * t**3 - 3 * t**2 + 1, t**3 - 2 * t**2 + t, -2 * t**3 + 3 * t**2, t**3 - t**2
    return h00 * p0 + h10 * m0 + h01 * p1 + h11 * m1


def curve_through(pts: list, smooth: list[bool], closed: bool = True, tension: float = 0.5) -> np.ndarray:
    """Cubic Hermite through the points: tangent (next - prev) * tension at smooth points, zero at corners
    (so corner-to-corner segments are straight lines)."""
    P = np.asarray(pts, float)
    n = len(P)
    M = np.zeros_like(P)
    for i in range(n):
        if smooth[i]:
            a, b = P[(i - 1) % n], P[(i + 1) % n]
            if not closed and i in (0, n - 1):
                a, b = (P[i], P[1]) if i == 0 else (P[n - 2], P[i])
            M[i] = (b - a) * tension * (2 if not closed and i in (0, n - 1) else 1)
    segs = n if closed else n - 1
    out = [_hermite(P[i], P[(i + 1) % n], M[i], M[(i + 1) % n]) for i in range(segs)]
    if not closed:
        out.append(P[-1:])
    return np.vstack(out)


def _valid(g):
    g = g if g.is_valid else g.buffer(0)
    return g


def geom_to_path(g) -> str:
    """Polygon / MultiPolygon -> SVG path with holes (render with evenodd)."""
    polys = [g] if isinstance(g, Polygon) else [p for p in getattr(g, "geoms", []) if isinstance(p, Polygon)]
    out = []
    for p in polys:
        for ring in [p.exterior, *p.interiors]:
            c = list(ring.coords)[:-1]
            if len(c) >= 3:
                out.append("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in c) + "Z")
    return "".join(out)

# --------------------------------------------------------------------------- the kit

CREATORS = {"pen", "prim", "spine", "combine", "mirror"}
BUILD_TOOLS = CREATORS | {"transform", "edit", "paint", "delete"}


class Kit:
    """A canvas whose state is a replayable history of build calls. Every tool returns text (what a model sees)."""

    def __init__(self, w: int = 320, h: int = 180, background: int = 1):
        self.W, self.H, self.background = int(w), int(h), int(background)
        self.history: list[dict] = []     # successful build calls, replayed by edit/delete
        self.calls: list[dict] = []       # every call made, build and evaluate, for traces
        self._reset()

    def _reset(self):
        self.pieces: dict[str, object] = {}
        self.paint: list[tuple[str, int]] = []   # paint order: (piece id, value)

    # ---- bookkeeping
    def _put(self, id: str, g, v=None) -> str:
        g = _valid(g)
        self.pieces[id] = g
        self.paint = [(i, val) for i, val in self.paint if i != id]
        if v is not None:
            self.paint.append((id, int(v)))
        return self.report(id)

    def value_of(self, id: str):
        return next((v for i, v in self.paint if i == id), None)

    def report(self, id: str) -> str:
        g = self.pieces[id]
        if g.is_empty:
            return f"{id}: EMPTY (nothing left after this operation)"
        x0, y0, x1, y1 = g.bounds
        parts = len(getattr(g, "geoms", [g]))
        holes = sum(len(p.interiors) for p in getattr(g, "geoms", [g]) if isinstance(p, Polygon))
        off = "" if g.intersects(Polygon([(0, 0), (self.W, 0), (self.W, self.H), (0, self.H)])) else " OFF-CANVAS"
        v = self.value_of(id)
        return (f"{id}: x {x0:.0f}-{x1:.0f}, y {y0:.0f}-{y1:.0f}, area {g.area / (self.W * self.H):.1%} of frame, "
                f"{parts} part(s), {holes} hole(s), {'painted v%d' % v if v is not None else 'not painted'}{off}")

    def _get(self, id: str):
        if id not in self.pieces:
            raise KeyError(f"no piece named {id!r}; existing: {sorted(self.pieces)}")
        return self.pieces[id]

    # ---- construction tools
    def pen(self, id: str, points: list, v=None, round: float = 0, mirror_x: float | None = None) -> str:
        pts = [(float(p[0]), float(p[1])) for p in points]
        sm = [len(p) > 2 and str(p[2]).lower().startswith("s") for p in points]
        if mirror_x is not None:
            back = [(2 * mirror_x - x, y) for x, y in reversed(pts)]
            pts, sm = pts + back, sm + list(reversed(sm))
        if len(pts) < 3:
            raise ValueError("pen needs at least 3 points")
        g = _valid(Polygon(curve_through(pts, sm, closed=True)) if any(sm) else Polygon(pts))
        if round:
            g = g.buffer(-round, join_style="round").buffer(2 * round, join_style="round").buffer(-round, join_style="round")
        return self._put(id, g, v)

    def prim(self, id: str, kind: str, v=None, x: float = 0, y: float = 0, w: float = 10, h: float = 10,
             n: int = 5, inner: float | None = None, rotate: float = 0, round: float = 0,
             points: list | None = None, width: float = 2) -> str:
        if kind == "rect":
            g = Polygon([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])
        elif kind == "ellipse":
            g = affinity.scale(Point(x, y).buffer(1, quad_segs=32), w / 2, h / 2)
        elif kind == "ngon":
            k = 2 * n if inner else n
            rs = [w / 2 if i % 2 == 0 or not inner else w / 2 * inner for i in range(k)]
            g = Polygon([(x + r * math.sin(2 * math.pi * i / k), y - r * math.cos(2 * math.pi * i / k)) for i, r in enumerate(rs)])
        elif kind == "line":
            g = LineString(points).buffer(width / 2, cap_style="flat", join_style="mitre")
        else:
            raise ValueError(f"unknown kind {kind!r}")
        if round:
            g = g.buffer(-round, join_style="round").buffer(round, join_style="round")
        if rotate:
            g = affinity.rotate(g, rotate, origin="centroid")
        return self._put(id, g, v)

    def spine(self, id: str, points: list, v=None, smooth: bool = True, width: float = 6) -> str:
        # points are [x, y, w]; a point given as [x, y] takes `width` (models often drop w, which used to crash)
        rows = [list(p)[:3] + [width] * (3 - len(list(p)[:3])) for p in points]
        if len(rows) < 2 or any(len(r) != 3 for r in rows):
            raise ValueError("spine needs at least 2 points, each [x, y] or [x, y, w]")
        P = np.asarray(rows, float)
        if smooth and len(P) > 2:
            xy = curve_through(P[:, :2], [True] * len(P), closed=False)
            wd = np.interp(np.linspace(0, len(P) - 1, len(xy)), np.arange(len(P)), P[:, 2])
            P = np.column_stack([xy, wd])
        discs = [Point(x, y).buffer(max(wd, 0.5) / 2, quad_segs=12) for x, y, wd in P]
        g = unary_union([unary_union([a, b]).convex_hull for a, b in zip(discs, discs[1:])] or discs)
        return self._put(id, g, v)

    def combine(self, id: str, op: str, pieces: list[str], v=None, keep: bool = False) -> str:
        gs = [self._get(p) for p in pieces]
        if op == "union":
            g = unary_union(gs)
        elif op == "subtract":
            g = gs[0].difference(unary_union(gs[1:]))
        elif op in ("intersect", "xor"):
            g = gs[0]
            for o in gs[1:]:
                g = g.intersection(o) if op == "intersect" else g.symmetric_difference(o)
        else:
            raise ValueError(f"unknown op {op!r}")
        v = self.value_of(pieces[0]) if v is None else v
        if not keep:
            self.paint = [(i, val) for i, val in self.paint if i not in pieces]
        if not isinstance(g, (Polygon, MultiPolygon)):
            g = MultiPolygon([p for p in getattr(g, "geoms", []) if isinstance(p, Polygon)])
        return self._put(id, g, v)

    def mirror(self, id: str, source: str, x: float | None = None, y: float | None = None, union: bool = True, v=None) -> str:
        g = self._get(source)
        m = affinity.scale(g, -1, 1, origin=(x, 0)) if x is not None else affinity.scale(g, 1, -1, origin=(0, y))
        v = self.value_of(source) if v is None else v
        if union:
            self.paint = [(i, val) for i, val in self.paint if i != source]
            m = unary_union([g, m])
        return self._put(id, m, v)

    def transform(self, id: str, dx: float = 0, dy: float = 0, rotate: float = 0, scale: float = 1) -> str:
        g = affinity.rotate(affinity.scale(self._get(id), scale, scale, origin="centroid"), rotate, origin="centroid")
        self.pieces[id] = _valid(affinity.translate(g, dx, dy))
        return self.report(id)

    def paint_piece(self, id: str, v: int) -> str:
        self._get(id)
        self.paint = [(i, val) for i, val in self.paint if i != id] + ([(id, int(v))] if v >= 0 else [])
        return self.report(id)

    # ---- history edits (replay, like a CAD feature tree)
    def _creator(self, id: str) -> int:
        idx = [n for n, c in enumerate(self.history) if c["tool"] in CREATORS and c.get("id") == id]
        if not idx:
            raise KeyError(f"no build call made {id!r}")
        return idx[-1]

    def _replay(self) -> list[str]:
        """Rebuild from history; calls that now fail (e.g. use a deleted piece) are dropped and reported."""
        hist, self.history, dropped = self.history, [], []
        self._reset()
        for c in hist:
            r = self._run(c)
            (dropped.append(f"dropped {c['tool']} {c.get('id')}: {r}") if r.startswith("ERROR") else self.history.append(c))
        return dropped

    def edit(self, id: str, set: dict | None = None, vertex: dict | None = None) -> str:
        """set: new arguments for the call that made `id`. vertex: {"i": index, "to": [x,y] or [x,y,"s"]}, or
        {"i": index, "insert": [x,y]} (insert before i), or {"i": index, "remove": true}, for pen/spine/line points."""
        n = self._creator(id)
        c = json.loads(json.dumps(self.history[n]))
        c.update({k: val for k, val in (set or {}).items() if k not in ("tool", "id")})
        if vertex:
            if "points" not in c:
                return f"ERROR in edit: {id} was not made from points; use set instead of vertex. Nothing changed."
            pts, i = c["points"], int(vertex["i"])
            hi = len(pts) if "insert" in vertex else len(pts) - 1
            if not 0 <= i <= hi:
                return f"ERROR in edit: vertex i={i} out of range 0..{hi} for {id}; use select to see vertex numbers. Nothing changed."
            if vertex.get("remove"):
                pts.pop(i)
            elif "insert" in vertex:
                pts.insert(i, vertex["insert"])
            else:
                pts[i] = vertex["to"]
        old = self.history[n]
        self.history[n] = c
        dropped = self._replay()
        if id not in self.pieces:   # the edit broke it: undo
            self.history[n] = old
            self._replay()
            return f"ERROR in edit: the edited call failed; nothing changed. {dropped}"
        return "\n".join([self.report(id), *dropped])

    def delete(self, id: str) -> str:
        self.history.pop(self._creator(id))
        dropped = self._replay()
        return "\n".join([f"deleted {id}", *dropped])

    # ---- dispatch
    def _run(self, c: dict) -> str:
        args = {k: v for k, v in c.items() if k != "tool"}
        fn = {"pen": self.pen, "prim": self.prim, "spine": self.spine, "combine": self.combine,
              "mirror": self.mirror, "transform": self.transform, "paint": self.paint_piece}[c["tool"]]
        try:
            return fn(**args)
        except Exception as e:  # the model sees the error and can retry
            return f"ERROR in {c['tool']}: {e}"

    def call(self, name: str, args: dict, evaluator: "Evaluator | None" = None):
        """Run one tool. Build calls change state; evaluate calls return text or [image, text] blocks."""
        c = {"tool": name, **args}
        self.calls.append(c)
        if name in ("edit", "delete"):
            try:
                return self.edit(**args) if name == "edit" else self.delete(**args)
            except Exception as e:
                return f"ERROR in {name}: {e}"
        if name in BUILD_TOOLS:
            r = self._run(c)
            if not r.startswith("ERROR"):
                self.history.append(c)
            return r
        return (evaluator or Evaluator(self)).run(name, args)

    # ---- output
    def to_scene(self, pivot: list[str] | None = None, **meta) -> dict:
        layers = [{"id": i, "kind": "flat", "v": v, "d": geom_to_path(self.pieces[i]), "rule": "evenodd"}
                  for i, v in self.paint if not self.pieces[i].is_empty]
        return {**meta, "pivot": pivot or [], "canvas": {"w": self.W, "h": self.H}, "background": self.background, "layers": layers}

    def render(self, pivot: list[str] | None = None) -> dr.Render:
        return dr.render_many([self.to_scene(pivot)])[0]


def build(program: dict) -> Kit:
    """Replay a saved program: {"canvas":{"w","h"}, "background", "calls":[{"tool":..., ...args}]}."""
    k = Kit(program["canvas"]["w"], program["canvas"]["h"], program.get("background", 1))
    for c in program["calls"]:
        r = k.call(c["tool"], {a: b for a, b in c.items() if a != "tool"})
        if isinstance(r, str) and r.startswith("ERROR"):
            raise ValueError(r)
    return k


def program_scene(program: dict) -> dict:
    """For drencode: a kit program -> v2 scene (keeps pivot / concepts)."""
    meta = {kk: program[kk] for kk in ("intention", "concepts") if kk in program}
    return build(program).to_scene(program.get("pivot", []), **meta)

# --------------------------------------------------------------------------- evaluate tools (read-only)


def _img_block(im) -> dict:
    import base64
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                        "data": base64.standard_b64encode(dr.to_png(im)).decode()}}


def _shift_any(m: np.ndarray) -> np.ndarray:
    """4-neighbour dilation of a boolean mask."""
    d = m.copy()
    d[1:] |= m[:-1]; d[:-1] |= m[1:]; d[:, 1:] |= m[:, :-1]; d[:, :-1] |= m[:, 1:]
    return d


class Evaluator:
    """Read-only checks on a Kit. Nothing here changes the canvas. `pivot` is what the model says the pivot is."""

    def __init__(self, kit: Kit, pivot: list[str] | None = None, budget: dict | None = None, blind_model: str | None = None,
                 live: bool = False):
        self.k, self.pivot, self.live = kit, pivot or [], live
        self.budget = budget or {"look": 4, "blind_read": 2}
        self.used = {t: 0 for t in self.budget}
        self.blind_model = blind_model or dr.DECODER

    def run(self, name: str, args: dict):
        if name in self.budget:
            self.used[name] += 1
            if self.used[name] > self.budget[name]:
                return f"No {name} calls left."
        fn = getattr(self, "t_" + name, None)
        if fn is None:
            return f"ERROR: unknown tool {name}"
        try:
            return fn(**args)
        except Exception as e:
            return f"ERROR in {name}: {e}"

    def _mask(self, id: str) -> np.ndarray:
        """Exact raster of one piece (rendered alone through the same renderer)."""
        g = self.k._get(id)
        s = {"canvas": {"w": self.k.W, "h": self.k.H}, "background": 2,
             "layers": [{"id": id, "kind": "flat", "v": 0, "d": geom_to_path(g), "rule": "evenodd"}]}
        return dr.render_many([s])[0].vm == 0

    def t_look(self):
        r = self.k.render(self.pivot)
        return [_img_block(dr.grid_view(r, 2)), {"type": "text", "text": "Pieces: " + "; ".join(self.k.report(i) for i in self.k.pieces)}]

    def t_select(self, id: str | None = None, at: list | None = None):
        """Like a selection tool: pick a piece by id, or the top painted piece under a point."""
        if id is None:
            if at is None:
                return "Give id or at=[x,y]."
            p = Point(*at)
            hit = [i for i, _ in reversed(self.k.paint) if self.k.pieces[i].covers(p)]
            if not hit:
                return f"Nothing painted at {at}; you see the background (v{self.k.background})."
            id = hit[0]
        r = self.k.render()
        im = r.image(2).convert("RGB")
        m = self._mask(id)
        edge = _shift_any(m) & ~m
        a = np.asarray(im).copy()
        big = np.kron(edge, np.ones((2, 2), bool))
        a[big] = (230, 40, 40)
        from PIL import Image as _I
        made = self.k.history[self.k._creator(id)] if any(c.get("id") == id and c["tool"] in CREATORS for c in self.k.history) else None
        pts = made.get("points") if made else None
        numbered = "" if not pts else "\nVertices: " + ", ".join(f"{n}:{p}" for n, p in enumerate(pts))
        return [_img_block(_I.fromarray(a)), {"type": "text", "text": f"Selected {self.k.report(id)}\nMade by: {json.dumps(made)}{numbered}"}]

    def t_contrast(self, id: str | None = None):
        """For each painted piece: share of its outline where the value differs across the edge (visible edge).
        A piece drawn in the same value as what is behind it has a lost edge and does not exist for the viewer."""
        vm = self.k.render().vm
        out = []
        for i, v in self.k.paint:
            if id and i != id:
                continue
            m = self._mask(i)
            ring = _shift_any(m) & ~m        # pixels just outside the piece
            vis = m & (vm == v)              # where the piece is the top-most visible thing
            if not vis.any():
                out.append(f"{i} (v{v}): NOT VISIBLE (covered by later pieces)")
                continue
            edge_out = ring & _shift_any(vis)
            if not edge_out.any():
                out.append(f"{i} (v{v}): no outline on canvas")
                continue
            behind = np.bincount(vm[edge_out], minlength=3) / edge_out.sum()
            seen = 1 - behind[v]
            out.append(f"{i} (v{v}): {seen:.0%} of its outline is visible; around it is "
                       f"{', '.join(f'v{k} {b:.0%}' for k, b in enumerate(behind) if b > 0.02)}"
                       + (" -> LOST EDGES, change its value or what is behind it" if seen < 0.6 else ""))
        return "\n".join(out) or "Nothing painted."

    def t_stamp(self, id: str | None = None, side: int = 48):
        """Squint test. Whole poster, or one piece's silhouette, shrunk to `side` px: how much shape survives."""
        if id:
            m = self._mask(id)
            from PIL import Image as _I
            small = _I.fromarray(m.astype(np.uint8) * 255).resize((max(1, side * self.k.W // max(self.k.W, self.k.H)),
                                                                   max(1, side * self.k.H // max(self.k.W, self.k.H))), _I.BOX)
            back = np.asarray(small.resize((self.k.W, self.k.H), _I.BILINEAR)) > 127
            iou = (back & m).sum() / max(1, (back | m).sum())
            return [_img_block(small.resize((small.width * 3, small.height * 3), _I.NEAREST)),
                    {"type": "text", "text": f"{id} silhouette at {side} px keeps {iou:.0%} of its shape (thin parts under ~{max(self.k.W, self.k.H) / side:.0f} px vanish)."}]
        r = self.k.render(self.pivot)
        st = dr.stamp(r, side)
        return [_img_block(st.resize((st.width * 3, st.height * 3))), {"type": "text", "text": f"Whole poster at {side} px (shown 3x)."}]

    def t_pivot_test(self, pivot: list[str] | None = None):
        pv = pivot or self.pivot
        if not pv:
            return "Name the pivot piece ids."
        s = self.k.to_scene(pv)
        full, abl = dr.render_many([s, dr.drop_pivot(s, pv)])
        changed = float((full.vm != abl.vm).mean())
        return [_img_block(dr.look_sheet(full, abl)),
                {"type": "text", "text": f"Left: full with grid; middle: pivot {pv} removed; right: 48 px stamp. Removing the pivot changes {changed:.1%} of the frame."
                                         + (" That is tiny: the pivot may not carry a reading." if changed < 0.01 else "")}]

    def t_composition(self):
        s = self.k.to_scene(self.pivot)
        a = dr.analyze(s, dr.render_many([s])[0])
        a.pop("path_cmds", None)
        return json.dumps(a)

    def t_blind_read(self, side: int | None = None):
        """A fresh model that knows nothing says what it sees. Costs a cheap call; cached."""
        r = self.k.render(self.pivot)
        im = dr.stamp(r, side) if side else r.image()
        res = dr.cached_call(self.blind_model, dr.FIRST_LOOK.replace("Look at the left panel only. ", ""), dr.to_png(im),
                             effort="low", max_tokens=2000, live=self.live)
        if res is None:
            return "Blind read unavailable (offline)."
        j, err = dr.parse_json(res["text"])
        return f"A stranger sees: {(j or {}).get('first_look', res['text'][:200])}"

# --------------------------------------------------------------------------- Claude tool definitions + conditions

_V = {"type": "integer", "enum": [0, 1, 2], "description": "paint with this value now (0 dark, 1 mid, 2 light); omit to keep it as an unpainted construction piece"}
_XY = {"type": "array", "items": {"type": "number"}}
_obj = lambda props, req: {"type": "object", "properties": props, "required": req}
TOOLS = {
    # ---- build
    "pen": {"name": "pen", "description": "BUILD. Closed shape through vertices in order (canvas px, y down). [x,y] = sharp corner, [x,y,\"s\"] = smooth point the outline curves through. round = corner fillet radius. mirror_x: the points are half of a symmetric shape, mirrored across x=mirror_x.",
            "input_schema": _obj({"id": {"type": "string"}, "points": {"type": "array", "items": {"type": "array"}}, "v": _V, "round": {"type": "number"}, "mirror_x": {"type": "number"}}, ["id", "points"])},
    "prim": {"name": "prim", "description": "BUILD. Primitive: rect (x,y = top-left, w,h), ellipse (x,y = centre, w,h = diameters), ngon (x,y = centre, w = diameter, n sides, inner 0-1 makes a star), line (points, width). Optional rotate (deg), round (corner radius).",
             "input_schema": _obj({"id": {"type": "string"}, "kind": {"type": "string", "enum": ["rect", "ellipse", "ngon", "line"]}, "v": _V,
                                   "x": {"type": "number"}, "y": {"type": "number"}, "w": {"type": "number"}, "h": {"type": "number"}, "n": {"type": "integer"},
                                   "inner": {"type": "number"}, "rotate": {"type": "number"}, "round": {"type": "number"},
                                   "points": {"type": "array", "items": _XY}, "width": {"type": "number"}}, ["id", "kind"])},
    "spine": {"name": "spine", "description": "BUILD. Tapered stroke: centre line through points [x,y,width] (a point given as [x,y] uses `width`, default 6), smoothed and inflated. For flames, limbs, stems, smoke.",
              "input_schema": _obj({"id": {"type": "string"}, "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}}, "v": _V, "smooth": {"type": "boolean"}, "width": {"type": "number"}}, ["id", "points"])},
    "combine": {"name": "combine", "description": "BUILD. Cut-paper boolean: union, subtract (first minus the rest), intersect, xor. Inputs lose their paint unless keep=true; the result is painted with v (default: first input's value).",
                "input_schema": _obj({"id": {"type": "string"}, "op": {"type": "string", "enum": ["union", "subtract", "intersect", "xor"]},
                                      "pieces": {"type": "array", "items": {"type": "string"}}, "v": _V, "keep": {"type": "boolean"}}, ["id", "op", "pieces"])},
    "mirror": {"name": "mirror", "description": "BUILD. Mirror a piece across x=... or y=...; union=true (default) joins it with the original.",
               "input_schema": _obj({"id": {"type": "string"}, "source": {"type": "string"}, "x": {"type": "number"}, "y": {"type": "number"}, "union": {"type": "boolean"}, "v": _V}, ["id", "source"])},
    "transform": {"name": "transform", "description": "BUILD. Move (dx,dy), rotate (deg about centre), scale a piece.",
                  "input_schema": _obj({"id": {"type": "string"}, "dx": {"type": "number"}, "dy": {"type": "number"}, "rotate": {"type": "number"}, "scale": {"type": "number"}}, ["id"])},
    "edit": {"name": "edit", "description": "BUILD. Change the call that made a piece and rebuild everything after it (pieces combined from it update too). set = new arguments; vertex = {i, to:[x,y(,\"s\")]} or {i, insert:[x,y]} or {i, remove:true}. Use select to see vertex numbers.",
             "input_schema": _obj({"id": {"type": "string"}, "set": {"type": "object"}, "vertex": {"type": "object"}}, ["id"])},
    "paint": {"name": "paint", "description": "BUILD. Paint a piece on top of everything with value v (0,1,2), or v=-1 to hide it.",
              "input_schema": _obj({"id": {"type": "string"}, "v": {"type": "integer"}}, ["id", "v"])},
    "delete": {"name": "delete", "description": "BUILD. Remove the call that made a piece (pieces built from it are dropped too).",
               "input_schema": _obj({"id": {"type": "string"}}, ["id"])},
    # ---- evaluate (read-only)
    "look": {"name": "look", "description": "EVALUATE. See the render with a labelled pixel grid. Limited uses.", "input_schema": _obj({}, [])},
    "select": {"name": "select", "description": "EVALUATE. Select a piece by id, or the top piece at=[x,y]: outline highlighted in red, its bounds, and the call that made it with numbered vertices (for edit).",
               "input_schema": _obj({"id": {"type": "string"}, "at": _XY}, [])},
    "contrast": {"name": "contrast", "description": "EVALUATE. For each painted piece (or one id), how much of its outline is visible: an edge with the same value on both sides is lost.",
                 "input_schema": _obj({"id": {"type": "string"}}, [])},
    "stamp": {"name": "stamp", "description": "EVALUATE. Squint test: the whole poster, or one piece's silhouette (id), at 48 px, and how much of the shape survives.",
              "input_schema": _obj({"id": {"type": "string"}, "side": {"type": "integer"}}, [])},
    "pivot_test": {"name": "pivot_test", "description": "EVALUATE. Render with the pivot pieces removed next to the full render and stamp, and how much of the frame the pivot changes.",
                   "input_schema": _obj({"pivot": {"type": "array", "items": {"type": "string"}}}, [])},
    "composition": {"name": "composition", "description": "EVALUATE. Numbers: masses, edge density, hot spot (and whether it is on the pivot), dark-mass balance, value share.",
                    "input_schema": _obj({}, [])},
    "blind_read": {"name": "blind_read", "description": "EVALUATE. A stranger who knows nothing about your intent says what they see (optionally at stamp size). Limited uses.",
                   "input_schema": _obj({"side": {"type": "integer"}}, [])},
    "done": {"name": "done", "description": "Finish. Name the pivot piece ids (if any).", "input_schema": _obj({"pivot": {"type": "array", "items": {"type": "string"}}}, [])},
}
BUILD_SETS = {
    "lines": ["prim", "combine"],
    "curves": ["pen", "spine", "combine"],
    "all": ["pen", "prim", "spine", "combine", "mirror"],
}
EDIT = ["transform", "edit", "paint", "delete"]
EVAL_SETS = {
    "none": [],                                                    # build blind, one shot
    "look": ["look"],                                              # picture only
    "measure": ["look", "select", "contrast", "stamp", "pivot_test", "composition"],
    "measure+blind": ["look", "select", "contrast", "stamp", "pivot_test", "composition", "blind_read"],
}


def tools_for(build_set: str, eval_set: str) -> list[dict]:
    return [TOOLS[t] for t in BUILD_SETS[build_set] + EDIT + EVAL_SETS[eval_set] + ["done"]]

# --------------------------------------------------------------------------- agent runs (optional live calls)

SYSTEM = ("You make flat three-value images with tools on a {w}x{h} px canvas (x right, y down, background value {bg}). "
          "BUILD tools change the canvas; EVALUATE tools only report on it. {eval_note}Call done when finished.")
EVAL_NOTE = {"none": "You have no way to see the result, so plan carefully. ",
             "look": "You can look at the render a few times. ",
             "measure": "Check your work with the evaluate tools before finishing. ",
             "measure+blind": "Check your work with the evaluate tools, including what a stranger sees, before finishing. "}
TASK = {
    "copy": "Reproduce the dark silhouette in this image as exactly as you can, in value 0. The red grid is labelled in canvas pixels.",
    "design": ("Poster brief: \"{brief}\". Make ONE form (the pivot) that reads as both \"{a}\" and \"{b}\". "
               "Three values only, big simple shapes, strong silhouette, the pivot as its own piece(s). Name the pivot ids in done."),
}


def target_png(program: dict) -> bytes:
    return dr.to_png(dr.grid_view(build(program).render(), scale=2))


def run_agent(task: str, spec: dict, build_set: str, eval_set: str, model: str, *, live: bool = True,
              effort: str = "low", max_turns: int = 12) -> dict:
    """One model, one task, one (build set, eval set) condition.
    task "copy": spec is a target program (shape to reproduce). task "design": spec has brief, concepts, canvas, background.
    The whole run is cached in runs/cache/shape_<key>.json and replays offline. Returns the rebuilt kit, the calls,
    per-kind call counts, usage and cost, or {"error"}."""
    import base64
    tools = tools_for(build_set, eval_set)
    W, H, bg = spec["canvas"]["w"], spec["canvas"]["h"], spec.get("background", 2)
    system = SYSTEM.format(w=W, h=H, bg=bg, eval_note=EVAL_NOTE[eval_set])
    if task == "copy":
        user = [_img_block_png(target_png(spec)), {"type": "text", "text": TASK["copy"]}]
        ident = json.dumps(spec["calls"])
    else:
        user = [{"type": "text", "text": TASK["design"].format(brief=spec["brief"], a=spec["concepts"][0], b=spec["concepts"][1])}]
        ident = json.dumps([spec["brief"], spec["concepts"]])
    key = dr._key("shapekit2", model, system, json.dumps(tools), task, ident, effort)
    path = dr.CACHE / f"shape_{key}.json"
    if path.exists():
        rec = json.loads(path.read_text(encoding="utf-8"))
    else:
        client = dr._client() if live else None
        if client is None:
            return {"error": "offline and not cached"}
        kit = Kit(W, H, bg)
        ev = Evaluator(kit, live=live)
        messages, usage, pivot, turns = [{"role": "user", "content": user}], {"in": 0, "out": 0}, [], 0
        for turns in range(1, max_turns + 1):
            if dr.SPEND["usd"] >= dr.SPEND["max_usd"]:
                raise dr.BudgetExceeded(f"spent ${dr.SPEND['usd']:.2f}")
            with client.messages.stream(model=model, max_tokens=8000, system=system, tools=tools, messages=messages,
                                        output_config={"effort": effort}, cache_control={"type": "ephemeral"}) as st:
                msg = st.get_final_message()
            cr = getattr(msg.usage, "cache_read_input_tokens", 0) or 0
            u = {"in": msg.usage.input_tokens + (getattr(msg.usage, "cache_creation_input_tokens", 0) or 0) + cr // 10,
                 "out": msg.usage.output_tokens}  # cache reads counted at 1/10
            usage = {k: usage[k] + u[k] for k in usage}
            dr.SPEND["usd"] += dr.usd(model, u)
            dr.SPEND["calls"] += 1
            messages.append({"role": "assistant", "content": msg.content})
            if msg.stop_reason != "tool_use":
                break
            results, finished = [], False
            for b in msg.content:
                if b.type != "tool_use":
                    continue
                if b.name == "done":
                    pivot, finished, out = b.input.get("pivot", []), True, "Done."
                else:
                    ev.pivot = ev.pivot or b.input.get("pivot", [])
                    out = kit.call(b.name, dict(b.input), ev)
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": out})
            messages.append({"role": "user", "content": results})
            if finished:
                break
        rec = {"task": task, "build_set": build_set, "eval_set": eval_set, "model": model, "calls": kit.calls,
               "pivot": pivot, "usage": usage, "turns": turns}
        dr.CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    kit = Kit(W, H, bg)
    for c in rec["calls"]:
        if c["tool"] in BUILD_TOOLS:   # replay build calls only; evaluations do not change the canvas
            kit.call(c["tool"], {k: v for k, v in c.items() if k != "tool"})
    n_build = sum(c["tool"] in BUILD_TOOLS for c in rec["calls"])
    return {**rec, "kit": kit, "n_build": n_build, "n_eval": len(rec["calls"]) - n_build, "usd": dr.usd(model, rec["usage"])}


def _img_block_png(png: bytes) -> dict:
    import base64
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.standard_b64encode(png).decode()}}


def design_item(name: str, spec: dict, run: dict) -> "dr.Item":
    """Wrap a design run as a drlib Item so dr.evaluate / dr.grade score it exactly like the bench."""
    scene = run["kit"].to_scene(run["pivot"], intention="", concepts=spec["concepts"])
    scene["brief"] = spec["brief"]
    return dr.Item(f"{name}-kit-{run['build_set']}-{run['eval_set']}", spec["brief"], "kit", scene, composer=run["model"],
                   usage=run["usage"], meta={"build_set": run["build_set"], "eval_set": run["eval_set"], "n_eval": run["n_eval"]})
