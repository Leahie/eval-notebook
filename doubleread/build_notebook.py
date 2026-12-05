"""Builds dev.ipynb from the cells below, so the notebook's source stays reviewable in git.
Run: python build_notebook.py   (then open dev.ipynb; re-run this only when you change cells here)."""
import nbformat as nbf

md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
cells = [
md("""# DoubleRead: coarse-to-fine design bench (`v4_staged`)

The composer works the way a storyboard artist does (see `whiteboard.png`):
**abstract thumbnails at several frame shapes → pick one → 3-value masses → develop**, looking at its own render through a `render` tool after each step.
Every render comes back as a picture plus `analyze()` numbers: masses, edge density, the hot spot and whether it sits on the pivot, balance, and which layers are visible.
The final scene then goes through the unchanged grading half: pivot ablation, a blind per-subject decode, a code grade, and traces for the review tool.

**Cost.** Every model call and every agent run is cached in `runs/cache/`, so re-running a cell is free. With no `ANTHROPIC_API_KEY` the notebook runs offline on a hand-made walkthrough and the saved samples.
Estimates: about $0.90 per staged composition and $0.10 per one-shot baseline. `python generate.py --version v4_staged --dry` prints the estimate for any batch."""),
code("""import os, json, html, base64
from pathlib import Path
from IPython.display import HTML, Image, display
import drlib as dr

LIVE = bool(os.environ.get("ANTHROPIC_API_KEY"))
dr.SPEND["max_usd"] = 5.0          # hard cap for this notebook session; raise it on purpose
print("live API calls:", LIVE, "| composer:", dr.COMPOSER, "| decoder:", dr.DECODER, "| cap $", dr.SPEND["max_usd"])
def b64(png): return "data:image/png;base64," + base64.b64encode(png).decode()
def small(d, keys): return html.escape(str({k: d[k] for k in keys if k in d}))
display(Image(filename="whiteboard.png"))"""),
md("""## 1. Fixtures and controls

34 frozen briefs (`fixtures/briefs.json`, 10 domains × 3 difficulty levels), the earlier sandbox samples, and two controls.
K1 must pass the grader and NEG1 (a keyhole with no person) must fail it. If either goes the wrong way, fix the grader before reading any model's score."""),
code("""F = json.loads(Path("fixtures/briefs.json").read_text(encoding="utf-8"))
briefs = {b["id"]: b["brief"] for b in F["briefs"]}
saved = json.loads(Path("fixtures/saved_samples.json").read_text(encoding="utf-8"))
controls = [dr.from_saved(s, "control+") for s in saved if s["id"] in F["controls"]["positive"]]
controls += [dr.from_saved(s, "control-") for s in F["controls"]["negative"]]
print(len(briefs), "briefs ·", len(controls), "controls")"""),
md("""## 2. The pipeline on one brief, stage by stage

This is what the composer is told (system prompt and tools), then every render it asked for, in order.
With a key this runs the real agent on `DEMO_BRIEF`. Without one it shows the hand-run walkthrough from `demo/staged/`, which Claude made in the project thread using the same tool output."""),
code("""VERSION = "v4r_replacement"   # or "v4_staged" (same agent without the replacement-metaphor definition)
print(dr.STAGED_SYSTEM + dr.STAGED_VERSIONS[VERSION])
print("\\nUSER:", dr.STAGED_USER.format(brief=briefs["B04"]))
print("\\nTOOLS:", [t["name"] + ": " + t["description"][:90] + "..." for t in dr.STAGED_TOOLS])"""),
code("""DEMO_BRIEF = "B04"

def show_stage(stage, scenes, note=""):
    if stage == "thumbnails":
        rs = dr.render_many(scenes)
        png = dr.to_png(dr.contact_sheet(rs, [str(s.get("id", i)) for i, s in enumerate(scenes)]))
        rows = "".join(f"<tr><td>{html.escape(str(s.get('id')))}</td><td>{html.escape(str(s.get('idea', '')))}</td><td>{small(dr.analyze(s, r), ('aspect', 'masses', 'hot_spot', 'hot_spot_on_pivot'))}</td></tr>"
                       for s, r in zip(scenes, rs))
        display(HTML(f"<h3>a. thumbnails</h3><img src='{b64(png)}' style='max-width:100%'><table style='font-size:12px'>{rows}</table><p>{html.escape(note)}</p>"))
        return
    s = scenes[0]
    full, abl = dr.render_many([s, dr.drop_pivot(s, s.get("pivot", []))])
    a = dr.analyze(s, full)
    display(HTML(f"<h3>{'b' if stage == 'masses' else 'c'}. {stage}</h3><img src='{b64(dr.to_png(dr.look_sheet(full, abl)))}' style='max-width:100%;height:300px;object-fit:contain'>"
                 f"<p style='font-size:12px'>{small(a, ('aspect', 'masses', 'edge_density', 'hot_spot', 'hot_spot_on_pivot', 'weight_offset'))}"
                 f"<br>flags: {', '.join(dr.checks(s, full, abl)['flags']) or 'none'}</p><p>{html.escape(note)}</p>"))

demo = dr.compose_staged(DEMO_BRIEF, briefs[DEMO_BRIEF], 0, live=LIVE, version=VERSION) if LIVE else None
if demo and demo.spec:
    print("live run:", demo.usage, "| why:", demo.meta["idea"].get("why"))
    for r in demo.meta["rounds"]:
        show_stage(r["stage"], r["spec_before"] if isinstance(r["spec_before"], list) else [r["spec_before"]])
else:
    W = json.loads(Path("demo/staged/walkthrough.json").read_text(encoding="utf-8"))
    print("offline: showing", W["_doc"])
    for st in W["steps"]:
        data = json.loads(Path("demo/staged", st["file"]).read_text(encoding="utf-8"))
        show_stage(st["stage"], data if isinstance(data, list) else [data], st["notes"])"""),
md("""## 3. Batch: staged compositions, plus a cheap one-shot baseline

The baseline is the old single-reply prompt (`v2`) on the same briefs. The gap between the two is itself a finding:
*does a model design better when it can see its work?* Start with two briefs and one sample, look at everything, then grow."""),
code("""BRIEFS = ["B04", "B05"]
N_SAMPLES = 1
BASELINE = True                   # also run the one-shot v2 prompt on the same briefs (~$0.10 each)
items = []
for b in BRIEFS:
    for k in range(N_SAMPLES):
        try:
            items.append(dr.compose_staged(b, briefs[b], k, live=LIVE, version=VERSION))
            if BASELINE:
                items.append(dr.compose(b, briefs[b], "v2", k, live=LIVE))
        except dr.BudgetExceeded as e:
            print("stopped:", e); break
for it in items:
    print(it.id, "->", "ok" if it.spec else it.parse_error, it.usage or "")
print(f"spent this session: ${dr.SPEND['usd']:.2f}")"""),
md("""## 4. Grade: render, ablate, check, blind decode

The decoder never sees the brief or intention. `per_subject` asks about each concept in its own call, with a "none of these" option, because VLMs tend to report only one reading of a double image."""),
code("""DECODE_MODE = "per_subject"     # or "mcq2" (the sandbox's 2-of-8 question)
STAMP_DECODE = False            # True adds a decode of the 48 px stamp
items = dr.evaluate(controls + items, decode_mode=DECODE_MODE, stamp_decode=STAMP_DECODE, live=LIVE)

def card(it):
    if not it.full:
        return f"<div style='margin:8px 0'><b>{it.id}</b>: {html.escape(str(it.parse_error))}</div>"
    g, c = dr.grade(it), it.checks
    dec = lambda d: "not decoded" if d is None else ", ".join(f"{k}: {'yes' if v else 'no'}" for k, v in d["answers"].items()) + f" (first look: {html.escape(str(d['first_look']))})"
    return (f"<div style='margin:14px 0;font-size:13px'><b>{it.id}</b> [{it.prompt_version}] {html.escape(it.brief)}<br>"
            f"<i>{html.escape(' + '.join(it.spec.get('concepts', [])))}</i>, pivot {c['pivot']} · {html.escape(str(it.spec.get('intention', '')))}<br>"
            f"<img src='{b64(dr.to_png(dr.look_sheet(it.full, it.abl)))}' style='max-width:100%;height:260px;object-fit:contain'><br>"
            f"{small(dr.analyze(it.spec, it.full), ('aspect', 'masses', 'hot_spot_on_pivot', 'weight_offset'))} · flags: <b>{', '.join(c['flags']) or 'none'}</b><br>"
            f"decode: {dec(it.decode)}<br>pivot removed: {dec(it.ablate_decode)}<br>grader: <b>{g['pass']}</b> {html.escape(str(g['score']))}</div>")
display(HTML("".join(card(it) for it in items)))"""),
md("""## 5. Summary, controls, staged vs one-shot"""),
code("""rows = dr.summary_rows(items)
cols = list(rows[0])
display(HTML("<table><tr>" + "".join(f"<th>{c}</th>" for c in cols) + "</tr>" +
             "".join("<tr>" + "".join(f"<td>{html.escape(str(r[c]))}</td>" for c in cols) + "</tr>" for r in rows) + "</table>"))
for it in items:
    if it.prompt_version.startswith("control"):
        want, got = it.prompt_version == "control+", dr.grade(it)["pass"]
        print(it.id, "expected", "pass" if want else "fail", "| got", got,
              "| OK" if got == want else ("| not decoded yet" if got is None else "| GRADER WRONG"))
for v in (VERSION, "v2"):
    rs = [r for r in rows if r["prompt"] == v]
    if rs:
        print(f"{v}: {len(rs)} items · parsed {sum(r['parsed'] for r in rs)} · clarity {sum(r['clarity'] is True for r in rs)} · fusion {sum(r['fusion'] is True for r in rs)}")"""),
md("""## 6. Write traces for the review tool

Writes `runs/<RUN>/traces.jsonl` and PNGs, with every stage kept under `output.loop`. Set `REVIEW_APP` to your `eval-notebook` folder to drop the run into its `data/` folder,
then label Pass / Fail there. Its Stats page gives grader-vs-you agreement (kappa)."""),
code("""RUN = "staged-offline" if not LIVE else "staged-1"
REVIEW_APP = None                # e.g. Path("../eval-notebook")
print(dr.write_run(items, RUN, REVIEW_APP))"""),
md("""## 7. Error analysis notes

Open coding first: one line per trace on what went wrong, in your words. Group the lines into failure modes only after about 20 traces.
Starting list: single-reading collapse · unintended third reading · neither reading lands · clear but cliché · pivot is decoration ·
thumbnails all alike (same camera idea) · picked the safest thumbnail · hot spot off the pivot · detail added before the masses work.

*Older pipelines (`v2_plan`, `v3_loop`) are still in `drlib.py` and `generate.py --version ...` if you want to compare them.*"""),
]
nb = nbf.v4.new_notebook(cells=cells, metadata={"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}})
nbf.write(nb, "dev.ipynb")
print("wrote dev.ipynb")
