"""Code-based evaluators for DoubleRead posters (deterministic, $0). One binary check per failure mode that code can see.

Every evaluator takes an eval-set item (see build_evalset.py) plus its renders and returns
{"pass": bool | None, "detail": str, ...facts}. None = not applicable (e.g. nothing to look at).

Failure modes (from error analysis of the qwen-10 annotations, see README.md):
  produced_output  overthinking: no poster submitted, blank frame, or A not drawn at all
  a_size           proxy for "A illegible": A covers too little of the frame to read at poster distance
  a_contrast       proxy for "A illegible" / "dark on dark": A's silhouette edge is mostly the same value as what touches it
  a_silhouette     proxy for "A illegible": A is a plain blob (one value, compact outline, no inner detail): "just a block"
  focus_on_a       composition: the frame's strongest value contrast (where the eye goes first) is not on A

Thresholds were set on the TRAIN split only (see THRESHOLDS); dev/test numbers in results/ are the honest ones.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import drlib  # noqa: E402

THRESHOLDS = {
    "blank_share": 0.97,       # one value covers more than this share of the frame -> blank
    "a_min_area": 0.012,       # A's visible area (share of frame) below this -> too small to read
    "a_min_edge_contrast": 0.55,  # share of A's outline pixels whose outside neighbour has a different value
    "blob_compactness": 0.62,  # 4*pi*area/perimeter^2 above this AND one value inside AND no holes -> blob
    "focus_ratio": 0.6,        # best contrast cell touching A must reach this share of the frame's best cell
}


# --------------------------------------------------------------------------- renders

def a_mask_spec(spec: dict, pivot: list[str]) -> dict:
    """Spec that paints only A's layers, light on dark: its render is A's full silhouette (even where covered)."""
    s = json.loads(json.dumps(spec))
    s["background"] = 0
    s["layers"] = [dict(L, v=2) for L in s.get("layers", []) if L.get("id") in pivot and L.get("kind") == "flat"]
    return s


def render_item(item: dict) -> dict | None:
    """Full render, A removed, and A's silhouette mask, all in one Node call."""
    spec, pivot = item.get("spec"), item.get("pivot") or []
    if not spec:
        return None
    full, abl, am = drlib.render_many([spec, drlib.drop_pivot(spec, pivot), a_mask_spec(spec, pivot)])
    return {"full": full, "abl": abl, "a_mask": am.vm == 2 if am.vm.shape == full.vm.shape else np.zeros_like(full.vm, bool)}


# --------------------------------------------------------------------------- helpers

def _edge(mask: np.ndarray) -> np.ndarray:
    """Pixels of mask that touch a non-mask 4-neighbour."""
    p = np.pad(mask, 1, constant_values=False)
    inner = p[1:-1, 1:-1] & p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
    return mask & ~inner


def _holes(mask: np.ndarray) -> int:
    """Count enclosed background regions inside mask (eyes in a skull, ice in a cup)."""
    from collections import deque
    H, W = mask.shape
    seen = mask.copy()
    q = deque()
    for y in range(H):
        for x in (0, W - 1):
            if not seen[y, x]:
                seen[y, x] = True; q.append((y, x))
    for x in range(W):
        for y in (0, H - 1):
            if not seen[y, x]:
                seen[y, x] = True; q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < H and 0 <= nx < W and not seen[ny, nx]:
                seen[ny, nx] = True; q.append((ny, nx))
    n, rest = 0, ~seen
    while rest.any():
        ys, xs = np.nonzero(rest)
        q = deque([(ys[0], xs[0])]); rest[ys[0], xs[0]] = False
        size = 0
        while q:
            y, x = q.popleft(); size += 1
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ny, nx = y + dy, x + dx
                if 0 <= ny < H and 0 <= nx < W and rest[ny, nx]:
                    rest[ny, nx] = False; q.append((ny, nx))
        n += size >= 3
    return n


# --------------------------------------------------------------------------- evaluators

def produced_output(item: dict, R: dict | None) -> dict:
    t = item.get("trace_facts") or {}
    if t.get("submitted") is False or not item.get("spec"):
        why = "no poster submitted"
        if t.get("first_turn_hit_token_cap"):
            why += "; first turn hit the output-token cap (overthinking before any tool call)"
        elif t.get("turns_used") is not None:
            why += f"; {t.get('n_tool_calls', 0)} tool calls, ran out of turns"
        return {"pass": False, "detail": why}
    full = R["full"]
    share = np.bincount(full.vm.ravel(), minlength=3) / full.vm.size
    if full.errs:
        return {"pass": False, "detail": f"render errors: {full.errs[:2]}"}
    if share.max() > THRESHOLDS["blank_share"]:
        return {"pass": False, "detail": f"frame is blank ({share.max():.0%} one value)"}
    if not R["a_mask"].any() or not (full.vm != R["abl"].vm).any():
        return {"pass": False, "detail": "A (pivot) is not visible in the poster"}
    return {"pass": True, "detail": "poster submitted and A is drawn"}


def a_size(item: dict, R: dict | None) -> dict:
    if not R:
        return {"pass": None, "detail": "no poster"}
    area = float((R["full"].vm != R["abl"].vm).mean())
    ok = area >= THRESHOLDS["a_min_area"]
    return {"pass": bool(ok), "detail": f"A changes {area:.1%} of the frame (min {THRESHOLDS['a_min_area']:.1%})", "a_area": round(area, 4)}


def a_contrast(item: dict, R: dict | None) -> dict:
    if not R or not R["a_mask"].any():
        return {"pass": None if not R else False, "detail": "no A to measure" if not R else "A not drawn"}
    vm, m = R["full"].vm, R["a_mask"]
    e = _edge(m)
    ys, xs = np.nonzero(e)
    H, W = vm.shape
    diff = tot = 0
    for y, x in zip(ys, xs):
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < H and 0 <= nx < W and not m[ny, nx]:
                tot += 1
                diff += vm[y, x] != vm[ny, nx]
    frac = diff / tot if tot else 0.0
    ok = frac >= THRESHOLDS["a_min_edge_contrast"]
    return {"pass": bool(ok), "detail": f"{frac:.0%} of A's outline differs in value from what touches it", "edge_contrast": round(frac, 3)}


def a_silhouette(item: dict, R: dict | None) -> dict:
    if not R or not R["a_mask"].any():
        return {"pass": None if not R else False, "detail": "no A"}
    vm, m = R["full"].vm, R["a_mask"]
    area = m.sum()
    perim = _edge(m).sum()
    compact = float(4 * np.pi * area / max(perim, 1) ** 2)
    values = np.bincount(vm[m], minlength=3) / area
    n_values = int((values > 0.05).sum())
    holes = _holes(m)
    blob = compact > THRESHOLDS["blob_compactness"] and n_values == 1 and holes == 0
    return {"pass": bool(not blob), "detail": f"compactness {compact:.2f}, {n_values} value(s) inside, {holes} hole(s)",
            "compactness": round(compact, 3), "n_values": n_values, "holes": holes}


def focus_on_a(item: dict, R: dict | None, g: int = 6) -> dict:
    if not R or not R["a_mask"].any():
        return {"pass": None, "detail": "no A"}
    vm, m = R["full"].vm, R["a_mask"]
    H, W = vm.shape
    best, best_a = 0.0, 0.0
    for gy in range(g):
        for gx in range(g):
            sl = (slice(gy * H // g, (gy + 1) * H // g), slice(gx * W // g, (gx + 1) * W // g))
            c = vm[sl]
            if not c.size:
                continue
            sc = float((c == 0).mean() * (c == 2).mean() + 0.25 * ((c == 1).mean() * ((c == 0).mean() + (c == 2).mean())))
            best = max(best, sc)
            if m[sl].mean() > 0.05:
                best_a = max(best_a, sc)
    r = best_a / best if best else 0.0
    ok = r >= THRESHOLDS["focus_ratio"]
    return {"pass": bool(ok), "detail": f"strongest contrast touching A is {r:.0%} of the frame's strongest", "focus_ratio": round(r, 3)}


EVALUATORS = {"produced_output": produced_output, "a_size": a_size, "a_contrast": a_contrast,
              "a_silhouette": a_silhouette, "focus_on_a": focus_on_a}

# Which human/synthetic label each code evaluator is validated against.
TARGET = {"produced_output": "produced_output", "a_size": "a_legible", "a_contrast": "a_legible",
          "a_silhouette": "a_legible", "focus_on_a": "focus_on_a"}


def run_all(item: dict) -> dict:
    R = render_item(item)
    return {name: fn(item, R) for name, fn in EVALUATORS.items()}
