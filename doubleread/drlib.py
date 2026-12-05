"""DoubleRead prompt-to-design bench: compose -> check -> render -> ablate -> decode -> traces.

The notebook (dev.ipynb) is a thin driver over this module, so the same functions can later run the
full eval from a script. Design choices:
- Rendering calls vendor/v2_render.js through Node (render_cli.mjs): the exact renderer the sandbox and
  the review tool use, so the value map here is the ground truth there too.
- Every model call goes through `cached_call`: identical requests are read from runs/cache/ instead of
  billed. With no ANTHROPIC_API_KEY, uncached calls return None and the pipeline still runs end to end.
- Traces follow eval-notebook's format (adapters/doubleread.py), plus extra fields under output.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "runs" / "cache"
TONE = np.array([[28, 27, 26], [140, 138, 134], [241, 239, 233]], dtype=np.uint8)

# Models are settings, not code. Composer default follows the API guide (Opus 5.5); the decoder is a
# cheap separate model. Swap DECODER for another family when you add one (VLMs read only one layer).
COMPOSER = os.environ.get("DR_COMPOSER", "claude-opus-5-5")
DECODER = os.environ.get("DR_DECODER", "claude-haiku-5-5")
HELPER = os.environ.get("DR_HELPER", "claude-haiku-5-5")  # distractor lists
# $ per million tokens (input, output), from the Claude API model table, Nov 2026. Thinking bills as output.
QWEN = "Qwen/Qwen3.8-Max-VL-Thinking"  # Modal shared endpoint (Model API, per-token): text + images, tool calling
PRICE = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50),
         "claude-fable-5-2": (8.0, 40.0), QWEN: (2.0, 6.0),
         "moonshotai/Kimi-K3.1-Pro": (2.0, 10.0), "zai-org/GLM-5.4": (1.40, 4.40)}  # Modal Model API prices, Dec 2026
MODEL_ALIASES = {"sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5", "haiku": "claude-haiku-5-5", "qwen": QWEN,
                 "kimi": "moonshotai/Kimi-K3.1-Pro", "glm": "zai-org/GLM-5.4"}


def is_modal(model: str) -> bool:
    """Hugging-Face-style ids (org/name) are served by Modal Model APIs; claude-* ids go to Anthropic."""
    return "/" in model


def is_gateway(model: str) -> bool:
    """gateway:<provider>/<model> ids (e.g. gateway:openai/gpt-6.1) go to Vercel AI Gateway (OpenAI format, AI_GATEWAY_API_KEY)."""
    return model.startswith("gateway:")


UNKNOWN_PRICE = (5.0, 25.0)  # conservative $/M for models not in PRICE, so --max-usd still stops the run


def usd(model: str, usage: dict) -> float:
    pi, po = PRICE.get(model, UNKNOWN_PRICE if "/" in model else (0.0, 0.0))
    return (usage.get("in", 0) * pi + usage.get("out", 0) * po) / 1e6

# --------------------------------------------------------------------------- prompts (versioned)
# v2: copied verbatim from sandbox.html (GEN2). Never edit a version in place: add a new key.
_V2_FORMAT = """Reply only with JSON in this format:
{"intention":"one or two sentences","concepts":["thing A","thing B"],"pivot":["ids of layers or decals that carry both readings"],
 "canvas":{"w":W,"h":H},  // you choose the frame, each side 32-480 px; e.g. 320x136 cinema, 200x200 square, 150x300 tall poster
 "background":0|1|2,     // 0 dark, 1 mid, 2 light
 "layers":[ ...in paint order, later on top... ]}
Layer kinds:
1) {"id","kind":"flat","v":0|1|2,"d":"SVG path data in canvas pixels (M L H V C Q A Z)","rule":"nonzero"|"evenodd"}
2) {"id","kind":"solids","camera":{"eye":[x,y,z],"look":[x,y,z],"fov":deg},"light":[x,y,z] (direction toward the light, y up),
    "ground":{"y":0,"lit":v,"shade":v,"shadow":v,"half":0,"decals":[{"id","d":"SVG path in ground units, x right, second coord = world z (toward camera), 1 unit ~ object size","v":v}]} (optional),
    "objects":[{"shape":"box","at":[x,y,z],"size":[sx,sy,sz]} | {"shape":"sphere","at":[...],"r":r} | {"shape":"cylinder","at":[base],"r":r,"h":h} | {"shape":"cone","at":[base],"r":r,"h":h}]
    each object may set "lit","shade","shadow" values (default 2,1,0) and "half" (0-1, default 0.5). Pixels a solids layer misses stay transparent.}
Use flat layers for 2D graphic shapes and drawn shadows, solids when real 3D form or a cast shadow helps. At most 60 layers."""

_V2_HEAD = """You are a poster designer and storyboard artist. Brief: "{brief}".
Invent a replacement visual metaphor: one form (the pivot) that reads as two different things at once and says something about the brief. Avoid the most obvious stock icon. Think like a light-and-shadow thumbnail: three values only, big simple shapes, strong silhouette.
"""

_PLAN = """Before the scene, plan it as a value thumbnail, the way a storyboard artist would: add a field
 "plan":{"w":16,"h":N,"rows":["0012...", ...]}  // N rows of 16 digits, same aspect as your canvas, 0 dark 1 mid 2 light
Put "plan" first in the JSON. The final render will be checked against this plan cell by cell.
"""

PROMPTS = {
    "v2": _V2_HEAD + _V2_FORMAT,
    "v2_plan": _V2_HEAD + _PLAN + _V2_FORMAT,
}

# ---- v3_loop: ideate (VisiBlends-style shape match) -> compose -> [look -> blind first look -> revise] x rounds
IDEATE = """You are a poster designer. Brief: "{brief}".
Find a visual blend: two things A and B that share ONE simple main shape (sphere, disc, cylinder, cone, box, triangle, arch, thin line...) so that all of one maps onto all or part of the other.
List 5 candidates. For each give: A, B, the shared shape, which part of A becomes B, two identity cues that keep A recognisable and two for B. Cues must survive as silhouettes in only three flat values (no colour, no texture, no text).
Then pick the one that is least obvious yet still readable at stamp size and says the most about the brief.
Reply only with JSON: {{"candidates":[{{"a":"","b":"","shape":"","mapping":"","cues_a":["",""],"cues_b":["",""]}}],"pick":0,"why":"one sentence"}}"""

_COMPOSE_FROM_IDEA = _V2_HEAD + """You already chose this blend: {idea}
Build it. Name the two things in "concepts" exactly as A and B. Make every identity cue visible: a cue drawn in the same value as what is under it does not exist.
""" + _V2_FORMAT
PROMPTS["v3_loop"] = _COMPOSE_FROM_IDEA

FIRST_LOOK = ('Look at the left panel only. In one sentence, say what a stranger would see in this small three-tone poster. '
              'Name the objects plainly. Reply only with JSON: {"first_look":"..."}')

REVISE = """You are revising your own poster. Brief: "{brief}". Your intention: {intention}. It should read as BOTH "{a}" and "{b}"; pivot ids {pivot}.
The image shows your current render: left = full render with a red grid labelled in canvas pixels, middle = pivot removed, right = 48 px stamp.
Someone who knew nothing said they see: "{first_look}".
Geometry measured from the render (what each layer actually shows in the final image):
{report}
Automatic flags: {flags}.
Your current scene JSON:
{scene}
Find the biggest problems: is each reading clear on its own? does removing the pivot break a reading? are any layers invisible, floating, or the same value as what is behind them? does it hold at stamp size? Use the grid and the geometry numbers for positions, not guesses.
Then fix them. Reply only with JSON: {{"problems":["..."],"done":false,"scene":{{...the complete revised scene in the same format, keeping intention/concepts/pivot fields...}}}}
Set "done": true (and repeat the scene) only if nothing important is left to fix."""


def compose_prompt(version: str, brief: str) -> str:
    return PROMPTS[version].replace("{brief}", brief)


DECODE_MCQ2 = ('You are shown a small image made only of flat shapes in three tones (dark, mid, light). '
               'First, in one sentence, say what you see before reading any options. Then choose exactly TWO concepts '
               'from this list that the image depicts: {opts}. Reply only with JSON: {{"first_look":"...","picks":["...","..."]}}')
# Per-subject: one call per concept, so a decoder that sees only one layer cannot get credit for both.
DECODE_ONE = ('You are shown a small image made only of flat shapes in three tones (dark, mid, light). '
              'First, in one sentence, say what you see before reading any options. Then pick the ONE option the image '
              'depicts, or "none of these": {opts}. Reply only with JSON: {{"first_look":"...","pick":"..."}}')
# Replacement decode (mode "replacement"): two questions, asked of the full render and of the render with A removed.
DECODE_DRAWN = ('You are shown a small image made only of flat shapes in three tones (dark, mid, light). '
                'First, in one sentence, say what you see before reading any options. Then pick the ONE object from this list '
                'that is actually drawn as the main subject, or "none of these": {opts}. Reply only with JSON: {{"first_look":"...","pick":"..."}}')
DECODE_SLOT = ('You are shown a small image made only of flat shapes in three tones (dark, mid, light). '
               'Look at the setting. Somewhere in it there is a place where a particular object normally belongs; that place is either '
               'empty or filled by something that does not normally go there. First, in one sentence, describe the setting and that place. '
               'Then pick the ONE object from this list that NORMALLY belongs in that place, or "none of these": {opts}. '
               'Reply only with JSON: {{"first_look":"...","pick":"..."}}')
DISTRACT = ('Give 6 concrete nouns that a person might mistake for an image of "{a}" or "{b}" drawn in simple flat shapes. '
            'Not synonyms of either. Reply only with JSON: {{"d":["..."]}}')

# --------------------------------------------------------------------------- model calls + cache

SPEND = {"usd": 0.0, "calls": 0, "max_usd": float(os.environ.get("DR_MAX_USD", "inf"))}


class BudgetExceeded(RuntimeError):
    pass


def _client():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    import anthropic
    return anthropic.Anthropic()


def composer_client(model: str):
    """Claude: the normal client. Modal Model API (org/name ids): a marker; dropenai.chat_turn makes the requests
    (OpenAI-format /v1/chat/completions with the Proxy Token). The Anthropic key is never sent to Modal."""
    if not is_modal(model):
        return _client()
    if is_gateway(model):
        return "gateway" if os.environ.get("AI_GATEWAY_API_KEY") else None
    ok = all(os.environ.get(k) for k in ("MODAL_ENDPOINT_URL", "MODAL_PROXY_TOKEN_ID", "MODAL_PROXY_TOKEN_SECRET"))
    return "modal" if ok else None


def agent_turn(client, model: str, *, system: str, tools: list, messages: list, effort: str):
    """One composer turn. Claude: streamed, effort, automatic prompt caching. Modal: OpenAI-format adapter (dropenai);
    MODAL_MODEL overrides the model name, MODAL_REASONING_EFFORT (default high) is passed as reasoning_effort."""
    if is_modal(model):
        import dropenai
        return dropenai.chat_turn(model, system=system, tools=tools, messages=messages)
    with client.messages.stream(model=model, max_tokens=32000, system=system, tools=tools, output_config={"effort": effort},
                                messages=messages, cache_control={"type": "ephemeral"}) as st:
        return st.get_final_message()


def _key(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:20]


def cached_call(model: str, prompt: str, image_png: bytes | None = None, *, sample: int = 0,
                effort: str = "low", max_tokens: int = 16000, live: bool = True) -> dict | None:
    """One Claude call, cached on disk by (model, prompt, image, sample index, effort).

    Returns {"text", "usage", "cached"} or None when offline and not cached. `sample` lets you draw
    several compositions for the same prompt while keeping each one cached.
    """
    img_hash = hashlib.sha256(image_png).hexdigest() if image_png else None
    k = _key(model, prompt, img_hash, sample, effort)
    path = CACHE / f"{k}.json"
    if path.exists():
        return {**json.loads(path.read_text(encoding="utf-8")), "cached": True}
    client = _client() if live else None
    if client is None:
        return None
    if SPEND["usd"] >= SPEND["max_usd"]:
        raise BudgetExceeded(f"spent ${SPEND['usd']:.2f} of ${SPEND['max_usd']:.2f}; cached results are kept")
    content = [{"type": "text", "text": prompt}]
    if image_png:
        content.insert(0, {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                        "data": base64.standard_b64encode(image_png).decode()}})
    with client.messages.stream(model=model, max_tokens=max_tokens, output_config={"effort": effort},
                                messages=[{"role": "user", "content": content}]) as s:
        msg = s.get_final_message()
    text = "".join(b.text for b in msg.content if b.type == "text")
    rec = {"model": model, "prompt": prompt, "sample": sample, "effort": effort, "stop_reason": msg.stop_reason,
           "text": text, "usage": {"in": msg.usage.input_tokens, "out": msg.usage.output_tokens}}
    SPEND["usd"] += usd(model, rec["usage"])
    SPEND["calls"] += 1
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    return {**rec, "cached": False}


def parse_json(text: str) -> tuple[dict | None, str | None]:
    """Pull the first JSON object out of a reply. Tolerates fences and // comments (the format shows them)."""
    if not text:
        return None, "empty reply"
    t = re.sub(r"```(?:json)?", "", text)
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j < i:
        return None, "no JSON object"
    body = re.sub(r'(?m)(^|[^:"])//[^\n]*', r"\1", t[i:j + 1])
    try:
        return json.loads(body), None
    except json.JSONDecodeError as e:
        return None, f"bad JSON: {e.msg} at {e.pos}"

# --------------------------------------------------------------------------- render + ablate

@dataclass
class Render:
    W: int
    H: int
    vm: np.ndarray            # (H, W) uint8 of 0/1/2
    errs: list[str]
    png: bytes = b""

    def image(self, scale: int = 1) -> Image.Image:
        im = Image.fromarray(TONE[self.vm])
        return im.resize((self.W * scale, self.H * scale), Image.NEAREST) if scale > 1 else im


def render_many(specs: list[dict]) -> list[Render]:
    """Render specs in one Node process (fast). Needs `npm install` in this folder once."""
    if not specs:
        return []
    if not (ROOT / "node_modules" / "@napi-rs" / "canvas").exists():
        raise RuntimeError(f"Run `npm install` once in {ROOT} (needs Node.js 18+), then re-run this cell.")
    try:
        p = subprocess.run(["node", str(ROOT / "render_cli.mjs")], input=json.dumps([{"spec": s} for s in specs]),
                           capture_output=True, text=True, encoding="utf-8")
    except FileNotFoundError:
        raise RuntimeError("Node.js is not on PATH. Install it from nodejs.org, then restart the notebook kernel.")
    if p.returncode:
        raise RuntimeError("renderer failed: " + p.stderr[-800:])
    out = p.stdout
    res = []
    for r in json.loads(out):
        vm = np.frombuffer(base64.b64decode(r["vm"]), dtype=np.uint8).reshape(r["H"], r["W"]) if r["W"] else np.zeros((1, 1), np.uint8)
        R = Render(r["W"], r["H"], vm, r["errs"])
        R.png = to_png(R.image())
        res.append(R)
    return res


def to_png(im: Image.Image) -> bytes:
    import io
    b = io.BytesIO()
    im.save(b, format="PNG")
    return b.getvalue()


def drop_pivot(spec: dict, pivot: list[str]) -> dict:
    """Same rule as the review tool's DoubleReadRenderer.dropPivot: remove layers, objects and decals by id."""
    s = json.loads(json.dumps(spec))
    s["layers"] = [L for L in s.get("layers", []) if L.get("id") not in pivot]
    for L in s["layers"]:
        if L.get("kind") == "solids":
            L["objects"] = [o for o in L.get("objects", []) if o.get("id") not in pivot]
            g = L.get("ground") or {}
            if g.get("decals"):
                g["decals"] = [d for d in g["decals"] if d.get("id") not in pivot]
    return s


def stamp(r: Render, side: int = 48) -> Image.Image:
    """Postage-stamp view (Framed Ink thumbnail / squint test): longest side = `side` px, box-filtered."""
    k = side / max(r.W, r.H)
    return r.image().resize((max(1, round(r.W * k)), max(1, round(r.H * k))), Image.BOX)

# --------------------------------------------------------------------------- what the composer sees between rounds

def layer_report(spec: dict, full: Render) -> list[str]:
    """Pixels each top-level layer owns in the final image (render without it, diff), as bbox + share of frame."""
    ids = [L["id"] for L in spec.get("layers", []) if L.get("id")]
    out = []
    for i, r in zip(ids, render_many([drop_pivot(spec, [i]) for i in ids])):
        m = full.vm != r.vm if r.vm.shape == full.vm.shape else np.ones_like(full.vm, bool)
        if not m.any():
            out.append(f"{i}: NOT VISIBLE in final image (covered, off-canvas, or same value as behind)")
            continue
        ys, xs = np.nonzero(m)
        out.append(f"{i}: visible x {xs.min()}-{xs.max()}, y {ys.min()}-{ys.max()}, {m.mean():.1%} of frame")
    return out


def grid_view(r: Render, scale: int = 3) -> Image.Image:
    """Render with a labelled pixel grid (numbered cells help models place things, as in SketchAgent)."""
    from PIL import ImageDraw
    im = r.image(scale).convert("RGB")
    d, step = ImageDraw.Draw(im), (20 if max(r.W, r.H) <= 240 else 40)
    for x in range(0, r.W, step):
        d.line([(x * scale, 0), (x * scale, r.H * scale)], fill=(220, 60, 60))
        d.text((x * scale + 2, 2), str(x), fill=(220, 60, 60))
    for y in range(0, r.H, step):
        d.line([(0, y * scale), (r.W * scale, y * scale)], fill=(220, 60, 60))
        d.text((2, y * scale + 2), str(y), fill=(220, 60, 60))
    return im


def look_sheet(full: Render, abl: Render) -> Image.Image:
    """One image: grid view | pivot removed | 48 px stamp."""
    g, a, st = grid_view(full), abl.image(3).convert("RGB"), stamp(full).convert("RGB")
    sheet = Image.new("RGB", (g.width + a.width + st.width + 40, g.height), (255, 255, 255))
    sheet.paste(g, (0, 0)); sheet.paste(a, (g.width + 20, 0)); sheet.paste(st, (g.width + a.width + 40, 0))
    return sheet

# --------------------------------------------------------------------------- deterministic checks

def ids_in(spec: dict) -> set[str]:
    ids = set()
    for L in spec.get("layers", []):
        ids.add(L.get("id"))
        for o in L.get("objects", []) or []:
            ids.add(o.get("id"))
        for d in (L.get("ground") or {}).get("decals", []) or []:
            ids.add(d.get("id"))
    return {i for i in ids if i}


def plan_fidelity(plan: dict, vm: np.ndarray) -> float | None:
    """Share of plan cells whose most common rendered value equals the planned value."""
    try:
        rows = [str(r) for r in plan["rows"]]
        gh, gw = len(rows), len(rows[0])
        P = np.array([[int(c) for c in r[:gw].ljust(gw, "1")] for r in rows])
    except Exception:
        return None
    H, W = vm.shape
    hit = 0
    for y in range(gh):
        for x in range(gw):
            cell = vm[y * H // gh:(y + 1) * H // gh or 1, x * W // gw:(x + 1) * W // gw or 1]
            hit += int(np.bincount(cell.ravel(), minlength=3).argmax() == P[y, x]) if cell.size else 0
    return hit / (gh * gw)


def checks(spec: dict, full: Render, abl: Render) -> dict:
    """Code-only checks. Each value is a fact; `flags` lists the ones that look like failures."""
    frac = np.bincount(full.vm.ravel(), minlength=3) / full.vm.size
    pivot = spec.get("pivot", [])
    missing = [p for p in pivot if p not in ids_in(spec)]
    changed = float((full.vm != abl.vm).mean()) if full.vm.shape == abl.vm.shape else None
    c = {
        "concepts": len(spec.get("concepts", [])), "pivot": pivot, "pivot_missing": missing,
        "render_errs": full.errs, "canvas": [full.W, full.H], "layers": len(spec.get("layers", [])),
        "value_share": [round(float(f), 3) for f in frac], "pivot_area": None if changed is None else round(changed, 4),
        "plan_fidelity": plan_fidelity(spec["plan"], full.vm) if spec.get("plan") else None,
    }
    flags = []
    if c["concepts"] != 2: flags.append("not two concepts")
    if not pivot: flags.append("no pivot named")
    if missing: flags.append("pivot id not in scene")
    if full.errs: flags.append("render errors")
    # Low-key and two-value (notan) frames are legitimate, so only an almost-blank frame is flagged.
    if max(frac) > 0.95: flags.append("frame is almost one value")
    if changed is not None and pivot and changed < 0.01: flags.append("pivot barely visible")
    if c["plan_fidelity"] is not None and c["plan_fidelity"] < 0.6: flags.append("render departs from plan")
    if spec.get("replacement"):  # declared replacement structure: A pieces (pivot) + setting pieces (context) that imply absent B
        ctx = spec.get("context", [])
        c.update({"shown": spec.get("shown"), "absent": spec.get("absent"), "slot": spec.get("slot"), "context": ctx})
        if not (spec.get("shown") and spec.get("absent") and spec.get("slot")): flags.append("replacement not declared")
        if not ctx: flags.append("no setting pieces")
        if [i for i in ctx if i not in ids_in(spec)]: flags.append("setting id not in scene")
        if set(ctx) & set(pivot): flags.append("piece is both A and setting")
    c["flags"] = flags
    return c

# --------------------------------------------------------------------------- decode

def distractors(concepts: list[str], live: bool = True) -> list[str]:
    r = cached_call(HELPER, DISTRACT.format(a=concepts[0], b=concepts[1]), live=live)
    d, _ = parse_json(r["text"]) if r else (None, None)
    return [str(x) for x in (d or {}).get("d", [])][:6]


def decode(png: bytes, concepts: list[str], distract: list[str], mode: str = "per_subject",
           seed: int = 0, live: bool = True) -> dict | None:
    """Blind decode: the decoder sees only the image and shuffled options, never the brief or intention.

    mode "mcq2" = the sandbox's 2-of-8 question. mode "per_subject" = one call per concept with the
    other concept removed from the options and a "none" escape, so each reading must stand on its own.
    Returns {"decoder", "mode", "answers": {concept: bool}, "first_look", "picks"} or None offline.
    """
    rng = random.Random(seed)
    if mode == "mcq2":
        opts = concepts + distract
        rng.shuffle(opts)
        r = cached_call(DECODER, DECODE_MCQ2.format(opts=", ".join(json.dumps(o) for o in opts)), png, live=live)
        if r is None:
            return None
        d, err = parse_json(r["text"])
        picks = [str(x).lower() for x in (d or {}).get("picks", [])]
        return {"decoder": DECODER, "mode": mode, "first_look": (d or {}).get("first_look", err),
                "picks": picks, "answers": {c: c.lower() in picks for c in concepts}}
    answers, picks, first = {}, [], []
    for c in concepts:
        opts = [c] + distract[:5]
        rng.shuffle(opts)
        opts.append("none of these")
        r = cached_call(DECODER, DECODE_ONE.format(opts=", ".join(json.dumps(o) for o in opts)), png, live=live)
        if r is None:
            return None
        d, err = parse_json(r["text"])
        p = str((d or {}).get("pick", "")).lower()
        answers[c], picks = p == c.lower(), picks + [p]
        first.append((d or {}).get("first_look", err))
    return {"decoder": DECODER, "mode": mode, "first_look": first[0] if first else "", "picks": picks, "answers": answers}

def _ask(prompt: str, opts: list[str], png: bytes, rng, live: bool):
    opts = list(opts)
    rng.shuffle(opts)
    opts.append("none of these")
    r = cached_call(DECODER, prompt.format(opts=", ".join(json.dumps(o) for o in opts)), png, live=live)
    if r is None:
        return None
    d, err = parse_json(r["text"])
    return str((d or {}).get("pick", "")).lower(), (d or {}).get("first_look", err)


def decode_replacement(png: bytes, shown: str, absent: str, distract: list[str], ablated: bool = False,
                       seed: int = 0, live: bool = True) -> dict | None:
    """Blind replacement decode (decoder never sees brief, intention or which option is which).
    drawn = which ONE object is drawn (options: A, B, 4 distractors). slot = what NORMALLY belongs in the setting's slot
    (options: A, B, 4 distractors). Full render passes if drawn==A and slot==B. With A removed: drawn!=A and slot==B."""
    rng = random.Random(seed)
    opts = [shown, absent] + distract[:4]
    q1 = _ask(DECODE_DRAWN, opts, png, rng, live)
    q2 = _ask(DECODE_SLOT, opts, png, rng, live)
    if q1 is None or q2 is None:
        return None
    s, b = shown.lower(), absent.lower()
    answers = ({"shown_gone": q1[0] != s, "slot_kept": q2[0] == b} if ablated else
               {"shown_read": q1[0] == s, "absent_not_drawn": q1[0] != b, "absent_inferred": q2[0] == b})
    return {"decoder": DECODER, "mode": "replacement", "first_look": q1[1], "slot_look": q2[1],
            "picks": [q1[0], q2[0]], "answers": answers}

# --------------------------------------------------------------------------- one composition, end to end

@dataclass
class Item:
    id: str
    brief: str
    prompt_version: str
    spec: dict | None
    raw: str = ""
    parse_error: str | None = None
    composer: str = "saved"
    usage: dict = field(default_factory=dict)
    meta: dict = field(default_factory=dict)
    full: Render | None = None
    abl: Render | None = None
    checks: dict = field(default_factory=dict)
    distract: list[str] = field(default_factory=list)
    decode: dict | None = None
    ablate_decode: dict | None = None
    stamp_decode: dict | None = None


def compose(brief_id: str, brief: str, version: str, sample: int = 0, live: bool = True, effort: str = "medium",
            meta: dict | None = None) -> Item:
    r = cached_call(COMPOSER, compose_prompt(version, brief), sample=sample, effort=effort, live=live)
    iid = f"{brief_id}-{version}-{sample}"
    meta = {"brief_id": brief_id, "sample": sample, "effort": effort, **(meta or {})}
    if r is None:
        return Item(iid, brief, version, None, parse_error="offline: not in cache", composer=COMPOSER, meta=meta)
    spec, err = parse_json(r["text"])
    if spec is not None:
        spec["brief"] = brief
    if r.get("stop_reason") not in (None, "end_turn"):
        err = (err or "") + f" (stop_reason {r['stop_reason']})"
    return Item(iid, brief, version, spec, raw=r["text"], parse_error=err, composer=COMPOSER,
                usage={**r.get("usage", {}), "cached": r.get("cached")}, meta=meta)


def from_saved(s: dict, version: str = "saved") -> Item:
    """Wrap a hand-made or earlier spec (fixtures/saved_samples.json) so it runs through the same stages."""
    return Item(s["id"], s.get("brief", ""), version, s, raw=json.dumps(s), distract=s.get("distractors", []))


def compose_loop(brief_id: str, brief: str, rounds: int = 3, sample: int = 0, live: bool = True,
                 effort: str = "medium", meta: dict | None = None) -> Item:
    """v3_loop: ideate -> compose -> up to `rounds` x (render, blind first look, revise). Stops early on "done".

    The first look comes from a fresh call that sees only the image (no brief, no intention), so the composer
    hears what a stranger reads instead of what it meant. That call is the composer model, not the decoder,
    so the loop never optimises against the grader.
    """
    iid = f"{brief_id}-v3_loop-{sample}"
    meta = {"brief_id": brief_id, "sample": sample, "effort": effort, "rounds": [], **(meta or {})}
    r = cached_call(COMPOSER, IDEATE.format(brief=brief), sample=sample, effort=effort, live=live)
    if r is None:
        return Item(iid, brief, "v3_loop", None, parse_error="offline: not in cache", composer=COMPOSER, meta=meta)
    idea_json, err = parse_json(r["text"])
    usage = dict(r.get("usage", {}))
    try:
        idea = idea_json["candidates"][int(idea_json.get("pick", 0))]
    except Exception:
        return Item(iid, brief, "v3_loop", None, raw=r["text"], parse_error=f"ideate: {err or 'no pick'}", composer=COMPOSER, meta=meta)
    meta["idea"] = idea_json
    r = cached_call(COMPOSER, PROMPTS["v3_loop"].replace("{brief}", brief).replace("{idea}", json.dumps(idea)),
                    sample=sample, effort=effort, live=live)
    if r is None:
        return Item(iid, brief, "v3_loop", None, parse_error="offline: not in cache", composer=COMPOSER, meta=meta)
    spec, err = parse_json(r["text"])
    raw = r["text"]
    for k in ("in", "out"):
        usage[k] = usage.get(k, 0) + r.get("usage", {}).get(k, 0)
    for rnd in range(rounds):
        if spec is None:
            break
        full, abl = render_many([spec, drop_pivot(spec, spec.get("pivot", []))])
        sheet = to_png(look_sheet(full, abl))
        fl = cached_call(COMPOSER, FIRST_LOOK, sheet, effort="low", live=live)
        if fl is None:
            break
        first = (parse_json(fl["text"])[0] or {}).get("first_look", fl["text"][:200])
        concepts = (spec.get("concepts") or ["?", "?"]) + ["?", "?"]
        prompt = REVISE.format(brief=brief, intention=spec.get("intention", ""), a=concepts[0], b=concepts[1],
                               pivot=spec.get("pivot", []), first_look=first, report="\n".join(layer_report(spec, full)),
                               flags=", ".join(checks(spec, full, abl)["flags"]) or "none",
                               scene=json.dumps({k: v for k, v in spec.items() if k != "brief"}))
        rv = cached_call(COMPOSER, prompt, sheet, sample=sample, effort=effort, live=live)
        if rv is None:
            break
        for k in ("in", "out"):
            usage[k] = usage.get(k, 0) + fl.get("usage", {}).get(k, 0) + rv.get("usage", {}).get(k, 0)
        out, err2 = parse_json(rv["text"])
        new = (out or {}).get("scene")
        meta["rounds"].append({"round": rnd + 1, "first_look": first, "problems": (out or {}).get("problems", []),
                               "done": bool((out or {}).get("done")), "spec_before": spec, "error": err2})
        if isinstance(new, dict) and new.get("layers"):
            spec, raw = new, rv["text"]
        if (out or {}).get("done"):
            break
    if spec is not None:
        spec["brief"] = brief
    return Item(iid, brief, "v3_loop", spec, raw=raw, parse_error=err, composer=COMPOSER, usage=usage, meta=meta)


def evaluate(items: list[Item], decode_mode: str = "per_subject", do_decode: bool = True,
             stamp_decode: bool = False, live: bool = True) -> list[Item]:
    """Render, ablate and check every parsed item (one Node call), then decode if allowed."""
    ok = [it for it in items if it.spec]
    rs = render_many([it.spec for it in ok] + [drop_pivot(it.spec, it.spec.get("pivot", [])) for it in ok])
    for i, it in enumerate(ok):
        it.full, it.abl = rs[i], rs[len(ok) + i]
        it.checks = checks(it.spec, it.full, it.abl)
        concepts = it.spec.get("concepts", [])
        if not do_decode or len(concepts) != 2:
            continue
        it.distract = it.distract or it.spec.get("distractors") or distractors(concepts, live=live)
        if not it.distract:
            continue
        if decode_mode == "replacement" or it.spec.get("replacement"):
            A, B = it.spec.get("shown", concepts[0]), it.spec.get("absent", concepts[1])
            it.decode = decode_replacement(it.full.png, A, B, it.distract, live=live)
            if it.spec.get("pivot"):
                it.ablate_decode = decode_replacement(it.abl.png, A, B, it.distract, ablated=True, live=live)
            continue
        it.decode = decode(it.full.png, concepts, it.distract, decode_mode, live=live)
        if it.spec.get("pivot"):
            it.ablate_decode = decode(it.abl.png, concepts, it.distract, decode_mode, live=live)
        if stamp_decode:
            it.stamp_decode = decode(to_png(stamp(it.full)), concepts, it.distract, decode_mode, live=live)
    return items


def grade(it: Item) -> dict:
    """Clarity = every concept decoded on the full render. Fusion = clear, and removing the pivot breaks a reading."""
    if it.spec is None:
        return {"pass": False, "score": "parse_fail", "detail": it.parse_error}
    if it.decode is None:
        return {"pass": None, "score": "not decoded", "detail": "checks only: " + (", ".join(it.checks.get("flags", [])) or "no flags")}
    if it.decode.get("mode") == "replacement":
        full_ok = all(it.decode["answers"].values())
        abl_ok = it.ablate_decode is not None and all(it.ablate_decode["answers"].values())
        return {"pass": bool(full_ok and abl_ok), "score": {"clarity": it.decode["answers"]["shown_read"], "fusion": None,
                "replacement": bool(full_ok and abl_ok), **it.decode["answers"], **((it.ablate_decode or {}).get("answers") or {})},
                "detail": f"replacement by {it.decode['decoder']}; flags: {', '.join(it.checks.get('flags', [])) or 'none'}"}
    clear = all(it.decode["answers"].values())
    fused = clear and it.ablate_decode is not None and not all(it.ablate_decode["answers"].values())
    return {"pass": bool(clear and fused), "score": {"clarity": clear, "fusion": fused,
            "stamp": None if it.stamp_decode is None else all(it.stamp_decode["answers"].values())},
            "detail": f"{it.decode['mode']} by {it.decode['decoder']}; flags: {', '.join(it.checks.get('flags', [])) or 'none'}"}

# --------------------------------------------------------------------------- traces for eval-notebook

def to_trace(it: Item, experiment: str | None = None) -> dict:
    s = it.spec or {}
    spec = {k: s[k] for k in ("canvas", "background", "layers") if k in s}
    meta = {k: v for k, v in it.meta.items() if k not in ("rounds", "idea")}
    loop = {"idea": it.meta.get("idea"), "rounds": it.meta.get("rounds")} if "rounds" in it.meta else None
    return {
        "id": it.id, "eval": "doubleread", "model": it.composer, "condition": it.prompt_version,
        "experiment": experiment or it.prompt_version,
        "summary": f"{it.brief}  [{' + '.join(s.get('concepts', []))}]",
        "input": {"brief": it.brief, "concepts": s.get("concepts", []), "distractors": it.distract,
                  "prompt_version": it.prompt_version},
        "output": {"spec": spec, "pivot": s.get("pivot", []), "intention": s.get("intention"),
                   "decode": it.decode, "ablate_decode": it.ablate_decode, "stamp_decode": it.stamp_decode,
                   "rarity": None, "plan": s.get("plan"), "checks": it.checks, "raw": it.raw,
                   "parse_error": it.parse_error, "usage": it.usage, "loop": loop},
        "grader": grade(it),
        "meta": {**meta, "n_rounds": len(loop["rounds"]) if loop else 0, "layers": len(s.get("layers", [])), "has_solids": any(L.get("kind") == "solids" for L in s.get("layers", [])),
                 "flags": len(it.checks.get("flags", []))},
    }


def write_run(items: list[Item], name: str, review_app: Path | None = None) -> Path:
    """Write runs/<name>/traces.jsonl plus PNGs; optionally copy traces into <review_app>/data/doubleread-<name>/ (review_app = the eval-notebook folder)."""
    d = ROOT / "runs" / name
    d.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(to_trace(it, name)) for it in items]
    (d / "traces.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for it in items:
        if it.full:
            (d / f"{it.id}.png").write_bytes(to_png(it.full.image(2)))
            (d / f"{it.id}_ablate.png").write_bytes(to_png(it.abl.image(2)))
        for r in it.meta.get("rounds", []) if it.meta.get("rounds") and "stage" in it.meta["rounds"][0] else []:
            sc = r["spec_before"] if isinstance(r["spec_before"], list) else [r["spec_before"]]
            try:
                rs = render_many(sc)
                img = contact_sheet(rs, [str(x.get("id", i)) for i, x in enumerate(sc)]) if r["stage"] == "thumbnails" else \
                    look_sheet(rs[0], render_many([drop_pivot(sc[0], sc[0].get("pivot", []))])[0])
                (d / f"{it.id}_s{r['round']}_{r['stage']}.png").write_bytes(to_png(img))
            except Exception as e:
                print(f"could not draw {it.id} stage {r['round']}: {e}")
    if review_app:
        rd = Path(review_app) / "data" / f"doubleread-{name}"
        rd.mkdir(parents=True, exist_ok=True)
        (rd / "traces.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return d


def summary_rows(items: list[Item]) -> list[dict]:
    rows = []
    for it in items:
        g = grade(it)
        sc = g["score"] if isinstance(g["score"], dict) else {}
        rows.append({"id": it.id, "prompt": it.prompt_version, "parsed": it.spec is not None,
                     "flags": "; ".join(it.checks.get("flags", [])), "plan_fit": it.checks.get("plan_fidelity"),
                     "pivot_area": it.checks.get("pivot_area"), "clarity": sc.get("clarity"), "fusion": sc.get("fusion"), "replacement": sc.get("replacement"),
                     "pass": g["pass"]})
    return rows

# --------------------------------------------------------------------------- composition analysis (the "analyze" part of the render tool)

def _components(mask: np.ndarray) -> list[int]:
    """Sizes of 4-connected components of a boolean mask (pure numpy/python, fine at <=96 px)."""
    H, W = mask.shape
    seen = np.zeros_like(mask, bool)
    sizes = []
    for y0 in range(H):
        for x0 in range(W):
            if mask[y0, x0] and not seen[y0, x0]:
                stack, n = [(y0, x0)], 0
                seen[y0, x0] = True
                while stack:
                    y, x = stack.pop()
                    n += 1
                    for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                        if 0 <= yy < H and 0 <= xx < W and mask[yy, xx] and not seen[yy, xx]:
                            seen[yy, xx] = True
                            stack.append((yy, xx))
                sizes.append(n)
    return sizes


def _small(vm: np.ndarray, side: int = 64) -> np.ndarray:
    """Downsample a value map by majority vote so the analysis reads masses, not pixels."""
    H, W = vm.shape
    k = side / max(H, W)
    h, w = max(1, round(H * k)), max(1, round(W * k))
    out = np.zeros((h, w), np.uint8)
    for y in range(h):
        for x in range(w):
            c = vm[y * H // h:max(y * H // h + 1, (y + 1) * H // h), x * W // w:max(x * W // w + 1, (x + 1) * W // w)]
            out[y, x] = np.bincount(c.ravel(), minlength=3).argmax()
    return out


def analyze(spec: dict, full: Render) -> dict:
    """Composition metrics a designer would eyeball, computed from the exact value map.

    masses: big connected value shapes at 64 px (>=1% of frame) -> how many things the eye must read.
    edge_density: share of pixels at a value boundary at 64 px -> busy vs simple.
    path_cmds: SVG path commands per layer -> drawing effort spent.
    hot_spot: the cell (of a 6x6 grid) with the most value contrast, as x/y fractions -> where the eye goes first;
              on_pivot says whether that spot is on the pivot, which is where Framed Ink says it should be.
    weight_offset: centre of the dark mass relative to the frame centre (-0.5..0.5) -> balance.
    aspect: canvas w/h.
    """
    vm = full.vm
    sm = _small(vm)
    total = sm.size
    masses = []
    for v in (0, 1, 2):
        for n in _components(sm == v):
            if n / total >= 0.01:
                masses.append(round(n / total, 3))
    masses.sort(reverse=True)
    edges = (np.diff(sm, axis=0) != 0).sum() + (np.diff(sm, axis=1) != 0).sum()
    g = 6
    H, W = vm.shape
    best, cell = -1.0, (0, 0)
    for gy in range(g):
        for gx in range(g):
            c = vm[gy * H // g:(gy + 1) * H // g, gx * W // g:(gx + 1) * W // g].astype(float)
            if c.size:
                sc = (c == 0).mean() * (c == 2).mean()  # dark next to light = contrast
                if sc > best:
                    best, cell = sc, (gx, gy)
    hx, hy = (cell[0] + 0.5) / g, (cell[1] + 0.5) / g
    on_pivot = None
    pivot = spec.get("pivot", [])
    if pivot:
        abl = render_many([drop_pivot(spec, pivot)])[0]
        if abl.vm.shape == vm.shape:
            pm = vm != abl.vm
            ys, xs = np.nonzero(pm)
            if len(xs):
                on_pivot = bool(xs.min() <= hx * W <= xs.max() + W / g and ys.min() <= hy * H <= ys.max() + H / g)
    ys, xs = np.nonzero(vm == 0)
    off = [round(float(xs.mean() / W - 0.5), 2), round(float(ys.mean() / H - 0.5), 2)] if len(xs) else [0, 0]
    cmds = {L.get("id", "?"): len(re.findall(r"[MLHVCSQTAZmlhvcsqtaz]", L.get("d", ""))) for L in spec.get("layers", []) if L.get("kind") == "flat"}
    return {"aspect": round(full.W / full.H, 2), "masses": len(masses), "largest_mass": masses[0] if masses else 0,
            "mass_sizes": masses[:8], "edge_density": round(float(edges) / total, 3), "path_cmds": cmds,
            "hot_spot": [round(hx, 2), round(hy, 2)], "hot_spot_on_pivot": on_pivot, "weight_offset": off,
            "value_share": [round(float(f), 3) for f in np.bincount(vm.ravel(), minlength=3) / vm.size]}


def notan_mask(full: Render, side: int = 32) -> np.ndarray:
    im = Image.fromarray((full.vm == 0).astype(np.uint8) * 255).resize((side, side), Image.BOX)
    return np.asarray(im) > 127


def thumbnail_diversity(renders: list[Render]) -> list[tuple[int, int, float]]:
    """Pairs of thumbnails whose dark-mass layouts overlap (IoU at 32x32, ignoring aspect) above 0.6."""
    ms = [notan_mask(r) for r in renders]
    out = []
    for i in range(len(ms)):
        for j in range(i + 1, len(ms)):
            u = (ms[i] | ms[j]).sum()
            iou = float((ms[i] & ms[j]).sum() / u) if u else 1.0
            if iou > 0.6:
                out.append((i, j, round(iou, 2)))
    return out


def contact_sheet(renders: list[Render], labels: list[str], height: int = 150) -> Image.Image:
    """Thumbnails side by side at the same height, like a storyboard artist's sheet (aspect ratios stay true)."""
    from PIL import ImageDraw
    ims = [r.image().resize((max(1, round(r.W * height / r.H)), height), Image.NEAREST).convert("RGB") for r in renders]
    W = sum(i.width for i in ims) + 16 * (len(ims) + 1)
    sheet = Image.new("RGB", (W, height + 36), (255, 255, 255))
    d, x = ImageDraw.Draw(sheet), 16
    for im, lab in zip(ims, labels):
        sheet.paste(im, (x, 26))
        d.rectangle([x - 1, 25, x + im.width, 26 + height], outline=(0, 0, 0))
        d.text((x, 6), lab, fill=(0, 0, 0))
        x += im.width + 16
    return sheet

# --------------------------------------------------------------------------- v4_staged: coarse-to-fine agent with a render tool
# Framed Ink / storyboard process: many abstract notan thumbnails at different frames -> pick one -> value masses
# -> develop silhouettes and detail. The model calls `render` whenever it wants to look; every render returns the
# picture plus the composition analysis, and the tool enforces the stage rules so the model cannot skip thumbnails.

STAGED_SYSTEM = """You are a poster designer and storyboard artist working the way Marcos Mateu-Mestre (Framed Ink) and Shigeo Fukuda work: think in big value shapes first, details last.
You draw with scene JSON in this format:
""" + _V2_FORMAT + """

Work in stages, using the render tool to look at your work as often as you need:
1. thumbnails: 4-6 ABSTRACT compositions, deliberately different from each other: different canvas shapes (use at least 3 aspect ratios, e.g. 2.35:1 cinema, 16:9, 1:1, 2:3, 1:2), different camera ideas (point of view, frame within a frame, silhouette against light, extreme low/high angle, conceal and reveal, top-down), different placement of the hottest spot. Two values only (0 and 2), at most 6 flat layers each, no detail: these are notan studies like the small boxes under a storyboard panel. Give each an "id" and an "idea" sentence.
2. masses: pick the one thumbnail with the most surprising way to make one form read as both things, and block it in with three values and big shapes (set "from_thumbnail").
3. develop: refine silhouettes until each reading is clear on its own, the pivot carries both, and the hottest spot (strongest dark-light contrast) sits on the pivot. Add detail only where it helps a reading. Change the canvas if the composition needs it.
Then call submit with the final scene. Use the analysis numbers and the grid for positions; trust the picture over your intention."""

REPLACEMENT_DEF = """
What you are making: a REPLACEMENT visual metaphor.
- Visual rhetoric distinguishes three structures (Phillips & McQuarrie 2004, "Beyond Visual Metaphor", Marketing Theory):
  juxtaposition = the two things shown side by side (a simile; weakest);
  fusion = the two things physically merged into one impossible hybrid object (Forceville's "hybrid");
  replacement = only ONE thing is shown, standing in the place where the other thing belongs; the absent thing is
  never drawn and the viewer infers it from the slot it occupies and the context around it. Replacement is the most
  complex structure and gives the biggest "aha" when it works. Do not make a juxtaposition or a fusion.
- The context is what makes it readable (van Enschot, van Hooijdonk & Bronkhorst 2022, Int. J. of Advertising):
  putting the shown thing INSIDE the absent thing's usual setting is processed most easily and liked most
  (their example: a diamond sitting on a toothbrush where the toothpaste should be; toothpaste is never shown).
  A shown thing on an empty background, or the absent thing's setting missing, is much harder to read.
- Forceville calls this a contextual metaphor: "It is the visual context that allows the spectator to infer the
  identity of the source." Every context cue must be visible as a silhouette in three values.
- Meaning operation, from least to most rich (Phillips & McQuarrie): connection (A goes with B) < similarity
  (A is like B) < opposition (A is not like B / reverses B). Prefer similarity or opposition, tied to the brief.
- Classic examples: Shigeo Fukuda, Victory 1945 (a shell flying back INTO the cannon's mouth, the slot where it
  should leave from); the FedEx arrow (an arrow where the gap between letters should be).
- In this task the pivot is the shown thing that sits in the slot. Concept A = the thing shown; concept B = the
  absent thing the slot implies. Both must be nameable by a stranger: A by its silhouette, B by the setting.
  Removing the pivot should leave the setting with an empty slot, so the A reading disappears.
- For every thumbnail "idea", say: shown thing (A), absent thing (B), the slot and context cues that imply B,
  and the operation (connection, similarity or opposition)."""

STAGED_USER = 'Brief: "{brief}". Invent a visual blend for it: one form (the pivot) that reads as two different things at once and says something about the brief. Avoid the most obvious stock icon. Start with thumbnails.'

# Replacement task (v4k_kit): no "blend" wording; the composer must choose an absent B, draw B's setting, and put A in B's slot.
REPLACE_USER = ('Brief: "{brief}". Make a REPLACEMENT visual metaphor for it: choose an object B whose usual place is easy to recognize, '
                'draw that place (its setting) but leave B out, and put a different object A exactly where B belongs, so the viewer '
                'sees A and infers B from the slot. A in B\'s place must say something about the brief. Do not draw B, do not merge A and B '
                'into one hybrid, and do not put them side by side. Avoid the most obvious stock image. Start with thumbnails.')

STAGED_TOOLS = [
    {"name": "render", "description": "Render scenes and get them back as an image plus composition analysis (masses, edge density, hot spot and whether it is on the pivot, balance, per-layer visibility). Stage rules are checked; a violation returns an error instead of a render.",
     "input_schema": {"type": "object", "properties": {
         "stage": {"type": "string", "enum": ["thumbnails", "masses", "develop"]},
         "scenes": {"type": "array", "items": {"type": "object"}, "description": "thumbnails: 4-6 scenes; masses/develop: exactly 1"},
         "note": {"type": "string", "description": "what you are testing with this render"}},
         "required": ["stage", "scenes"]}},
    {"name": "submit", "description": "Submit the final scene (must include intention, concepts, pivot, canvas, background, layers).",
     "input_schema": {"type": "object", "properties": {"scene": {"type": "object"}, "why": {"type": "string"}}, "required": ["scene"]}},
]


def _values_used(spec: dict) -> set:
    vals = {spec.get("background", 1)}
    for L in spec.get("layers", []):
        if L.get("kind") == "flat":
            vals.add(L.get("v", 1))
        else:
            vals.update({0, 1, 2})
    return vals


def stage_errors(stage: str, scenes: list, state: dict) -> list[str]:
    errs = []
    if not scenes or not all(isinstance(s, dict) for s in scenes):
        return ["scenes must be a non-empty list of scene objects"]
    if stage == "thumbnails":
        if not 4 <= len(scenes) <= 6:
            errs.append("thumbnails needs 4-6 scenes")
        aspects = {round((s.get("canvas", {}).get("w", 120) or 120) / (s.get("canvas", {}).get("h", 160) or 160), 1) for s in scenes}
        if len(aspects) < 3:
            errs.append(f"use at least 3 different canvas aspect ratios (got {sorted(aspects)})")
        for i, s in enumerate(scenes):
            if len(s.get("layers", [])) > 6:
                errs.append(f"thumbnail {s.get('id', i)}: more than 6 layers; keep it abstract")
            if any(L.get("kind") != "flat" for L in s.get("layers", [])):
                errs.append(f"thumbnail {s.get('id', i)}: flat layers only")
            if not _values_used(s) <= {0, 2}:
                errs.append(f"thumbnail {s.get('id', i)}: two values only (0 and 2)")
    else:
        if len(scenes) != 1:
            errs.append(f"{stage} takes exactly 1 scene")
        if not state["thumbnails"]:
            errs.append("render thumbnails first")
        if stage == "develop" and not state["masses"]:
            errs.append("block in masses first")
        if stage == "masses" and len(scenes[0].get("layers", [])) > 14:
            errs.append("masses: at most 14 layers; big shapes only")
    return errs


def run_render_tool(stage: str, scenes: list, state: dict) -> list[dict]:
    """Executes one render tool call; returns tool_result content blocks (image + text)."""
    errs = stage_errors(stage, scenes, state)
    if errs:
        return [{"type": "text", "text": "Not rendered: " + "; ".join(errs)}]
    if state["renders"] >= state["max_renders"]:
        return [{"type": "text", "text": "Render budget used up. Call submit with your best scene now."}]
    state["renders"] += 1
    if stage == "thumbnails":
        rs = render_many(scenes)
        state["thumbnails"].extend(scenes)
        img = contact_sheet(rs, [str(s.get("id", i)) for i, s in enumerate(scenes)])
        lines = []
        for s, r in zip(scenes, rs):
            a = analyze(s, r)
            lines.append(f"{s.get('id')}: aspect {a['aspect']}, {a['masses']} masses (largest {a['largest_mass']}), "
                         f"edge density {a['edge_density']}, hot spot at {a['hot_spot']} (on pivot: {a['hot_spot_on_pivot']}), "
                         f"dark-mass centre offset {a['weight_offset']}" + (f", errors: {r.errs}" if r.errs else ""))
        sim = thumbnail_diversity(rs)
        if sim:
            lines.append("Similar dark-mass layouts (index pairs, IoU): " + str(sim))
        state["log"].append({"stage": stage, "scenes": scenes, "analysis": lines})
        return [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.standard_b64encode(to_png(img)).decode()}},
                {"type": "text", "text": "\n".join(lines)}]
    s = scenes[0]
    full, abl = render_many([s, drop_pivot(s, s.get("pivot", []))])
    a = analyze(s, full)
    state["masses" if stage == "masses" else "develop"].append(s)
    text = (f"Analysis: {json.dumps(a)}\nFlags: {', '.join(checks(s, full, abl)['flags']) or 'none'}\n"
            f"Layers in the final image:\n" + "\n".join(layer_report(s, full)) +
            "\nImage: left = render with grid in canvas px, middle = pivot removed, right = 48 px stamp.")
    state["log"].append({"stage": stage, "scenes": [s], "analysis": [text]})
    return [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.standard_b64encode(to_png(look_sheet(full, abl))).decode()}},
            {"type": "text", "text": text}]


STAGED_VERSIONS = {"v4_staged": "", "v4r_replacement": REPLACEMENT_DEF}


def compose_staged(brief_id: str, brief: str, sample: int = 0, max_renders: int = 8, max_turns: int = 14,
                   live: bool = True, effort: str = "medium", meta: dict | None = None, version: str = "v4_staged") -> Item:
    """Staged agent run (v4_staged, or v4r_replacement = same + the replacement-metaphor definition in the system prompt).
    The whole run is cached by (brief, sample, model, effort, prompts) in runs/cache."""
    system = STAGED_SYSTEM + STAGED_VERSIONS[version]
    iid = f"{brief_id}-{version}-{sample}"
    meta = {"brief_id": brief_id, "sample": sample, "effort": effort, **(meta or {})}
    user_t = REPLACE_USER if version == "v4r_replacement" else STAGED_USER  # v4_staged keeps the original blend wording
    key = _key("staged", COMPOSER, system, user_t, brief, sample, effort, max_renders)
    path = CACHE / f"run_{key}.json"
    if path.exists():
        rec = json.loads(path.read_text(encoding="utf-8"))
    else:
        client = composer_client(COMPOSER) if live else None
        if client is None:
            return Item(iid, brief, version, None, parse_error="offline: not in cache", composer=COMPOSER, meta=meta)
        state = {"renders": 0, "max_renders": max_renders, "thumbnails": [], "masses": [], "develop": [], "log": []}
        messages = [{"role": "user", "content": user_t.format(brief=brief)}]
        transcript, final, why, usage = [], None, "", {"in": 0, "out": 0}
        nudged = False
        for _ in range(max_turns):
            if SPEND["usd"] >= SPEND["max_usd"]:
                raise BudgetExceeded(f"spent ${SPEND['usd']:.2f}")
            # cache_control: each turn re-sends the growing conversation (with images); caching bills repeats at ~10%.
            msg = agent_turn(client, COMPOSER, system=system, tools=STAGED_TOOLS, messages=messages, effort=effort)
            cr = getattr(msg.usage, "cache_read_input_tokens", 0) or 0
            u = {"in": msg.usage.input_tokens + (getattr(msg.usage, "cache_creation_input_tokens", 0) or 0) + cr // 10,
                 "out": msg.usage.output_tokens}  # cache reads counted at 1/10 for the spend estimate
            usage = {k: usage[k] + u[k] for k in usage}
            SPEND["usd"] += usd(COMPOSER, u)
            SPEND["calls"] += 1
            messages.append({"role": "assistant", "content": msg.content})
            transcript.append([b.model_dump() for b in msg.content if b.type in ("text", "tool_use", "thinking")])
            if msg.stop_reason != "tool_use":
                # answered in plain text without a tool call: remind once to use the tools, then stop
                if not nudged and msg.stop_reason == "end_turn" and final is None:
                    nudged = True
                    messages.append({"role": "user", "content": "Use the render tool for each stage, then call submit with the final scene."})
                    transcript.append([{"type": "text", "text": "[harness] Use the render tool for each stage, then call submit with the final scene."}])
                    continue
                break
            results = []
            for b in msg.content:
                if b.type != "tool_use":
                    continue
                if b.name == "submit":
                    final, why = b.input.get("scene"), b.input.get("why", "")
                    results.append({"type": "tool_result", "tool_use_id": b.id, "content": "Submitted."})
                else:
                    try:
                        content = run_render_tool(b.input.get("stage", ""), b.input.get("scenes", []), state)
                    except Exception as e:  # a bad scene must not kill the run; the model sees the error
                        content = [{"type": "text", "text": f"Render failed: {e}"}]
                    results.append({"type": "tool_result", "tool_use_id": b.id, "content": content})
            messages.append({"role": "user", "content": results})
            if final is not None:
                break
        if final is None:  # fall back to the last scene it looked at
            final = (state["develop"] or state["masses"] or [None])[-1]
        rec = {"final": final, "why": why, "stages": state["log"], "renders": state["renders"],
               "transcript": transcript, "usage": usage}
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    spec = rec["final"]
    meta["run_cache"] = path.name  # drtrace.from_staged_record rebuilds the full agent trace from this file
    if isinstance(spec, dict):
        spec["brief"] = brief
    meta.update({"rounds": [{"round": i + 1, "stage": s["stage"], "first_look": "", "problems": s["analysis"], "done": False,
                             "spec_before": s["scenes"][0] if len(s["scenes"]) == 1 else s["scenes"]} for i, s in enumerate(rec["stages"])],
                 "idea": {"why": rec.get("why"), "renders": rec.get("renders")}})
    return Item(iid, brief, version, spec if isinstance(spec, dict) else None, raw=json.dumps(rec["transcript"])[:20000],
                parse_error=None if isinstance(spec, dict) else "no scene submitted", composer=COMPOSER, usage=rec["usage"], meta=meta)
