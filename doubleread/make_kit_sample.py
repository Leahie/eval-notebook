"""Hand-run v4k_kit sample (NO API spend): Claude in chat acted as the composer for B04, calling the real kit tools
(canvas, build, evaluate, submit) through drtrace.KitRecorder. Writes runs/kit-sample/agent_traces.jsonl + final PNGs."""
import json
from pathlib import Path
import drlib as dr
import drtrace

ROOT = Path(__file__).parent
BRIEF = next(b["brief"] for b in json.loads((ROOT / "fixtures" / "briefs.json").read_text(encoding="utf-8"))["briefs"] if b["id"] == "B04")
r = drtrace.KitRecorder("B04-kit-hand", "B04", BRIEF, model="claude (hand-run)", condition="v4k_kit", experiment="kit-sample",
                        note="hand-run: Claude (chat) as composer, real kit tools")
C = r.call
r.message("assistant", "Four slot ideas on four canvases, three aspect ratios, two values each.")
C("canvas", {"id": "T1", "stage": "thumbnails", "w": 90, "h": 180, "background": 0, "idea": "Shown: a candle stub. Absent: the lighthouse. Slot: alone on a sea rock, beams out of its flame. Similarity."})
C("prim", {"id": "sea", "kind": "rect", "x": 0, "y": 150, "w": 90, "h": 8, "v": 2})
C("pen", {"id": "rock", "points": [[26, 150], [34, 132], [58, 132], [66, 150]], "v": 2})
C("prim", {"id": "candle", "kind": "rect", "x": 38, "y": 104, "w": 16, "h": 28, "v": 2})
C("spine", {"id": "flame", "points": [[46, 102, 8], [46, 94, 6], [46, 84, 0]], "v": 2})
C("pen", {"id": "beams", "points": [[50, 92], [90, 76], [90, 100]], "v": 2})
C("canvas", {"id": "T2", "stage": "thumbnails", "w": 200, "h": 100, "background": 2, "idea": "Shown: a lighthouse. Absent: a headstone. Slot: a row of graves on a hill. Similarity (the last night is a death)."})
C("pen", {"id": "hill", "points": [[0, 80], [100, 70, "s"], [200, 80], [200, 100], [0, 100]], "v": 0})
for i, x in enumerate([20, 52, 132, 164]):
    C("prim", {"id": f"stone{i}", "kind": "rect", "x": x, "y": 58, "w": 16, "h": 22, "round": 7, "v": 0}) if i < 3 else None
C("pen", {"id": "lighthouse", "points": [[93, 74], [96, 46], [104, 46], [107, 74]], "v": 0})
C("canvas", {"id": "T3", "stage": "thumbnails", "w": 120, "h": 160, "background": 0, "idea": "Shown: the keeper. Absent: the lamp. Slot: he stands in the lantern room, beams pour out of him. Similarity (he has been the light)."})
C("pen", {"id": "tower", "points": [[44, 160], [50, 70], [70, 70], [76, 160]], "v": 2})
C("prim", {"id": "room", "kind": "rect", "x": 46, "y": 34, "w": 28, "h": 30, "v": 2})
C("prim", {"id": "head", "kind": "ellipse", "x": 60, "y": 41, "w": 8, "h": 8, "v": 0})
C("pen", {"id": "body", "points": [[54, 47], [66, 47], [64, 64], [56, 64]], "v": 0})
C("pen", {"id": "beams", "points": [[74, 40], [120, 20], [120, 64]], "v": 2})
C("canvas", {"id": "T4", "stage": "thumbnails", "w": 140, "h": 140, "background": 2, "idea": "Shown: a lighthouse. Absent: the bedside candle. Slot: an enamel candlestick with ring handle on a night table. Similarity (going to bed for the last time)."})
C("prim", {"id": "table", "kind": "rect", "x": 0, "y": 118, "w": 140, "h": 22, "v": 0})
C("pen", {"id": "dish", "points": [[34, 110], [106, 110], [100, 118], [40, 118]], "v": 0})
C("prim", {"id": "handle", "kind": "ellipse", "x": 112, "y": 106, "w": 16, "h": 16, "v": 0})
C("pen", {"id": "lighthouse", "points": [[62, 110], [65, 40], [75, 40], [78, 110]], "v": 0})
C("contact_sheet", {})
r.message("assistant", "T3 is the replacement with a self-explaining slot (lantern room + beam). T2 and T4 read as crosses. Block in T3 on a tall canvas, tower left of centre, mid sky so the dark silhouette holds.")
C("canvas", {"id": "M", "stage": "masses", "w": 128, "h": 200, "background": 1, "idea": "from T3"})
C("pen", {"id": "sea", "points": [[0, 176], [32, 172, "s"], [64, 176, "s"], [96, 172, "s"], [128, 176], [128, 200], [0, 200]], "v": 0})
C("pen", {"id": "beam", "points": [[60, 56], [128, 26], [128, 108], [60, 76]], "v": 2})
C("pen", {"id": "tower", "points": [[30, 184], [38, 96], [58, 96], [66, 184]], "v": 0})
C("prim", {"id": "gallery", "kind": "rect", "x": 22, "y": 88, "w": 52, "h": 8, "v": 0})
C("pen", {"id": "roof", "points": [[22, 42], [48, 22], [74, 42]], "v": 0})
C("prim", {"id": "room", "kind": "rect", "x": 26, "y": 42, "w": 44, "h": 46, "v": 0})
C("prim", {"id": "glass", "kind": "rect", "x": 31, "y": 42, "w": 34, "h": 46, "v": 2})
C("prim", {"id": "head", "kind": "ellipse", "x": 48, "y": 53, "w": 9, "h": 9, "v": 0})
C("pen", {"id": "body", "points": [[42, 59], [54, 59], [53, 88], [43, 88]], "v": 0})
C("contrast", {})
C("pivot_test", {"pivot": ["head", "body"]})
r.message("assistant", "Every outline is visible and the hot spot sits on the keeper. At stamp size he is a stub: give him open arms and legs so he reads as a man.")
C("canvas", {"id": "D", "stage": "develop", "from": "M"})
C("delete", {"id": "body"})
C("pen", {"id": "body", "points": [[41, 61], [55, 61], [66, 72], [64, 75], [55, 68], [56, 88], [50, 88], [50, 78], [46, 78], [46, 88], [40, 88], [41, 68], [32, 75], [30, 72]], "v": 0})
C("edit", {"id": "head", "set": {"w": 13, "h": 13, "y": 52}})
C("prim", {"id": "spire", "kind": "rect", "x": 46, "y": 10, "w": 4, "h": 12, "v": 0})
C("prim", {"id": "door", "kind": "rect", "x": 44, "y": 164, "w": 8, "h": 14, "v": 1})
C("contrast", {"id": "body"})
C("stamp", {})
C("pivot_test", {"pivot": ["head", "body"]})
C("composition", {})
C("submit", {"shown": "man", "absent": "lighthouse lamp", "slot": "the lantern room at the top of a lighthouse",
             "pivot": ["head", "body"], "context": ["sea", "tower", "gallery", "roof", "room", "glass", "beam", "spire"],
             "intention": "On his last night the keeper stands where the lamp should be, arms open, the lantern room glowing around him and the beam pouring out of him. Remove him and the lamp room is empty.",
             "why": "Hot spot on the keeper; pivot_test shows an empty lamp room without him."})
t = r.finish()
d = ROOT / "runs" / "kit-sample"; d.mkdir(parents=True, exist_ok=True)
(d / "agent_traces.jsonl").write_text(json.dumps(t) + "\n", encoding="utf-8")
(d / "trace_B04_kit.json").write_text(json.dumps(t, indent=1), encoding="utf-8")
sc = r.final
full, abl = dr.render_many([sc, dr.drop_pivot(sc, sc["pivot"])])
(d / "B04_kit_final.png").write_bytes(dr.to_png(dr.look_sheet(full, abl)))
calls = [s for s in t["steps"] if s["kind"] == "tool_call"]
for s in calls:
    bad = [c["name"] + ": " + c["detail"] for c in s["checks"] if c["pass"] is False]
    print(f"{s['i']:3} {s['tool']:13} {s['class']:9} {'ok ' if s['pass'] else 'FAIL'} {'; '.join(bad)[:150]}")
print(json.dumps(t["grader"]), json.dumps(t["meta"]))
