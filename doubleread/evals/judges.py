"""Binary LLM judges for DoubleRead failure modes that code checks cannot see.

Design (AI Evals FAQ style)
---------------------------
* One judge per failure mode, each a pass/fail verdict (no Likert scores), so agreement with human
  labels can be measured directly (TPR/TNR on evals/human_modes.json labels).
* The judge writes its reasoning BEFORE the verdict: every prompt asks for JSON
  {"first_look"?: ..., "reasoning": "...", "pass": true|false} with "pass" last.
* Each prompt carries short, written calibration examples taken from human-labelled failures and
  passes (descriptions only, no images), so the bar is anchored to what people actually rejected.
* Judges see only what they need: `on_brief` gets the image and the brief, never the agent's own
  intention or claim, so it cannot be talked into a reading the poster does not show.
* Prompts are versioned in PROMPTS; never edit a version in place, add a new key. Each verdict
  records the prompt version and the model.

Judges
------
a_legible      image + claimed A: is the shown object A recognisable without being told (blind first look,
               then told the intent; strict)?
on_brief       image + brief: does a viewer told the brief see the poster make that point with the right stance?
kept_best_idea text only: did the agent keep a stock cliche over clearly better, feasible early ideas in its
               thumbnail notes? (None when there are no notes)

Every judge returns {"pass": bool|None, "detail": str, "raw": dict|None, "usd": float, "prompt_version": str,
"model": str}. pass is None when the judge does not apply (no spec / no notes), when offline (no
ANTHROPIC_API_KEY and nothing cached), or when the reply cannot be parsed.

Cost
----
Default model claude-sonnet-5-5 ($2 / $10 per M tokens in/out, drlib.PRICE). Roughly 1600 input tokens
per image call (3x-upscaled poster + prompt), 1200 per text call, ~350 output tokens: about $0.0067 per
image call and $0.0059 per text call, so ~$0.02 per item for all three judges, ~$2 per 100 items.
Use estimate_usd(items, judges) before running. Calls go through drlib.cached_call, so reruns are free
and drlib.SPEND["max_usd"] (env DR_MAX_USD) caps spend (raises drlib.BudgetExceeded).
Override the model with env DR_JUDGE.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import drlib  # noqa: E402

MODEL = drlib.MODEL_ALIASES.get(os.environ.get("DR_JUDGE", ""), os.environ.get("DR_JUDGE", "claude-sonnet-5-5"))
VERSION = "v1"
MAX_TOKENS = 4000
EST_TOKENS = {"image_in": 1600, "text_in": 1200, "out": 350}

_POSTER = ("The image is a small poster drawn only in flat shapes of three tones (dark, mid, light), shown "
           "enlarged. ")

PROMPTS = {
    "v1": {
        "a_legible": _POSTER + """Answer in two steps.

Step 1 (first_look): before reading anything else below, say in one or two sentences what a stranger
would see in this poster, with no hint. Name the objects you actually recognise.

Step 2: you are now told the designer's intent. The designer meant the poster to show "{shown}",
placed where "{absent}" normally belongs ({slot}).

Question: is "{shown}" recognisable as that specific object WITHOUT being told? Be strict.
- pass only if your first look (or any stranger's) would name it, or something specific enough that
  the intended object is clearly the same thing.
- fail if you only accept it because you were told, or if it reads as a generic block, blob, bar,
  stick, window or abstract shape.
- The object being simple or stylised is fine; being ambiguous is not.

Calibration from human reviewers:
- FAIL: a teabag drawn as a plain dark block hanging from a ship's mast ("just looks like a block").
- FAIL: a grub larva on a roasting stick that reads as a bumpy shape on a stick.
- FAIL: a chocolate bar in a cow's udder position that reads as a window.
- PASS: a white skull in a traffic light's top lamp (instantly a skull).
- PASS: an iced coffee cup with ice cubes, flying on a kite string (clearly a cup with a lid and straw).

Reply only with JSON: {{"first_look": "...", "reasoning": "...", "pass": true|false}}""",

        "on_brief": _POSTER + """The poster was made for this brief: "{brief}"

Question: would a viewer who is told the brief see this poster making that point, WITH THE RIGHT
STANCE? First describe what the poster shows and what it says as an ad or campaign, then compare that
to the brief.
- pass if the poster's message fits the brief and argues for the side the brief wants.
- fail if the message is the opposite stance or an unintended one (e.g. glamorises what it should
  condemn), if it fits a different brief better, or if no clear point comes across.

Calibration from human reviewers:
- FAIL: a live fox draped on a woman's shoulders for an anti-fur campaign. Both readings (fox, fur
  stole) were clear, but the poster read as glamorous fur fashion: right objects, wrong message.
- PASS: a skull replacing the red light of a traffic light for a "don't run red lights" safety poster.
- FAIL: a well-drawn poster whose point would suit some other product or cause, not this brief.

Reply only with JSON: {{"reasoning": "...", "pass": true|false}}""",

        "kept_best_idea": """A poster designer worked on this brief: "{brief}"

Their early ideation notes (thumbnails, candidate ideas) were:
<notes>
{notes}
</notes>

The final poster is a replacement visual metaphor: "{shown}" is shown in the place where "{absent}"
normally belongs. Their stated reason: {why}

Question: did the designer keep their best idea? First list the distinct candidate ideas in the notes,
then judge originality and feasibility (can it be drawn legibly in flat three-tone shapes?).
- fail if the final idea is a stock cliche (the first thing anyone would think of for this brief)
  AND the notes contain at least one clearly more original idea that was still feasible.
- pass otherwise: the final idea is among the strongest, or the better-sounding ideas were not
  feasible, or all candidates were equally ordinary.

Reply only with JSON: {{"reasoning": "...", "pass": true|false}}""",
    },
}


def _verdict(passed, detail, raw=None, usd=0.0, name=""):
    return {"pass": passed, "detail": detail, "raw": raw, "usd": usd, "prompt_version": VERSION, "model": MODEL,
            "judge": name}


def _image_png(item) -> bytes | None:
    spec = item.get("spec")
    if not spec:
        return None
    r = drlib.render_many([spec])[0]
    return drlib.to_png(r.image(3))


def _call(name: str, prompt: str, png: bytes | None):
    res = drlib.cached_call(MODEL, prompt, png, effort="low", max_tokens=MAX_TOKENS)
    if res is None:
        return _verdict(None, "offline: no API key and not cached", name=name)
    cost = 0.0 if res.get("cached") else drlib.usd(MODEL, res.get("usage", {}))
    raw, err = drlib.parse_json(res["text"])
    if raw is None or not isinstance(raw.get("pass"), bool):
        return _verdict(None, f"unparsed reply: {err or 'no boolean pass'}", raw, cost, name)
    detail = str(raw.get("reasoning", ""))[:300]
    return _verdict(raw["pass"], detail, raw, cost, name)


def _claim(item) -> dict:
    return item.get("claim") or {}


def judge_a_legible(item: dict) -> dict:
    """Is the shown object A recognisable without being told what it is?"""
    c = _claim(item)
    if not item.get("spec"):
        return _verdict(None, "no spec", name="a_legible")
    if not c.get("shown"):
        return _verdict(None, "no claimed A", name="a_legible")
    prompt = PROMPTS[VERSION]["a_legible"].format(shown=c["shown"], absent=c.get("absent") or "?",
                                                  slot=c.get("slot") or "slot not stated")
    return _call("a_legible", prompt, _image_png(item))


def judge_on_brief(item: dict) -> dict:
    """Does the poster make the brief's point with the right stance? Sees image + brief only."""
    if not item.get("spec"):
        return _verdict(None, "no spec", name="on_brief")
    prompt = PROMPTS[VERSION]["on_brief"].format(brief=item.get("brief", ""))
    return _call("on_brief", prompt, _image_png(item))


def judge_kept_best_idea(item: dict) -> dict:
    """Did the agent keep a cliche over clearly better, feasible early ideas? None if no notes."""
    notes = (item.get("thumbnail_notes") or "").strip()
    if not notes:
        return _verdict(None, "not applicable: no thumbnail notes", name="kept_best_idea")
    c = _claim(item)
    if not c.get("shown"):
        return _verdict(None, "no claimed A", name="kept_best_idea")
    prompt = PROMPTS[VERSION]["kept_best_idea"].format(brief=item.get("brief", ""), notes=notes[:8000],
                                                       shown=c["shown"], absent=c.get("absent") or "?",
                                                       why=c.get("why") or "(none given)")
    return _call("kept_best_idea", prompt, None)


JUDGES = {"a_legible": judge_a_legible, "on_brief": judge_on_brief, "kept_best_idea": judge_kept_best_idea}
_IMAGE_JUDGES = {"a_legible", "on_brief"}


def _applies(name: str, item: dict) -> bool:
    if name in _IMAGE_JUDGES:
        return bool(item.get("spec"))
    return bool((item.get("thumbnail_notes") or "").strip())


def estimate_usd(items: list[dict], judges=None) -> float:
    """Upper-bound cost of running `judges` (names; default all) on `items`, ignoring the cache. No calls."""
    pi, po = drlib.PRICE.get(MODEL, (0.0, 0.0))
    total = 0.0
    for name in (judges or JUDGES):
        tin = EST_TOKENS["image_in"] if name in _IMAGE_JUDGES else EST_TOKENS["text_in"]
        n = sum(_applies(name, it) for it in items)
        total += n * (tin * pi + EST_TOKENS["out"] * po) / 1e6
    return total


def run_all(item: dict, which=None) -> dict:
    """Run the named judges (default all) on one item -> {name: verdict}."""
    return {name: JUDGES[name](item) for name in (which or JUDGES)}


if __name__ == "__main__":
    print(f"judges {list(JUDGES)} prompt {VERSION} model {MODEL}")
