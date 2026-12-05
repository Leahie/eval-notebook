# DoubleRead: task and eval

## 0. Update (Dec 5, 3 PM ET): the v4k_kit task is now a forced REPLACEMENT
lz saw that Qwen's D01 outputs were fusions (steam = mountain trail, teacup = steamship), not replacements. Issues 1, 2, 4 and 5 below are fixed for v4k_kit. lz picked: the brief stays open (the model chooses A and B), but the structure is forced.

**User prompt (REPLACE_USER):**
> Brief: "{brief}". Make a REPLACEMENT visual metaphor for it: choose an object B whose usual place is easy to recognize, draw that place (its setting) but leave B out, and put a different object A exactly where B belongs, so the viewer sees A and infers B from the slot. A in B's place must say something about the brief. Do not draw B, do not merge A and B into one hybrid, and do not put them side by side. Avoid the most obvious stock image. Start with thumbnails.

**Stages (end of KIT_SYSTEM; REPLACEMENT_DEF still follows):**
```
Work in stages. The task is a REPLACEMENT metaphor (defined below): one object B is left OUT of the picture, its usual setting is drawn so the empty slot still says "B goes here", and a different object A sits in that slot.
1. thumbnails: 4-6 ABSTRACT compositions, each on its own canvas, deliberately different from each other: different canvas shapes (use at least 3 aspect ratios, e.g. 2.35:1 cinema, 16:9, 1:1, 2:3, 1:2), different camera ideas (point of view, frame within a frame, silhouette against light, extreme low/high angle, conceal and reveal, top-down), different placement of the hottest spot. Two values only (0 and 2), at most 6 painted pieces each, no detail: these are notan studies like the small boxes under a storyboard panel. Each canvas's "idea" sentence must name: shown A, absent B, and the setting that makes B's slot recognizable (e.g. "A = diamond, B = toothpaste, slot = the bristles of a toothbrush"). Try different A/B pairs, not one pair six times. Then look at them together with contact_sheet.
2. masses: pick the thumbnail where (a) the setting makes B's slot most obvious and (b) A in that slot is most surprising and says the most about the brief. Block it in on a new canvas (from = that thumbnail) with three values and big shapes, at most 14 painted pieces.
3. develop: on a new canvas (from = your masses canvas) refine until A is recognizable by its own silhouette, the setting pieces make B's slot unmistakable, B itself is NOT drawn anywhere (not in the slot, not beside it, not merged into A: never give A any of B's parts, such as a ship's bow or portholes on a cup; put every cue for B into the setting, not into A), and the hottest spot (strongest dark-light contrast) sits on A in the slot. Check readability with stamp and lost edges with contrast. Use pivot_test with pivot = A's pieces: with A removed, the empty slot in its setting should still make a stranger think of B.
Then call submit with: shown (A), absent (B), slot (the setting that implies B), pivot = A's piece ids, context = the setting piece ids, and your intention.
```

**submit** now requires `shown` (A), `absent` (B), `slot` (the setting where B belongs), `pivot` (A's piece ids), `context` (setting piece ids) and `intention`. It is rejected if: shown == absent, slot is empty, pivot or context is empty, an id isn't a painted piece, or a piece is in both. The scene stores concepts = [A, B] plus these fields.

**Code checks:** "replacement not declared", "no setting pieces", "setting id not in scene", "piece is both A and setting".

**Blind decode (mode "replacement", Haiku, 4 calls).** The decoder never sees the brief, the intention, or which option is A or B. Options are A, B, 4 distractors and "none of these".

| image | question | pass if |
|---|---|---|
| full | which ONE object is drawn as the main subject? | picks A (`shown_read`) and not B (`absent_not_drawn`, which catches fusions) |
| full | what NORMALLY belongs in the setting's slot? | picks B (`absent_inferred`) |
| A removed | which ONE object is drawn? | not A (`shown_gone`) |
| A removed | what normally belongs in the slot? | B (`slot_kept`, the setting carries B) |

**Grade:** pass only if all 5 are true. The per-check results go in the trace as eval checks, and the hidden Pitt reference is still added to the trace only after the run. The D01 reference (airplane window for the tea bag) is not used as a worked example, because that would leak the answer.

# DoubleRead v4r_replacement: task prompt and eval structure (for review)

Pulled straight from `drlib.py`, Dec 5 2026. Nothing below has been edited. Section 4 lists the things I think need your call.

## 1. Task prompt (what the composer gets)

Composer: `claude-opus-5-5` with medium effort, tool use, a render budget of 8 and at most 14 turns.

### 1a. System prompt = STAGED_SYSTEM + REPLACEMENT_DEF
```
You are a poster designer and storyboard artist working the way Marcos Mateu-Mestre (Framed Ink) and Shigeo Fukuda work: think in big value shapes first, details last.
You draw with scene JSON in this format:
Reply only with JSON in this format:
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
Use flat layers for 2D graphic shapes and drawn shadows, solids when real 3D form or a cast shadow helps. At most 60 layers.

Work in stages, using the render tool to look at your work as often as you need:
1. thumbnails: 4-6 ABSTRACT compositions, deliberately different from each other: different canvas shapes (use at least 3 aspect ratios, e.g. 2.35:1 cinema, 16:9, 1:1, 2:3, 1:2), different camera ideas (point of view, frame within a frame, silhouette against light, extreme low/high angle, conceal and reveal, top-down), different placement of the hottest spot. Two values only (0 and 2), at most 6 flat layers each, no detail: these are notan studies like the small boxes under a storyboard panel. Give each an "id" and an "idea" sentence.
2. masses: pick the one thumbnail with the most surprising way to make one form read as both things, and block it in with three values and big shapes (set "from_thumbnail").
3. develop: refine silhouettes until each reading is clear on its own, the pivot carries both, and the hottest spot (strongest dark-light contrast) sits on the pivot. Add detail only where it helps a reading. Change the canvas if the composition needs it.
Then call submit with the final scene. Use the analysis numbers and the grid for positions; trust the picture over your intention.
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
  and the operation (connection, similarity or opposition).
```

### 1b. User prompt (one per brief; `{brief}` is the brief text)
```
Brief: "{brief}". Invent a visual blend for it: one form (the pivot) that reads as two different things at once and says something about the brief. Avoid the most obvious stock icon. Start with thumbnails.
```

### 1c. Tools
```json
[
 {
  "name": "render",
  "description": "Render scenes and get them back as an image plus composition analysis (masses, edge density, hot spot and whether it is on the pivot, balance, per-layer visibility). Stage rules are checked; a violation returns an error instead of a render.",
  "input_schema": {
   "type": "object",
   "properties": {
    "stage": {
     "type": "string",
     "enum": [
      "thumbnails",
      "masses",
      "develop"
     ]
    },
    "scenes": {
     "type": "array",
     "items": {
      "type": "object"
     },
     "description": "thumbnails: 4-6 scenes; masses/develop: exactly 1"
    },
    "note": {
     "type": "string",
     "description": "what you are testing with this render"
    }
   },
   "required": [
    "stage",
    "scenes"
   ]
  }
 },
 {
  "name": "submit",
  "description": "Submit the final scene (must include intention, concepts, pivot, canvas, background, layers).",
  "input_schema": {
   "type": "object",
   "properties": {
    "scene": {
     "type": "object"
    },
    "why": {
     "type": "string"
    }
   },
   "required": [
    "scene"
   ]
  }
 }
]
```

What the render tool returns:
- **thumbnails:** a contact sheet image. For each thumbnail it also reports aspect, masses, edge density, the hot spot and whether it sits on the pivot, and the dark-mass offset, plus a list of pairs whose layouts look alike.
- **masses / develop:** an image with three panels: a grid view, the scene with the pivot removed, and a 48 px stamp. It also returns analyze() as JSON, the code-check flags, and a per-layer visibility report.

The stage gate rejects any of these:
- thumbnails outside 4-6 scenes, fewer than 3 aspect ratios, more than 6 layers, non-flat layers, or values other than 0 and 2;
- masses or develop before thumbnails, or develop before masses;
- more than 1 scene at masses or develop, or more than 14 layers at masses;
- going over the render budget.

## 2. Eval structure

| Step | What happens | Checked by |
|---|---|---|
| Briefs | 34 frozen briefs (B01-B34): 10 domains x easy/medium/hard. This run uses B04 and B13. | - |
| Compose | Staged agent: thumbnails, then masses, then develop, then submit | model (Opus) |
| Render | v2_render.js renders the scene to an exact 0/1/2 value map. Same code as the review tool. | code |
| Ablate | Pivot layers removed and the scene re-rendered | code |
| Checks | Flags: not two concepts, no pivot, pivot id missing, render errors, >95% one value, pivot changes <1% of pixels | code |
| Distractors | 6 nouns that could be mistaken for A or B | model (Haiku) |
| Decode (per_subject) | One call per concept on the image only (no brief, no intention). Options = that concept + 5 distractors + "none of these", shuffled. Decoder writes its first look, then picks one. | model (Haiku) |
| Ablation decode | Same decode on the pivot-removed image | model (Haiku) |
| Stamp decode (optional) | Same decode on the 48 px stamp | model (Haiku) |
| Grade | clarity = every concept picked on the full image. fusion = clarity AND the ablated image loses at least one concept. pass = clarity AND fusion. | code |
| Controls | K1 (person in a doorway / keyhole) must pass. NEG1 (keyhole only, no person) must fail. If either goes the wrong way, the grader isn't trusted. | code |
| Trace | One agent trace per run (messages, tool calls, state, checks, decode, grade), as in drtrace.py | code |

Decode prompt (per_subject):
```
You are shown a small image made only of flat shapes in three tones (dark, mid, light). First, in one sentence, say what you see before reading any options. Then pick the ONE option the image depicts, or "none of these": {opts}. Reply only with JSON: {{"first_look":"...","pick":"..."}}
```
Distractor prompt:
```
Give 6 concrete nouns that a person might mistake for an image of "{a}" or "{b}" drawn in simple flat shapes. Not synonyms of either. Reply only with JSON: {{"d":["..."]}}
```

## 3. Not built yet
- Rarity against a cliché pool.
- A decoder from another model family.
- A human decode test.
- A one-shot vs staged comparison run.

## 4. Things I think you should check
1. **The user prompt still asks for a fusion.** It says "one form (the pivot) that reads as two different things at once", but REPLACEMENT_DEF says only one thing is shown and the other is absent. Suggested fix: "Invent a replacement metaphor for it: show one thing (the pivot) in the place where another, absent thing belongs, so the viewer infers the absent thing from the setting."
2. **Stage 2 and 3 of the system prompt use fusion wording too.** They say "make one form read as both things" and "the pivot carries both".
3. **Leftover line.** "Reply only with JSON in this format" is left over from the one-shot prompt. In the agent version, JSON only goes inside tool calls.
4. **The decode question doesn't fit a replacement.** It asks which option "the image depicts". In a replacement, concept B (the absent thing) is never drawn. Option: ask about B as "what does the image make you think of / what is missing or implied", or ask about B on the image without the pivot.
5. **The ablation rule is loose for replacement.** Removing the pivot should drop A (the shown thing) and keep the slot, so B can still be read. The grade could require exactly that pattern (A lost, B kept), not just "a reading breaks".

## 5. Headline metric: DoubleRead score (Dec 5)

**DoubleRead score = pass@1 over briefs: the share of runs whose poster passes all three gates**, reported with a 95%
bootstrap CI over briefs and the first-failing-gate breakdown (`evals/doubleread_score.py`, results in `results/score/`).

1. **produced** (code): a poster was submitted and renders, A is drawn, and the replacement is declared (shown, absent, slot).
2. **decode** (blind VLM decoder): A is read, B is not drawn, B is inferred from the slot; with A removed, A is gone and the slot still implies B.
3. **judge** (LLM judge, `evals/judges.py`): A is legible to a stranger, and the poster makes the brief's point with the right stance.

The code checks `a_size`, `a_contrast`, `a_silhouette` and `focus_on_a` are diagnostics only: on the eval set they miss
the human-labeled illegible cases, so they never decide the score.

Validation on the 11 human-labeled Qwen runs (gates 1+2 so far, judge pending): agrees with the human majority on 9/11
(TPR 2/2, TNR 7/9). The two misses are D12 (boba kite) and the D01 teabag test run: the decoder passes them and the humans
fail them for legibility and design, which is what gate 3 is for. On the qwen-10 batch the score is 0.30 (95% CI 0.0-0.6)
with gates 1+2; 4 runs fail at produced (overthinking), 3 at decode. Full validation of every evaluator: `results/evaluator_validation.md`.

```
python evals/doubleread_score.py runs/<run>/agent_traces.jsonl --name <model>_<set> --judge --max-usd 3
```
