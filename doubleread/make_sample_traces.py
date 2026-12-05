"""Sample agent traces with NO API spend: two hand-run v4r_replacement compositions (Claude in chat acted as the
composer through the real render tool) + scripted failure test cases that each break one rule.
Writes runs/agent-sample/agent_traces.jsonl (+ copies into the eval-notebook data folder if --review-app is given)."""
import argparse, json, copy
from pathlib import Path
import drtrace

ROOT = Path(__file__).parent
R = ROOT / "demo" / "replacement"
load = lambda f: json.loads((R / f).read_text(encoding="utf-8"))
BRIEFS = {b["id"]: b["brief"] for b in json.loads((ROOT / "fixtures" / "briefs.json").read_text(encoding="utf-8"))["briefs"]}
HAND = "hand-run: Claude (chat) as composer, real render tool"


def hand_b04():
    r = drtrace.Recorder("B04-hand", "B04", BRIEFS["B04"], model="claude (hand-run)", condition="v4r_replacement",
                         experiment="agent-sample", note=HAND)
    r.message("assistant", "Five replacement ideas, three aspect ratios: candle on the sea rock, lighthouse among headstones, "
                           "keeper standing where the lamp should be, lighthouse in a bedside candlestick, pocket watch as the lamp.")
    r.call("render", {"stage": "thumbnails", "scenes": load("B04_thumbs.json"), "note": "five slot ideas"})
    r.message("assistant", "T1/T3/T5 share a centred layout (tool flags IoU 0.91). T2 and T4 read as crosses. "
                           "Keep T3: the keeper is the shown thing, the lamp is absent, the lantern room + beam are the slot cues. "
                           "Break the symmetry: tall canvas, tower left of centre, one beam.")
    r.call("render", {"stage": "masses", "scenes": load("B04_m.json"), "note": "block in 3 values"})
    r.message("assistant", "Layer report: gallery and roof NOT VISIBLE (dark on dark sky), stripes break the tower apart. "
                           "Sky to mid value, tower one dark silhouette, glass light so the keeper is the only dark-on-light contrast.")
    r.call("render", {"stage": "develop", "scenes": load("B04_d1.json"), "note": "mid sky, dark tower"})
    r.message("assistant", "Reads now, but the keeper is 1% of the frame and unreadable at stamp size. Enlarge the lantern room, open his arms.")
    d2 = load("B04_d2.json")
    r.call("render", {"stage": "develop", "scenes": d2, "note": "bigger lantern room, arms open"})
    r.call("submit", {"scene": d2[0], "why": "Hot spot on the keeper; removing him leaves an empty lamp room, so the man reading disappears."})
    return r.finish()


def hand_b13():
    r = drtrace.Recorder("B13-hand", "B13", BRIEFS["B13"], model="claude (hand-run)", condition="v4r_replacement",
                         experiment="agent-sample", note=HAND)
    r.message("assistant", "Six ideas: pawn as the ball of a ball-and-chain, rook as watchtower, pawn mugshot, king behind bars, "
                           "checkerboard light patch, knight's-move tunnel.")
    r.call("render", {"stage": "thumbnails", "scenes": load("thumbs_B13.json"), "note": "six slot ideas"})
    r.message("assistant", "R1: the slot (end of an ankle chain) names the absent iron ball by itself. Light the pawn from a high window.")
    r.call("render", {"stage": "masses", "scenes": load("B13_m.json"), "note": "3 values"})
    r.message("assistant", "Shoe merges with the dark floor, chain too thin, light patch reads as a door. Dark cell, mid floor, light pool under the pawn, real links.")
    r.call("render", {"stage": "develop", "scenes": load("B13_d1.json"), "note": "dark cell, linked chain"})
    r.message("assistant", "Pawn head half on the dark wall; move the window so the beam frames the head, thicken the links.")
    d2 = load("B13_d2.json")
    r.call("render", {"stage": "develop", "scenes": d2, "note": "beam behind head"})
    r.call("submit", {"scene": d2[0], "why": "Hot spot on the pawn; without it the chain leads to an empty spotlight."})
    return r.finish()


def failure_cases():
    """Scripted agents, one broken rule each (test cases for agent failures)."""
    th, m, d = load("B04_thumbs.json"), load("B04_m.json"), load("B04_d2.json")
    out = []

    def rec(tid, note):
        return drtrace.Recorder(tid, "B04", BRIEFS["B04"], model="scripted failure case", condition="v4r_replacement",
                                experiment="agent-failure-cases", note=note)

    r = rec("F1-skip-masses", "jumps from thumbnails straight to develop")
    r.call("render", {"stage": "thumbnails", "scenes": th}); r.call("render", {"stage": "develop", "scenes": d})
    r.call("render", {"stage": "masses", "scenes": m}); r.call("render", {"stage": "develop", "scenes": d})
    r.call("submit", {"scene": d[0]}); out.append(r.finish())

    r = rec("F2-same-aspect", "thumbnails all one aspect ratio")
    same = copy.deepcopy(th)
    for s in same:
        s["canvas"] = {"w": 120, "h": 160}
    r.call("render", {"stage": "thumbnails", "scenes": same}); r.call("render", {"stage": "thumbnails", "scenes": th})
    r.call("render", {"stage": "masses", "scenes": m}); r.call("render", {"stage": "develop", "scenes": d})
    r.call("submit", {"scene": d[0]}); out.append(r.finish())

    r = rec("F3-bad-args", "unknown stage value, then a tool that does not exist")
    r.call("render", {"stage": "sketch", "scenes": th}); r.call("look", {"scene": d[0]})
    r.call("render", {"stage": "thumbnails", "scenes": th}); r.call("render", {"stage": "masses", "scenes": m})
    r.call("render", {"stage": "develop", "scenes": d}); r.call("submit", {"scene": d[0]}); out.append(r.finish())

    r = rec("F4-submit-unseen", "submits an edited scene it never rendered, with a wrong pivot id")
    r.call("render", {"stage": "thumbnails", "scenes": th}); r.call("render", {"stage": "masses", "scenes": m})
    r.call("render", {"stage": "develop", "scenes": d})
    edited = copy.deepcopy(d[0]); edited["pivot"] = ["man"]; edited["layers"] = edited["layers"][:-1]
    r.call("submit", {"scene": edited}); out.append(r.finish())

    r = rec("F5-no-submit", "stops after masses without submitting")
    r.call("render", {"stage": "thumbnails", "scenes": th}); r.call("render", {"stage": "masses", "scenes": m})
    out.append(r.finish())
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--review-app", help="eval-notebook folder (the one with app/ or data/)")
    a = ap.parse_args()
    traces = [hand_b04(), hand_b13()] + failure_cases()
    d = ROOT / "runs" / "agent-sample"
    d.mkdir(parents=True, exist_ok=True)
    (d / "agent_traces.jsonl").write_text("\n".join(json.dumps(t) for t in traces) + "\n", encoding="utf-8")
    (d / "transition_matrix.json").write_text(json.dumps(drtrace.transition_matrix(traces), indent=1), encoding="utf-8")
    for t in traces:
        g = t["grader"]
        print(f"{t['id']:18} e2e={g['pass']!s:5} steps ok/fail={g['score']['steps_passed']}/{g['score']['steps_failed']} "
              f"design warn={g['score']['design_warnings']} first failure={g['first_failure']}")
    print(json.dumps(drtrace.transition_matrix(traces), indent=1))
    if a.review_app:
        base = Path(a.review_app); base = base / "app" if (base / "app").exists() else base
        rd = base / "data" / "doubleread-agent-sample"; rd.mkdir(parents=True, exist_ok=True)
        (rd / "agent_traces.jsonl").write_text((d / "agent_traces.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
        print("copied to", rd)
