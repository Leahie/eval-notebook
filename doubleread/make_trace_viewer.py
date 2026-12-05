"""Build trace_viewer.html: one self-contained page (renderer + traces inlined). Open it in any browser, offline.
  python make_trace_viewer.py [runs/agent-sample/agent_traces.jsonl] [-o trace_viewer.html]"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).parent
args = [a for a in sys.argv[1:] if not a.startswith("-o")]
src = Path(args[0]) if args else ROOT / "runs" / "agent-sample" / "agent_traces.jsonl"
out = Path(sys.argv[sys.argv.index("-o") + 1]) if "-o" in sys.argv else ROOT / "trace_viewer.html"
traces = [json.loads(l) for l in src.read_text(encoding="utf-8").splitlines() if l.strip()]
html = (ROOT / "trace_viewer.template.html").read_text(encoding="utf-8")
html = html.replace("/*RENDERER*/", (ROOT / "vendor" / "v2_render.js").read_text(encoding="utf-8"))
html = html.replace("/*DATA*/", json.dumps(traces).replace("</", "<\\/"))
out.write_text(html, encoding="utf-8")
print(f"{len(traces)} traces -> {out}")
