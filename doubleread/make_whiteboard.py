"""Draws whiteboard.svg / whiteboard.png: the v4_staged (coarse-to-fine) DoubleRead pipeline."""
import cairosvg
W, H = 1400, 820
INK, MUTE, CARD, ACC, WARN, RED = "#1c1b1a", "#6b6965", "#ffffff", "#2b6cb0", "#b7791f", "#c0392b"
out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Helvetica, Arial, sans-serif">',
       f'<rect width="{W}" height="{H}" fill="#f1efe9"/>',
       '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#1c1b1a"/></marker>'
       '<marker id="r" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#c0392b"/></marker></defs>',
       f'<text x="40" y="52" font-size="28" font-weight="700" fill="{INK}">DoubleRead: coarse-to-fine pipeline (v4_staged, v4r_replacement)</text>',
       f'<text x="40" y="80" font-size="15" fill="{MUTE}">Orange = model call (cached) · red = the agent loop: the composer looks at its own render as often as it wants, within a budget · dashed = not built</text>']
def box(x, y, w, h, title, lines, col=INK, dashed=False, fill=CARD):
    d = ' stroke-dasharray="7 5"' if dashed else ""
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{col}" stroke-width="2"{d}/>')
    out.append(f'<text x="{x+14}" y="{y+27}" font-size="17" font-weight="700" fill="{col}">{title}</text>')
    for i, l in enumerate(lines):
        out.append(f'<text x="{x+14}" y="{y+50+i*19}" font-size="13.5" fill="{INK}">{l}</text>')
def arrow(x1, y1, x2, y2, c="a", col=INK):
    out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{col}" stroke-width="2" marker-end="url(#{c})"/>')
# row 1
box(40, 110, 250, 130, "1 Brief + controls", ["34 frozen briefs (10 domains x 3", "difficulty) · K1 must pass,", "NEG1 must fail"])
box(330, 110, 330, 130, "2 System prompt", ["Framed Ink process: big value shapes", "first, detail last · scene JSON format", "(flat SVG paths + toon 3D solids)", "v4r adds: replacement-metaphor definition"])
box(700, 110, 300, 130, "3 Composer agent", ["Claude Opus 5.5, tool use", "tools: render(stage, scenes), submit", "render budget 8 · prompt caching"], col=WARN)
arrow(290, 175, 328, 175); arrow(660, 175, 698, 175)
# loop band
out.append(f'<rect x="30" y="270" width="1340" height="250" rx="14" fill="#fbf3f1" stroke="{RED}" stroke-width="2"/>')
out.append(f'<text x="48" y="296" font-size="16" font-weight="700" fill="{RED}">render tool = stage gate + renderer + analyze(), returned as picture + numbers</text>')
box(50, 312, 300, 190, "a Thumbnails", ["4-6 abstract notan studies", "2 values, at most 6 flat layers", "at least 3 aspect ratios", "different camera ideas", "→ contact sheet + per-thumb analysis"])
box(380, 312, 280, 190, "b Masses", ["pick 1 thumbnail", "block in with 3 values,", "at most 14 layers", "→ grid view, pivot removed,", "48 px stamp + analysis"])
box(690, 312, 280, 190, "c Develop (repeat)", ["refine silhouettes, change", "canvas if needed, detail only", "where it helps a reading", "goal: hot spot on the pivot,", "each reading clear alone"])
box(1000, 312, 350, 190, "analyze() each render", ["masses (at 64 px) · edge density", "hot spot + on pivot? · dark-mass balance", "per-layer visibility (bbox, % of frame)", "flags: invisible pivot, blank frame", "tool refuses skipped stages"], col=RED)
arrow(350, 407, 378, 407, "r", RED); arrow(660, 407, 688, 407, "r", RED)
out.append(f'<path d="M900 502 V512 H760 V505" fill="none" stroke="{RED}" stroke-width="2" marker-end="url(#r)"/>')
arrow(850, 240, 850, 268, "r", RED)
# row 3
box(40, 560, 220, 150, "4 submit", ["final scene + why", "whole run cached:", "stages, analyses,", "transcript, usage"])
box(290, 560, 230, 150, "5 Variants", ["full render", "pivot removed", "48 px stamp"])
box(550, 560, 250, 150, "6 Blind decode", ["Haiku 5.5, image + options", "only · one call per concept", "+ 'none of these'"], col=WARN)
box(830, 560, 230, 150, "7 Grade (code)", ["clarity: both read", "fusion: no pivot,", "a reading breaks", "controls must agree"])
box(1090, 560, 280, 150, "8 traces.jsonl", ["→ review tool (you label)", "output.loop keeps every stage", "kappa: grader vs you"])
arrow(155, 520, 155, 558); arrow(260, 635, 288, 635); arrow(520, 635, 548, 635); arrow(800, 635, 828, 635); arrow(1060, 635, 1088, 635)
box(40, 735, 1330, 60, "Not built yet", [], dashed=True, fill="#f7f5f0")
out.append(f'<text x="200" y="770" font-size="14" fill="{INK}">rarity vs cliché pool · cross-family decoder · 5-person human test · pro posters re-drawn as positive controls · one-shot vs staged comparison run</text>')
out.append('</svg>')
s = "\n".join(out)
open("whiteboard.svg", "w").write(s)
cairosvg.svg2png(bytestring=s.encode(), write_to="whiteboard.png")
print("ok")
