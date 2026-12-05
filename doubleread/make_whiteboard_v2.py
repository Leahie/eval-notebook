"""Draws whiteboard.svg / whiteboard.png: the current DoubleRead prompt-to-design pipeline."""
import cairosvg
W, H = 1400, 760
INK, MUTE, CARD, ACC, WARN = "#1c1b1a", "#6b6965", "#ffffff", "#2b6cb0", "#b7791f"
out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Helvetica, Arial, sans-serif">',
       f'<rect width="{W}" height="{H}" fill="#f1efe9"/>',
       '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#1c1b1a"/></marker></defs>',
       f'<text x="40" y="52" font-size="28" font-weight="700" fill="{INK}">DoubleRead: prompt-to-design pipeline (current, Format v2)</text>',
       f'<text x="40" y="80" font-size="15" fill="{MUTE}">Solid border = runs in doubleread-dev today · dashed = planned, not built · orange = needs an API key (cached after first call)</text>']
def box(x, y, w, h, title, lines, kind="solid", api=False):
    dash = ' stroke-dasharray="7 5"' if kind == "dashed" else ""
    col = WARN if api else INK
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{CARD if kind!="dashed" else "#f7f5f0"}" stroke="{col}" stroke-width="2"{dash}/>')
    out.append(f'<text x="{x+14}" y="{y+28}" font-size="17" font-weight="700" fill="{col}">{title}</text>')
    for i, l in enumerate(lines):
        out.append(f'<text x="{x+14}" y="{y+52+i*20}" font-size="13.5" fill="{INK}">{l}</text>')
def arrow(x1, y1, x2, y2, label=""):
    out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{INK}" stroke-width="2" marker-end="url(#a)"/>')
    if label: out.append(f'<text x="{(x1+x2)/2+6}" y="{(y1+y2)/2-6}" font-size="12" fill="{MUTE}">{label}</text>')
# row 1: generation
box(40, 120, 230, 150, "1 Brief", ["fixtures/briefs.json (frozen)", "+ controls: K1 must pass,", "NEG1 must fail", "+ saved samples K1-K3"])
box(320, 120, 260, 150, "2 Prompt version", ["v2 = sandbox GEN2, verbatim", "v2_plan = + 16xN 0/1/2 plan", "new idea = new key,", "never edit in place"])
box(630, 120, 300, 150, "3 Composer (Claude)", ["one reply, JSON:", "intention, concepts[2], pivot ids,", "[plan], canvas 32-480 px,", "layers: flat paths | 3D solids"], api=True)
box(980, 120, 380, 150, "4 Parse + code checks", ["parse fail is kept as data", "pivot ids exist · 2 concepts", "value balance · pivot area > 1%", "plan fit (plan cell vs render mode)"])
arrow(270, 195, 318, 195); arrow(580, 195, 628, 195); arrow(930, 195, 978, 195)
# row 2: render
box(980, 320, 380, 150, "5 Render (v2_render.js via Node)", ["same file as sandbox + review tool", "flat SVG paths, z-ordered", "solids: SDF raymarch, toon 3 values,", "cast shadows: exact 0/1/2 value map"])
box(630, 320, 300, 150, "6 Variants", ["full render", "pivot removed (ablation)", "48 px stamp (squint test)", "plan grid beside render"])
box(320, 320, 260, 150, "7 Distractors", ["6 look-alike nouns per pair", "(saved ones reused)", "helper model, cached"], api=True)
box(40, 320, 230, 150, "8 Blind decode", ["sees image + options only", "per_subject: 1 call/concept", "  + 'none of these'", "mcq2: sandbox 2-of-8"], api=True)
arrow(1170, 270, 1170, 318); arrow(978, 395, 932, 395); arrow(628, 395, 582, 395); arrow(318, 395, 272, 395)
# row 3: grade + review
box(40, 520, 230, 160, "9 Grade (code)", ["clarity = both concepts hit", "fusion = clear AND ablated", "   loses a reading", "stamp = clear at 48 px"])
box(320, 520, 260, 160, "10 traces.jsonl", ["eval-notebook format +", "raw reply, checks, plan,", "usage, 3 decodes", "runs/NAME/ + PNGs"])
box(630, 520, 300, 160, "11 Review tool (you)", ["Pass / Fail / Defer hotkeys", "failure-mode tags, notes", "Stats: grader vs you, kappa", "next: new prompt version"])
box(980, 520, 380, 160, "Not built yet", ["rarity vs cliché pool + other outputs", "cross-family decoder (GPT / Gemini)", "5-second human test (5 people)", "render-and-revise loop for composer"], kind="dashed")
arrow(155, 470, 155, 518); arrow(270, 600, 318, 600); arrow(580, 600, 628, 600)
out.append(f'<path d="M780 680 V725 H20 V102 H450 V108" fill="none" stroke="{ACC}" stroke-width="2" stroke-dasharray="6 4"/>')
out.append(f'<line x1="450" y1="104" x2="450" y2="118" stroke="{ACC}" stroke-width="2" marker-end="url(#a)"/>')
out.append(f'<text x="470" y="745" font-size="13" fill="{ACC}">error analysis feeds the next prompt version</text>')
out.append('</svg>')
s = "\n".join(out)
open("whiteboard.svg", "w").write(s)
cairosvg.svg2png(bytestring=s.encode(), write_to="whiteboard.png")
print("ok")
