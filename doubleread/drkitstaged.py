"""v4k_kit: the v4r_replacement staged task, but the composer BUILDS shapes with the shape kit (drshapes.py) and
CHECKS its work with the kit's read-only evaluate tools, instead of writing SVG path strings.

Tools the composer gets:
  canvas        start a canvas for a stage (thumbnails | masses | develop); develop/masses can copy another canvas
  pen prim spine combine mirror transform edit paint delete     BUILD (drshapes, act on the active canvas)
  look select contrast stamp pivot_test composition             EVALUATE (drshapes, read-only, active canvas)
  contact_sheet  EVALUATE: all thumbnail canvases side by side + which layouts are alike
  submit        finish: the active develop canvas becomes the final scene (shown A, absent B, slot, pivot = A pieces, context = setting pieces)
Stage rules (same as v4_staged): 4-6 thumbnail canvases, >=3 aspect ratios, values 0 and 2 only, <=6 painted pieces;
masses needs the thumbnails first, <=14 painted pieces, 3 values; develop needs a masses canvas. Hard edges, 3 values.
blind_read is left out: the blind decoder runs after submit, and the composer must not borrow it.
"""
from __future__ import annotations

import base64
import copy
import json

import drlib as dr
import drshapes as ks

KIT_BUILD = ["pen", "prim", "spine", "combine", "mirror", "transform", "edit", "paint", "delete"]
KIT_EVAL = ["look", "select", "contrast", "stamp", "pivot_test", "composition"]
PAINTS = {"pen", "prim", "spine", "combine", "mirror", "paint"}
LIMITS = {"thumbnails": 6, "masses": 14, "develop": 60}

KIT_SYSTEM = """You are a poster designer and storyboard artist working the way Marcos Mateu-Mestre (Framed Ink) and Shigeo Fukuda work: think in big value shapes first, details last.
You draw with tools, like cut paper or Illustrator's pen and Pathfinder. Every image is flat shapes in three values: 0 dark, 1 mid, 2 light, hard edges only.
- canvas: start a new canvas for a stage. You choose the frame, each side 32-480 px (e.g. 320x136 cinema, 200x200 square, 150x300 tall poster) and the background value.
- BUILD tools (pen, prim, spine, combine, mirror, transform, edit, paint, delete) change the active canvas. Give every piece an id. A piece only shows once it is painted with a value.
- EVALUATE tools (look, select, contrast, stamp, pivot_test, composition, contact_sheet) never change anything; use them to see and measure your work. Trust them over your intention.

Work in stages. The task is a REPLACEMENT metaphor (defined below): one object B is left OUT of the picture, its usual setting is drawn so the empty slot still says "B goes here", and a different object A sits in that slot.
1. thumbnails: 4-6 ABSTRACT compositions, each on its own canvas, deliberately different from each other: different canvas shapes (use at least 3 aspect ratios, e.g. 2.35:1 cinema, 16:9, 1:1, 2:3, 1:2), different camera ideas (point of view, frame within a frame, silhouette against light, extreme low/high angle, conceal and reveal, top-down), different placement of the hottest spot. Two values only (0 and 2), at most 6 painted pieces each, no detail: these are notan studies like the small boxes under a storyboard panel. Each canvas's "idea" sentence must name: shown A, absent B, and the setting that makes B's slot recognizable (e.g. "A = diamond, B = toothpaste, slot = the bristles of a toothbrush"). Try different A/B pairs, not one pair six times. Then look at them together with contact_sheet.
2. masses: pick the thumbnail where (a) the setting makes B's slot most obvious and (b) A in that slot is most surprising and says the most about the brief. Block it in on a new canvas (from = that thumbnail) with three values and big shapes, at most 14 painted pieces.
3. develop: on a new canvas (from = your masses canvas) refine until A is recognizable by its own silhouette, the setting pieces make B's slot unmistakable, B itself is NOT drawn anywhere (not in the slot, not beside it, not merged into A: never give A any of B's parts, such as a ship's bow or portholes on a cup; put every cue for B into the setting, not into A), and the hottest spot (strongest dark-light contrast) sits on A in the slot. Check readability with stamp and lost edges with contrast. Use pivot_test with pivot = A's pieces: with A removed, the empty slot in its setting should still make a stranger think of B.
Then call submit with: shown (A), absent (B), slot (the setting that implies B), pivot = A's piece ids, context = the setting piece ids, and your intention."""

_obj = lambda props, req: {"type": "object", "properties": props, "required": req}
EXTRA_TOOLS = {
    "canvas": {"name": "canvas", "description": "Start a new canvas and make it active. stage = thumbnails | masses | develop. from = id of a canvas to copy (its pieces and history). Stage rules are checked; a violation returns an error.",
               "input_schema": _obj({"id": {"type": "string"}, "stage": {"type": "string", "enum": ["thumbnails", "masses", "develop"]},
                                     "w": {"type": "integer"}, "h": {"type": "integer"}, "background": {"type": "integer", "enum": [0, 1, 2]},
                                     "idea": {"type": "string"}, "from": {"type": "string"}}, ["id", "stage"])},
    "contact_sheet": {"name": "contact_sheet", "description": "EVALUATE. All thumbnail canvases side by side, per-thumbnail composition numbers, and which layouts are too alike.",
                      "input_schema": _obj({}, [])},
    "submit": {"name": "submit", "description": "Finish. The active canvas (must be a develop canvas) is the final poster. Declare the replacement: shown object A (pivot pieces), absent object B (must not be drawn), and the setting pieces (context) that make B's slot recognizable.",
               "input_schema": _obj({"shown": {"type": "string", "description": "A: the object that IS drawn, sitting in B's place"},
                                     "absent": {"type": "string", "description": "B: the object that is NOT drawn; the viewer infers it from the slot"},
                                     "slot": {"type": "string", "description": "the setting/position where B normally belongs"},
                                     "pivot": {"type": "array", "items": {"type": "string"}, "description": "piece ids that draw A"},
                                     "context": {"type": "array", "items": {"type": "string"}, "description": "piece ids of the setting that implies B's slot"},
                                     "intention": {"type": "string"}, "why": {"type": "string"}},
                                    ["shown", "absent", "slot", "pivot", "context", "intention"])},
}
KIT_TOOLS = [EXTRA_TOOLS["canvas"]] + [ks.TOOLS[t] for t in KIT_BUILD + KIT_EVAL] + [EXTRA_TOOLS["contact_sheet"], EXTRA_TOOLS["submit"]]
TOOL_CLASS = {**{t: "build" for t in KIT_BUILD}, **{t: "evaluate" for t in KIT_EVAL + ["contact_sheet"]}, "canvas": "build", "submit": "terminal"}


class StagedKit:
    """Several kit canvases (one per thumbnail/masses/develop) with the stage gate. Every call returns tool_result content."""

    def __init__(self, look_budget: int = 8, legacy_submit: bool = False):
        self.legacy_submit = legacy_submit  # replaying runs made before the replacement submit (pivot + concepts)
        self.canvases: dict[str, dict] = {}
        self.active: str | None = None
        self.look_budget = look_budget
        self.final: dict | None = None
        self.why = ""

    # ---- state for traces
    def kit(self) -> ks.Kit | None:
        return self.canvases[self.active]["kit"] if self.active else None

    def snapshot(self) -> dict:
        by = {s: sum(c["stage"] == s for c in self.canvases.values()) for s in ("thumbnails", "masses", "develop")}
        k = self.kit()
        return {"active": self.active, "stage": self.canvases[self.active]["stage"] if self.active else "start", **by,
                "pieces": len(k.pieces) if k else 0, "painted": len(k.paint) if k else 0, "history": len(k.history) if k else 0}

    def scene(self, cid: str | None = None, pivot: list[str] | None = None) -> dict | None:
        cid = cid or self.active
        if not cid:
            return None
        c = self.canvases[cid]
        return c["kit"].to_scene(pivot or [], id=cid, idea=c.get("idea", ""))

    # ---- gate
    def _canvas_errors(self, a: dict) -> list[str]:
        st, errs = a.get("stage"), []
        th = [c for c in self.canvases.values() if c["stage"] == "thumbnails"]
        if a.get("id") in self.canvases:
            errs.append(f"canvas id {a['id']!r} already used")
        if st == "thumbnails" and len(th) >= 6:
            errs.append("at most 6 thumbnails")
        if st in ("masses", "develop"):
            aspects = {round(c["kit"].W / c["kit"].H, 1) for c in th}
            if len(th) < 4:
                errs.append("make 4-6 thumbnails first")
            elif len(aspects) < 3:
                errs.append(f"thumbnails need at least 3 aspect ratios (got {sorted(aspects)})")
        if st == "develop" and not any(c["stage"] == "masses" for c in self.canvases.values()):
            errs.append("block in masses first")
        if a.get("from") and a["from"] not in self.canvases:
            errs.append(f"no canvas {a['from']!r}")
        if not a.get("from"):
            for k in ("w", "h"):
                if not 32 <= int(a.get(k, 0) or 0) <= 480:
                    errs.append(f"{k} must be 32-480")
        return errs

    def _build_errors(self, name: str, a: dict) -> list[str]:
        if not self.active:
            return ["start a canvas first"]
        c = self.canvases[self.active]
        st, k = c["stage"], c["kit"]
        errs = []
        v = a.get("v")
        if st == "thumbnails" and name in PAINTS and v is not None and v not in (0, 2, -1):
            errs.append("thumbnails use values 0 and 2 only")
        painted_ids = {i for i, _ in k.paint}
        if name in PAINTS and v is not None and v != -1 and a.get("id") not in painted_ids and len(painted_ids) >= LIMITS[st]:
            errs.append(f"{st}: at most {LIMITS[st]} painted pieces")
        return errs

    # ---- dispatch
    def call(self, name: str, a: dict) -> list[dict]:
        txt = lambda t: [{"type": "text", "text": t}]
        if name == "canvas":
            errs = self._canvas_errors(a)
            if errs:
                return txt("Not allowed: " + "; ".join(errs))
            src = self.canvases.get(a.get("from")) if a.get("from") else None
            if src:
                k = ks.Kit(a.get("w") or src["kit"].W, a.get("h") or src["kit"].H, a.get("background", src["kit"].background))
                for h in src["kit"].history:
                    k.call(h["tool"], {x: y for x, y in h.items() if x != "tool"})
            else:
                k = ks.Kit(a["w"], a["h"], a.get("background", 2 if a["stage"] == "thumbnails" else 1))
            if a["stage"] == "thumbnails" and k.background not in (0, 2):
                return txt("Not allowed: thumbnails use values 0 and 2 only (background too)")
            self.canvases[a["id"]] = {"kit": k, "stage": a["stage"], "idea": a.get("idea", ""), "from": a.get("from"),
                                      "ev": ks.Evaluator(k, budget={"look": self.look_budget})}
            self.active = a["id"]
            return txt(f"Canvas {a['id']} ({a['stage']}, {k.W}x{k.H}, background v{k.background}) is active."
                       + (f" Copied {len(k.history)} calls from {a['from']}." if src else ""))
        if name in KIT_BUILD:
            errs = self._build_errors(name, a)
            if errs:
                return txt("Not allowed: " + "; ".join(errs))
            return txt(self.kit().call(name, dict(a)))
        if name in KIT_EVAL:
            if not self.active:
                return txt("Not allowed: start a canvas first")
            c = self.canvases[self.active]
            if name == "pivot_test" and a.get("pivot"):
                c["ev"].pivot = a["pivot"]
            out = self.kit().call(name, dict(a), c["ev"])
            return txt(out) if isinstance(out, str) else out
        if name == "contact_sheet":
            ids = [i for i, c in self.canvases.items() if c["stage"] == "thumbnails"]
            if not ids:
                return txt("No thumbnails yet.")
            rs = dr.render_many([self.scene(i) for i in ids])
            lines = []
            for i, r in zip(ids, rs):
                an = dr.analyze(self.scene(i), r)
                lines.append(f"{i}: aspect {an['aspect']}, {an['masses']} masses, hot spot {an['hot_spot']}, idea: {self.canvases[i]['idea']}")
            sim = dr.thumbnail_diversity(rs)
            if sim:
                lines.append("Similar dark-mass layouts (index pairs, IoU): " + str(sim))
            img = dr.contact_sheet(rs, ids)
            return [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.standard_b64encode(dr.to_png(img)).decode()}},
                    {"type": "text", "text": "\n".join(lines)}]
        if name == "submit":
            if not self.active or self.canvases[self.active]["stage"] != "develop":
                return txt("Not allowed: submit from a develop canvas")
            if self.legacy_submit and "shown" not in a and "concepts" in a:
                sc = self.kit().to_scene(a.get("pivot", []), intention=a.get("intention", ""), concepts=a.get("concepts", []))
                self.final, self.why = sc, a.get("why", "")
                return txt("Submitted.")
            errs = submit_errors(self.kit(), a)
            if errs:
                return txt("Not allowed: " + "; ".join(errs))
            sc = self.kit().to_scene(a["pivot"], intention=a.get("intention", ""), concepts=[a["shown"], a["absent"]])
            sc.update({"replacement": True, "shown": a["shown"], "absent": a["absent"], "slot": a["slot"], "context": list(a["context"])})
            self.final, self.why = sc, a.get("why", "")
            return txt("Submitted.")
        return txt(f"ERROR: unknown tool {name}")


def submit_errors(kit, a: dict) -> list[str]:
    """Structural replacement checks at submit: declared A/B/slot, A and setting pieces exist, painted and separate."""
    errs = [f"missing {k}" for k in ("shown", "absent", "slot") if not str(a.get(k, "")).strip()]
    if not errs and a["shown"].strip().lower() == a["absent"].strip().lower():
        errs.append("shown and absent must be different objects")
    sc = kit.to_scene([])
    ids = {L["id"] for L in sc["layers"]}
    piv, ctx = list(a.get("pivot") or []), list(a.get("context") or [])
    if not piv: errs.append("pivot (A's pieces) is empty")
    if not ctx: errs.append("context (the setting pieces that imply B's slot) is empty")
    miss = [i for i in piv + ctx if i not in ids]
    if miss: errs.append("not painted pieces on this canvas: " + ", ".join(miss))
    both = set(piv) & set(ctx)
    if both: errs.append("pieces cannot be both A and setting: " + ", ".join(sorted(both)))
    return errs


def text_of(content: list[dict]) -> str:
    return "\n".join(c["text"] for c in content if c["type"] == "text")


def is_error(text: str) -> bool:
    return text.startswith(("Not allowed", "ERROR", "No ", "Give id")) or "ERROR in" in text


def compose_kit(brief_id: str, brief: str, sample: int = 0, max_turns: int | None = None, live: bool = True,
                effort: str = "medium", meta: dict | None = None) -> dr.Item:
    """Live agent run (cached in runs/cache/kitrun_<key>.json, replays offline)."""
    system = KIT_SYSTEM + dr.REPLACEMENT_DEF
    user = dr.REPLACE_USER.format(brief=brief)
    iid = f"{brief_id}-v4k_kit-{sample}"
    meta = {"brief_id": brief_id, "sample": sample, "effort": effort, **(meta or {})}
    import os
    max_turns = max_turns or int(os.environ.get("DR_KIT_MAX_TURNS", "60"))
    attempt = os.environ.get("DR_KIT_ATTEMPT", "")  # set to rerun a brief fresh instead of replaying the cached run
    key = dr._key("kitstaged", dr.COMPOSER, system, json.dumps(KIT_TOOLS), user, sample, effort, *([attempt] if attempt else []))
    path = dr.CACHE / f"kitrun_{key}.json"
    if path.exists():
        rec = json.loads(path.read_text(encoding="utf-8"))
    else:
        client = dr.composer_client(dr.COMPOSER) if live else None
        if client is None:
            return dr.Item(iid, brief, "v4k_kit", None, parse_error="offline: not in cache", composer=dr.COMPOSER, meta=meta)
        sk = StagedKit()
        messages, transcript, usage, nudged = [{"role": "user", "content": user}], [], {"in": 0, "out": 0}, False
        for turn in range(max_turns):
            if dr.SPEND["usd"] >= dr.SPEND["max_usd"]:
                raise dr.BudgetExceeded(f"spent ${dr.SPEND['usd']:.2f}")
            msg = dr.agent_turn(client, dr.COMPOSER, system=system, tools=KIT_TOOLS, messages=messages, effort=effort)
            cr = getattr(msg.usage, "cache_read_input_tokens", 0) or 0
            u = {"in": msg.usage.input_tokens + (getattr(msg.usage, "cache_creation_input_tokens", 0) or 0) + cr // 10,
                 "out": msg.usage.output_tokens}
            usage = {k: usage[k] + u[k] for k in usage}
            dr.SPEND["usd"] += dr.usd(dr.COMPOSER, u)
            dr.SPEND["calls"] += 1
            messages.append({"role": "assistant", "content": msg.content})
            transcript.append([b.model_dump() for b in msg.content if b.type in ("text", "tool_use", "thinking")])
            if msg.stop_reason != "tool_use":
                if not nudged and sk.final is None:
                    nudged = True
                    note = "Use the tools: canvas for each stage, build and evaluate tools, then submit."
                    messages.append({"role": "user", "content": note})
                    transcript.append([{"type": "text", "text": "[harness] " + note}])
                    continue
                break
            results = []
            for b in msg.content:
                if b.type == "tool_use":
                    try:
                        content = sk.call(b.name, dict(b.input))
                    except Exception as e:
                        content = [{"type": "text", "text": f"ERROR: {e}"}]
                    results.append({"type": "tool_result", "tool_use_id": b.id, "content": content})
            left = max_turns - 1 - turn
            if sk.final is None and left in (12, 5):  # budget reminder: the first Qwen run polished develop until it ran out of turns
                results.append({"type": "text", "text": f"{left} turns left. Finish the develop canvas and call submit before you run out."})
            messages.append({"role": "user", "content": results})
            if sk.final is not None:
                break
        rec = {"final": sk.final, "why": sk.why, "transcript": transcript, "usage": usage}
        dr.CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    spec = rec["final"]
    if isinstance(spec, dict):
        spec["brief"] = brief
    meta["run_cache"] = path.name
    return dr.Item(iid, brief, "v4k_kit", spec if isinstance(spec, dict) else None, raw=json.dumps(rec["transcript"])[:20000],
                   parse_error=None if isinstance(spec, dict) else "no scene submitted", composer=dr.COMPOSER, usage=rec["usage"], meta=meta)
