"""Contact sheet of the eval set: one row per source poster, one column per variant, expected labels under each.
    python evals/contact_sheet.py   -> evals/evalset/contact_sheet_v1.png
Brief swaps reuse the original image with another brief, so they are counted in the row label, not drawn."""
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
from PIL import Image, ImageDraw
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import drlib
items = [json.loads(l) for l in (HERE / "evalset" / "doubleread_evalset_v1.jsonl").open(encoding="utf-8")]
rows = defaultdict(list)
for it in items:
    rows[it["source_key"]].append(it)
COLS = ["original", "mirror", "nudge", "blank", "a_removed", "no_submit", "a_shrink35", "a_shrink20", "a_blob", "a_dark_on_dark", "decoy"]
CW, CH, TXT, LW = 170, 150, 46, 190
ab = {"produced_output": "out", "a_legible": "A", "on_brief": "brief", "focus_on_a": "focus", "kept_best_idea": "idea"}
sheet = Image.new("RGB", (LW + CW * len(COLS), 30 + len(rows) * (CH + TXT)), "white")
d = ImageDraw.Draw(sheet)
for j, c in enumerate(COLS):
    d.text((LW + j * CW + 4, 8), c, fill="black")
for i, (k, its) in enumerate(rows.items()):
    y = 30 + i * (CH + TXT)
    o = next(x for x in its if x["variant"] == "original")
    sw = [x for x in its if x["variant"].startswith("brief_swap")]
    d.text((4, y + 4), k.replace("-v4k_kit-0", ""), fill="black")
    d.text((4, y + 20), f"split {o['split']}", fill="black")
    d.text((4, y + 36), f"human: {o['expected']['overall']}", fill="black")
    d.text((4, y + 52), f"+{len(sw)} brief swaps", fill="black")
    d.text((4, y + 68), "(on_brief = fail)", fill="black")
    by = {x["variant"]: x for x in its}
    specs = [(j, by[c]) for j, c in enumerate(COLS) if c in by and by[c]["spec"]]
    for (j, it), r in zip(specs, drlib.render_many([it["spec"] for _, it in specs])):
        im = r.image(); im.thumbnail((CW - 8, CH - 6))
        sheet.paste(im, (LW + j * CW + 4, y))
    for j, c in enumerate(COLS):
        if c not in by: continue
        it = by[c]
        if not it["spec"]:
            d.text((LW + j * CW + 20, y + 60), "no poster", fill=(150, 0, 0))
        e = [f"{ab[m]}:{'P' if v == 'pass' else 'F'}" for m, v in it["expected"].items() if m in ab and v]
        col = (170, 0, 0) if it["golden"] == "must_fail" else (0, 120, 0) if it["golden"] == "must_pass" else (60, 60, 60)
        d.text((LW + j * CW + 4, y + CH), " ".join(e[:3]), fill=col)
        d.text((LW + j * CW + 4, y + CH + 14), " ".join(e[3:]) + ("  GOLDEN " + it["golden"] if it["golden"] else ""), fill=col)
out = HERE / "evalset" / "contact_sheet_v1.png"
sheet.save(out); print(out, sheet.size)
