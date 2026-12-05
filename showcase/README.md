# DoubleRead showcase

Static, read-only replay of one DoubleRead run (brief D25, Qwen3.8-Max-VL-Thinking) with its eval beside it.
No backend, no keys: `index.html` fetches `data/example.json`.

Rebuild the data for another run:

    python showcase/build_data.py <agent_traces.jsonl> D25 \
      --score doubleread/results/score/<name>.json --agreement doubleread/evals/results/agreement.json

Preview locally: `python -m http.server -d showcase 8000`. Pages: `/`, `/example/task/`, `/example/evaluated/`, `/benchmark/`. Shared code in `assets/`, data in `data/` (`example.json`, `benchmark.json`).
Deploy on Vercel: import the repo, Root Directory = `showcase`, Framework preset = Other, no build command, output directory = `.` (default).
